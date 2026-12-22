'''
camera_pipe_align.py
====================
功能：
    通过两条近似平行的水平边缘检测管道，并辅助调整摄像头位置。

显示内容：
    1. 摄像头画面中心：白色十字
    2. 管道包围矩形中心：红色圆点
    3. 摄像头中心与管道中心之间的连线
    4. 管道近似最小包围矩形
    5. 中心偏差 dx、dy
    6. 管道矩形距离画面左右边缘的间隙 L、R
    7. 对齐后连续稳定若干帧，绿色轮廓表示锁定

硬件平台：
    MaixCamPro / MaixPy >= 4.0

依赖：
    cv2
    numpy
'''

import json
import os

from maix import app, camera, display, image, time

import cv2
import numpy as np


# ╔══════════════════════════════════════════╗
# ║  1. 摄像头参数                           ║
# ╚══════════════════════════════════════════╝

CAM_W = 320
CAM_H = 256


# ╔══════════════════════════════════════════╗
# ║  2. 管道检测参数                         ║
# ╚══════════════════════════════════════════╝

# 管道可能出现的垂直范围。
# 尽量避开上方机械结构。
PIPE_ROI_TOP = 118
PIPE_ROI_BOTTOM = 158

# 计算每一行边缘强度时，忽略左右少量像素。
# 但检测管道左右边界时仍然使用整幅图像。
PIPE_X_MARGIN = 5

# 管道上下两条边缘的距离范围。
PIPE_MIN_HEIGHT = 12
PIPE_MAX_HEIGHT = 23

# 灰度图高斯滤波。
GAUSSIAN_KERNEL = 5

# 行边缘强度曲线的平滑窗口。
ROW_SMOOTH_SIZE = 7

# 水平边缘最低强度。
MIN_ROW_EDGE_SCORE = 5.0

# 行边缘动态阈值系数。
ROW_SCORE_SIGMA = 0.35


# ╔══════════════════════════════════════════╗
# ║  3. 管道左右边界检测参数                 ║
# ╚══════════════════════════════════════════╝

# 在检测到的上下边缘附近取多少行。
# 例如 2 表示上下各取 2 行，共 5 行。
EDGE_BAND_HALF_HEIGHT = 2

# 每一列至少需要达到的上下边缘综合强度。
#
# 值太大：
#   管道边缘较淡时，矩形左右边界会向中间收缩。
#
# 值太小：
#   可能将背景区域也包含进来。
MIN_COLUMN_EDGE_SCORE = 12.0

# 填补水平边缘中的小断点。
COLUMN_CLOSE_KERNEL = 19

# 去除很短的孤立水平边缘。
COLUMN_OPEN_KERNEL = 3

# 管道矩形至少占画面宽度的比例。
MIN_PIPE_WIDTH_RATIO = 0.50

# 检测边界距离画面边缘小于该值时，
# 自动吸附到画面边缘。
# 本结构中，镜头只覆盖水管的有效内腔；蓝框换算到 320x256 原图的固定参考范围。
# 横向端点由机械安装位置决定，标定时仅检测上下边缘并校验该范围是否完整可见。
PIPE_EFFECTIVE_LEFT = 26
PIPE_EFFECTIVE_RIGHT = 291
PIPE_EFFECTIVE_TOP = 130
PIPE_EFFECTIVE_BOTTOM = 147
PIPE_EFFECTIVE_CENTER_X = (PIPE_EFFECTIVE_LEFT + PIPE_EFFECTIVE_RIGHT) // 2
PIPE_EFFECTIVE_CENTER_Y = (PIPE_EFFECTIVE_TOP + PIPE_EFFECTIVE_BOTTOM) // 2
# 有效内腔坐标固定后，不再把检测到的横向边界吸附到画面边缘。
EDGE_SNAP_PX = 0


# ╔══════════════════════════════════════════╗
# ║  4. 对齐与锁定参数                       ║
# ╚══════════════════════════════════════════╝

# 管道中心与摄像头中心允许的水平偏差。
CENTER_TOL_X = 4

# 管道中心与摄像头中心允许的垂直偏差。
CENTER_TOL_Y = 5

# 管道矩形左右边界与画面左右边界允许的间隙。
SIDE_TOL_PX = 5

# 连续满足多少帧后进入锁定。
LOCK_CONFIRM_FRAMES = 12

# 连续偏离多少帧后解除锁定。
# 用于防止一帧抖动造成绿色轮廓闪烁。
UNLOCK_CONFIRM_FRAMES = 4

# 检测结果平滑系数。
#
# 越小越稳定，但响应越慢。
# 越大响应越快，但抖动更明显。
SMOOTH_ALPHA = 0.30


# ╔══════════════════════════════════════════╗
# ║  5. 辅助函数                             ║
# ╚══════════════════════════════════════════╝

DEVICE_CALIBRATION_PATH = "/root/calibration_data.json"
LOCAL_CALIBRATION_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "calibration_data.json",
)

CALIBRATION_DEFAULTS = {
    "schema_version": 3,
    "reference_width": CAM_W,
    "reference_height": CAM_H,
    "axis_start": [float(PIPE_EFFECTIVE_LEFT), float(PIPE_EFFECTIVE_CENTER_Y)],
    "axis_end": [float(PIPE_EFFECTIVE_RIGHT), float(PIPE_EFFECTIVE_CENTER_Y)],
    "axis_start_cm": -12.5,
    "axis_end_cm": 12.5,
    "ruler_min_cm": -5.0,
    "ruler_max_cm": 5.0,
    "camera_height_cm": 17.6,
    "pipe_bounds": [float(PIPE_EFFECTIVE_LEFT), float(PIPE_EFFECTIVE_TOP), float(PIPE_EFFECTIVE_RIGHT), float(PIPE_EFFECTIVE_BOTTOM)],
    "pipe_inner_rgb_low": [35, 45, 25],
    "pipe_inner_rgb_high": [185, 205, 175],
    "pipe_outer_rgb_low": [125, 125, 125],
    "pipe_outer_rgb_high": [255, 255, 255],
    "ball_diameter_cm": 1.0,
}


def calibration_output_path():
    if os.path.isdir("/root"):
        return DEVICE_CALIBRATION_PATH
    return LOCAL_CALIBRATION_PATH


def save_detected_alignment(left, right, top, bottom, center_y, path=None):
    path = path or calibration_output_path()
    data = dict(CALIBRATION_DEFAULTS)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as stream:
                recorded = json.load(stream)
            if isinstance(recorded, dict):
                data.update(recorded)
        except Exception as exc:
            print("Existing calibration ignored: {}".format(exc))

    left = float(max(0, min(int(left), CAM_W - 2)))
    right = float(max(int(left) + 1, min(int(right), CAM_W - 1)))
    top = float(max(0, min(int(top), CAM_H - 2)))
    bottom = float(max(int(top) + 1, min(int(bottom), CAM_H - 1)))
    center_y = float(max(0, min(int(center_y), CAM_H - 1)))

    data.update(
        {
            "schema_version": 3,
            "reference_width": CAM_W,
            "reference_height": CAM_H,
            "axis_start": [left, center_y],
            "axis_end": [right, center_y],
            "axis_start_cm": -12.5,
            "axis_end_cm": 12.5,
            "ruler_min_cm": -5.0,
            "ruler_max_cm": 5.0,
            "camera_height_cm": 17.6,
            "pipe_bounds": [left, top, right, bottom],
            "ball_diameter_cm": 1.0,
            "reference_pixels_per_cm": (right - left) / 25.0,
            "full_width_pipe_calibrated": True,
        }
    )

    temporary_path = path + ".tmp"
    with open(temporary_path, "w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")
    replace = getattr(os, "replace", None)
    if replace is not None:
        replace(temporary_path, path)
    else:
        if os.path.exists(path):
            os.remove(path)
        os.rename(temporary_path, path)
    return path, data

def find_longest_run(mask):
    '''
    在一维布尔数组中寻找最长的连续 True 区域。

    Returns:
        (start, end) 或 None
    '''

    best_start = -1
    best_end = -1
    current_start = -1

    for i in range(len(mask)):

        if mask[i]:
            if current_start < 0:
                current_start = i

        else:
            if current_start >= 0:
                current_end = i - 1

                if (
                    best_start < 0 or
                    current_end - current_start >
                    best_end - best_start
                ):
                    best_start = current_start
                    best_end = current_end

                current_start = -1

    # 处理一直延伸到数组末尾的区域。
    if current_start >= 0:
        current_end = len(mask) - 1

        if (
            best_start < 0 or
            current_end - current_start >
            best_end - best_start
        ):
            best_start = current_start
            best_end = current_end

    if best_start < 0:
        return None

    return best_start, best_end


def smooth_geometry(current, previous):
    '''
    对管道四条边界进行指数平滑。
    '''

    if previous is None:
        return {
            "left": float(current["left"]),
            "right": float(current["right"]),
            "top": float(current["top"]),
            "bottom": float(current["bottom"]),
        }

    alpha = SMOOTH_ALPHA

    return {
        "left": (
            alpha * current["left"] +
            (1.0 - alpha) * previous["left"]
        ),
        "right": (
            alpha * current["right"] +
            (1.0 - alpha) * previous["right"]
        ),
        "top": (
            alpha * current["top"] +
            (1.0 - alpha) * previous["top"]
        ),
        "bottom": (
            alpha * current["bottom"] +
            (1.0 - alpha) * previous["bottom"]
        ),
    }


# ╔══════════════════════════════════════════╗
# ║  6. 管道检测核心函数                     ║
# ╚══════════════════════════════════════════╝

def find_pipe_by_horizontal_edges(img_cv):
    '''
    检测管道上下两条水平边缘，并估计管道左右范围。

    步骤：
        1. 灰度化和滤波
        2. Sobel-Y 提取水平边缘
        3. 按行统计边缘强度
        4. 搜索距离符合管道高度的两条边缘
        5. 在上下边缘附近按列统计边缘强度
        6. 找到最长连续水平区域，作为管道左右范围

    Returns:
        dict | None
    '''

    img_h, img_w = img_cv.shape[:2]

    roi_top = max(
        0,
        min(PIPE_ROI_TOP, img_h - 1)
    )

    roi_bottom = max(
        roi_top + 1,
        min(PIPE_ROI_BOTTOM, img_h)
    )

    # ── 6.1 RGB 转灰度 ──
    gray = cv2.cvtColor(
        img_cv,
        cv2.COLOR_RGB2GRAY
    )

    # ── 6.2 高斯滤波 ──
    blur = cv2.GaussianBlur(
        gray,
        (GAUSSIAN_KERNEL, GAUSSIAN_KERNEL),
        0
    )

    # ── 6.3 截取垂直 ROI ──
    roi = blur[
        roi_top:roi_bottom,
        :
    ]

    if roi.size == 0:
        return None

    # ── 6.4 Sobel-Y ──
    #
    # dy=1 用于突出水平边缘。
    grad_y = cv2.Sobel(
        roi,
        cv2.CV_16S,
        0,
        1,
        ksize=3
    )

    edge_y = cv2.convertScaleAbs(grad_y)

    # ── 6.5 统计每一行平均边缘强度 ──
    core_left = min(
        PIPE_X_MARGIN,
        max(0, img_w - 2)
    )

    core_right = max(
        core_left + 1,
        img_w - PIPE_X_MARGIN
    )

    row_core = edge_y[
        :,
        core_left:core_right
    ]

    row_score = np.mean(
        row_core,
        axis=1
    ).astype(np.float32)

    if len(row_score) <= PIPE_MIN_HEIGHT:
        return None

    # ── 6.6 平滑行强度曲线 ──
    smooth_size = ROW_SMOOTH_SIZE

    if smooth_size < 1:
        smooth_size = 1

    if smooth_size % 2 == 0:
        smooth_size += 1

    max_size = len(row_score)

    if max_size % 2 == 0:
        max_size -= 1

    smooth_size = min(
        smooth_size,
        max_size
    )

    if smooth_size > 1:
        row_score = cv2.GaussianBlur(
            row_score.reshape(-1, 1),
            (1, smooth_size),
            0
        ).reshape(-1)

    # ── 6.7 搜索上下边缘组合 ──
    best_pair = None
    best_pair_score = -1.0

    row_count = len(row_score)

    for top_index in range(row_count):

        bottom_start = (
            top_index +
            PIPE_MIN_HEIGHT
        )

        bottom_end = min(
            top_index + PIPE_MAX_HEIGHT,
            row_count - 1
        )

        if bottom_start > bottom_end:
            continue

        for bottom_index in range(
            bottom_start,
            bottom_end + 1
        ):

            pair_score = float(
                row_score[top_index] +
                row_score[bottom_index]
            )

            if pair_score > best_pair_score:
                best_pair_score = pair_score
                best_pair = (
                    top_index,
                    bottom_index
                )

    if best_pair is None:
        return None

    top_index, bottom_index = best_pair

    top_score = float(
        row_score[top_index]
    )

    bottom_score = float(
        row_score[bottom_index]
    )

    # ── 6.8 判断两条边缘是否足够明显 ──
    baseline = float(
        np.median(row_score)
    )

    spread = float(
        np.std(row_score)
    )

    required_row_score = max(
        MIN_ROW_EDGE_SCORE,
        baseline + ROW_SCORE_SIGMA * spread
    )

    if top_score < required_row_score:
        return None

    if bottom_score < required_row_score:
        return None

    # ── 6.9 估计管道左右范围 ──
    #
    # 分别在上边缘和下边缘附近取一个小条带，
    # 对每一列取最大梯度。
    top_band_start = max(
        0,
        top_index - EDGE_BAND_HALF_HEIGHT
    )

    top_band_end = min(
        edge_y.shape[0],
        top_index + EDGE_BAND_HALF_HEIGHT + 1
    )

    bottom_band_start = max(
        0,
        bottom_index - EDGE_BAND_HALF_HEIGHT
    )

    bottom_band_end = min(
        edge_y.shape[0],
        bottom_index + EDGE_BAND_HALF_HEIGHT + 1
    )

    top_profile = np.max(
        edge_y[
            top_band_start:top_band_end,
            :
        ],
        axis=0
    ).astype(np.float32)

    bottom_profile = np.max(
        edge_y[
            bottom_band_start:bottom_band_end,
            :
        ],
        axis=0
    ).astype(np.float32)

    # 几何平均要求上下边缘同时存在。
    #
    # 某一侧只有一条边缘很强时，
    # 综合值不会变得过高。
    column_score = np.sqrt(
        top_profile *
        bottom_profile
    )

    column_mask = (
        column_score >=
        MIN_COLUMN_EDGE_SCORE
    ).astype(np.uint8) * 255

    # ── 水平闭运算，连接断裂边缘 ──
    close_size = max(
        1,
        COLUMN_CLOSE_KERNEL
    )

    close_kernel = np.ones(
        (1, close_size),
        dtype=np.uint8
    )

    column_mask = cv2.morphologyEx(
        column_mask.reshape(1, -1),
        cv2.MORPH_CLOSE,
        close_kernel
    ).reshape(-1)

    # ── 水平开运算，去除小碎片 ──
    open_size = max(
        1,
        COLUMN_OPEN_KERNEL
    )

    open_kernel = np.ones(
        (1, open_size),
        dtype=np.uint8
    )

    column_mask = cv2.morphologyEx(
        column_mask.reshape(1, -1),
        cv2.MORPH_OPEN,
        open_kernel
    ).reshape(-1)

    longest = find_longest_run(
        column_mask > 0
    )

    if longest is None:
        return None

    detected_left, detected_right = longest

    # 上下边缘必须完整覆盖蓝框所示的有效内腔，否则本帧不参与标定。
    if (
        detected_left > PIPE_EFFECTIVE_LEFT or
        detected_right < PIPE_EFFECTIVE_RIGHT
    ):
        return None

    # 横向端点不是画面边缘，而是实际可供钢球运动的水管内腔端点。
    left_x = PIPE_EFFECTIVE_LEFT
    right_x = PIPE_EFFECTIVE_RIGHT

    # 边界接近画面端部时，吸附到端部。
    if left_x <= EDGE_SNAP_PX:
        left_x = 0

    if right_x >= img_w - 1 - EDGE_SNAP_PX:
        right_x = img_w - 1

    pipe_width = (
        right_x -
        left_x +
        1
    )

    if (
        pipe_width <
        img_w * MIN_PIPE_WIDTH_RATIO
    ):
        return None

    # ── 6.10 转换成原图坐标 ──
    top_y = (
        roi_top +
        top_index
    )

    bottom_y = (
        roi_top +
        bottom_index
    )

    if bottom_y <= top_y:
        return None

    return {
        "left": left_x,
        "right": right_x,
        "top": top_y,
        "bottom": bottom_y,

        "top_score": top_score,
        "bottom_score": bottom_score,
        "pair_score": best_pair_score,
        "required_row_score": required_row_score,
    }


# ╔══════════════════════════════════════════╗
# ║  7. 主函数                               ║
# ╚══════════════════════════════════════════╝

def run_pipe_alignment():

    cam = camera.Camera(
        CAM_W,
        CAM_H
    )

    disp = display.Display()

    # 平滑后的管道位置。
    smooth_state = None

    # 锁定状态。
    locked = False

    # 连续对齐帧计数。
    aligned_frames = 0

    # 连续偏离帧计数。
    misaligned_frames = 0

    while not app.need_exit():

        # ── 7.1 获取图像 ──
        img = cam.read()

        img_cv = image.image2cv(
            img,
            False,
            False
        )

        img_h, img_w = img_cv.shape[:2]

        # 摄像头画面中心。
        camera_cx = img_w // 2
        camera_cy = img_h // 2

        # ── 7.2 检测管道 ──
        pipe_raw = find_pipe_by_horizontal_edges(
            img_cv
        )

        show_img = img

        # ════════════════════════════════════
        # 绘制摄像头中心
        # ════════════════════════════════════

        cross_size = 12

        # 白色水平线。
        show_img.draw_line(
            camera_cx - cross_size,
            camera_cy,
            camera_cx + cross_size,
            camera_cy,
            image.COLOR_WHITE,
            thickness=2
        )

        # 白色垂直线。
        show_img.draw_line(
            camera_cx,
            camera_cy - cross_size,
            camera_cx,
            camera_cy + cross_size,
            image.COLOR_WHITE,
            thickness=2
        )

        # 摄像头中心的小圆。
        show_img.draw_circle(
            camera_cx,
            camera_cy,
            3,
            image.COLOR_WHITE,
            thickness=-1
        )

        if pipe_raw is not None:

            # ── 7.3 平滑检测结果 ──
            smooth_state = smooth_geometry(
                pipe_raw,
                smooth_state
            )

            left_x = int(
                round(smooth_state["left"])
            )

            right_x = int(
                round(smooth_state["right"])
            )

            top_y = int(
                round(smooth_state["top"])
            )

            bottom_y = int(
                round(smooth_state["bottom"])
            )

            # 坐标限幅。
            left_x = max(
                0,
                min(left_x, img_w - 1)
            )

            right_x = max(
                left_x,
                min(right_x, img_w - 1)
            )

            top_y = max(
                0,
                min(top_y, img_h - 1)
            )

            bottom_y = max(
                top_y,
                min(bottom_y, img_h - 1)
            )

            pipe_w = (
                right_x -
                left_x +
                1
            )

            pipe_h = (
                bottom_y -
                top_y +
                1
            )

            # 管道矩形中心。
            pipe_cx = (
                left_x +
                right_x
            ) // 2

            pipe_cy = (
                top_y +
                bottom_y
            ) // 2

            # ── 7.4 计算中心偏差 ──
            #
            # dx > 0：
            # 管道中心位于摄像头中心右侧。
            #
            # dy > 0：
            # 管道中心位于摄像头中心下方。
            # 以蓝框对应的有效内腔中心为参考，而不是强制要求水管占满画面。
            dx = pipe_cx - PIPE_EFFECTIVE_CENTER_X
            dy = pipe_cy - PIPE_EFFECTIVE_CENTER_Y

            # 管道矩形与左右画面边缘的距离。
            left_gap = left_x - PIPE_EFFECTIVE_LEFT
            right_gap = right_x - PIPE_EFFECTIVE_RIGHT

            # ── 7.5 对齐条件 ──
            center_x_ok = (
                abs(dx) <= CENTER_TOL_X
            )

            center_y_ok = (
                abs(dy) <= CENTER_TOL_Y
            )

            left_side_ok = (
                abs(left_gap) <= SIDE_TOL_PX
            )

            right_side_ok = (
                abs(right_gap) <= SIDE_TOL_PX
            )

            center_ok = (
                center_x_ok and
                center_y_ok
            )

            sides_ok = (
                left_side_ok and
                right_side_ok
            )

            aligned_now = (
                center_ok and
                sides_ok
            )

            # ── 7.6 锁定状态机 ──
            if aligned_now:

                aligned_frames += 1
                misaligned_frames = 0

                if (
                    aligned_frames >=
                    LOCK_CONFIRM_FRAMES and
                    not locked
                ):
                    try:
                        saved_path, saved_data = save_detected_alignment(
                            left_x,
                            right_x,
                            top_y,
                            bottom_y,
                            pipe_cy,
                        )
                        locked = True
                        print("Calibration saved: {}".format(saved_path))
                        print(
                            "axis: {} -> {} maps -12.5cm -> +12.5cm".format(
                                saved_data["axis_start"],
                                saved_data["axis_end"],
                            )
                        )
                    except Exception as exc:
                        locked = False
                        print("Calibration save failed: {}".format(exc))

            else:

                aligned_frames = 0
                misaligned_frames += 1

                if (
                    misaligned_frames >=
                    UNLOCK_CONFIRM_FRAMES
                ):
                    locked = False
            if locked:
                outline_color = image.COLOR_GREEN
                center_color = image.COLOR_GREEN
            else:
                outline_color = image.COLOR_YELLOW
                center_color = image.COLOR_RED

            # ── 7.7 绘制管道包围矩形 ──
            show_img.draw_rect(
                left_x,
                top_y,
                pipe_w,
                pipe_h,
                outline_color,
                thickness=3
            )

            # 绘制管道中心。
            show_img.draw_circle(
                pipe_cx,
                pipe_cy,
                5,
                center_color,
                thickness=-1
            )

            # 管道中心十字。
            pipe_cross_size = 8

            show_img.draw_line(
                pipe_cx - pipe_cross_size,
                pipe_cy,
                pipe_cx + pipe_cross_size,
                pipe_cy,
                center_color,
                thickness=2
            )

            show_img.draw_line(
                pipe_cx,
                pipe_cy - pipe_cross_size,
                pipe_cx,
                pipe_cy + pipe_cross_size,
                center_color,
                thickness=2
            )

            # 连接摄像头中心和管道中心。
            # 两点重合时，这条线会接近零长度。
            show_img.draw_line(
                camera_cx,
                camera_cy,
                pipe_cx,
                pipe_cy,
                outline_color,
                thickness=1
            )

            # ── 7.8 状态文本 ──
            if locked:
                status_text = "LOCKED"
                status_color = image.COLOR_GREEN

            elif aligned_now:
                status_text = (
                    f"HOLD "
                    f"{aligned_frames}/"
                    f"{LOCK_CONFIRM_FRAMES}"
                )
                status_color = image.COLOR_YELLOW

            else:
                status_text = "ALIGNING"
                status_color = image.COLOR_YELLOW

            show_img.draw_string(
                8,
                8,
                status_text,
                status_color,
                scale=1
            )

            # 显示两个中心的实际坐标。
            show_img.draw_string(
                8,
                28,
                (
                    f"ref=({PIPE_EFFECTIVE_CENTER_X},{PIPE_EFFECTIVE_CENTER_Y}) "
                    f"pipe=({pipe_cx},{pipe_cy})"
                ),
                image.COLOR_WHITE,
                scale=1
            )

            # 显示中心偏差。
            show_img.draw_string(
                8,
                48,
                (
                    f"dx={dx:+d} dy={dy:+d} "
                    f"L={left_gap} R={right_gap}"
                ),
                status_color,
                scale=1
            )

            # 显示中心和两侧是否满足要求。
            center_text = (
                "OK" if center_ok else "--"
            )

            side_text = (
                "OK" if sides_ok else "--"
            )

            show_img.draw_string(
                8,
                68,
                (
                    f"CENTER:{center_text} "
                    f"SIDES:{side_text}"
                ),
                status_color,
                scale=1
            )

        else:
            # ── 7.9 未检测到管道 ──
            smooth_state = None
            aligned_frames = 0

            misaligned_frames += 1

            if (
                misaligned_frames >=
                UNLOCK_CONFIRM_FRAMES
            ):
                locked = False

            show_img.draw_string(
                8,
                8,
                "NO PIPE",
                image.COLOR_RED,
                scale=1
            )

            show_img.draw_string(
                8,
                28,
                (
                    f"camera center="
                    f"({camera_cx},{camera_cy})"
                ),
                image.COLOR_WHITE,
                scale=1
            )

        # ── 7.10 FPS ──
        fps = time.fps()

        if fps > 0:
            show_img.draw_string(
                8,
                88,
                f"fps: {fps:.1f}",
                image.COLOR_WHITE,
                scale=1
            )

        disp.show(show_img)


# ╔══════════════════════════════════════════╗
# ║  8. 程序入口                             ║
# ╚══════════════════════════════════════════╝

if __name__ == '__main__':
    run_pipe_alignment()
