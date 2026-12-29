# MaixPro 训练集快速采集程序
# 屏幕实时预览，触摸屏点击拍照，自动保存到 /root/capture/
# 文件名按序号递增，断电重启不会覆盖

from maix import camera, display, image, app, time, touchscreen

import os
import gc

# ========== 配置 ==========
SAVE_DIR = "/root/capture"       # 保存目录
IMG_PREFIX = "img"               # 文件名前缀，如 img_0001.jpg
VERSION = "v1.1.2"
# 从高到低尝试 4:3 分辨率，宽高均为 32 的倍数且不超过 RGB888 上限。
CAM_SIZES = ((1408, 1056), (1280, 960), (960, 720), (640, 480))
PREVIEW_W = 640                   # 保持原屏幕预览宽度
PREVIEW_H = 480                   # 保持原屏幕预览高度
# ==========================

os.makedirs(SAVE_DIR, exist_ok=True)

# 找到已有文件最大编号，避免覆盖
max_idx = 0
for f in os.listdir(SAVE_DIR):
    if f.startswith(IMG_PREFIX) and f.endswith(".jpg"):
        try:
            num = int(f.replace(IMG_PREFIX + "_", "").replace(".jpg", ""))
            if num > max_idx:
                max_idx = num
        except:
            pass
idx = max_idx + 1

def open_camera():
    print(f"[CAM] 数据采集 {VERSION}：开始检测 RGB888 分辨率", flush=True)
    last_error = None
    for w, h in CAM_SIZES:
        candidate = None
        frame = None
        try:
            print(f"[CAM] 尝试 {w}x{h}", flush=True)
            candidate = camera.Camera(w, h, image.Format.FMT_RGB888)
            # 实际读取一帧，防止初始化成功但没有正确输出。
            for _ in range(3):
                frame = candidate.read()
                if frame is not None:
                    break
                time.sleep(0.1)
            if frame is None:
                raise RuntimeError("未读取到相机帧")
            actual = (frame.width(), frame.height())
            if actual != (w, h):
                raise RuntimeError(f"实际帧 {actual[0]}x{actual[1]} 与请求不符")
            print(f"[CAM] 实际拍摄分辨率：{actual[0]}x{actual[1]}", flush=True)
            if actual == (640, 480):
                print("[CAM] 提示：高清模式均未成功，已退回原始分辨率。", flush=True)
            return candidate
        except Exception as exc:
            last_error = exc
            print(f"[CAM] {w}x{h} 初始化失败：{exc}", flush=True)
            frame = None
            if candidate is not None:
                try:
                    candidate.close()
                except Exception as close_error:
                    print(f"[CAM] 关闭相机失败：{close_error}", flush=True)
            candidate = None
            gc.collect()
            time.sleep(0.2)
    raise RuntimeError(f"所有分辨率均初始化失败：{last_error}")


cam = open_camera()
disp = display.Display()
ts = touchscreen.TouchScreen()

last_capture_time = 0
CAPTURE_INTERVAL = 500  # 防抖间隔（毫秒）

print(f"采集程序启动，保存到 {SAVE_DIR}")
print(f"起始编号: {idx}")
print("点击屏幕拍照，按设备按键退出")

while not app.need_exit():
    raw = cam.read()
    if raw is None:
        continue

    # 触摸检测
    pressed, pressed_x, pressed_y = False, 0, 0
    try:
        t = ts.read()
        if t is not None:
            pressed, pressed_x, pressed_y = t
    except:
        pass

    now = time.ticks_ms()

    if pressed and (now - last_capture_time > CAPTURE_INTERVAL):
        last_capture_time = now
        filename = f"{IMG_PREFIX}_{idx:04d}.jpg"
        filepath = os.path.join(SAVE_DIR, filename)
        raw.save(filepath)              # 保存原始高清帧，不缩放、不绘制提示
        print(f"[{idx}] {filepath} 已保存")
        idx += 1

    # 只缩小预览，保持原界面尺寸与绘制效果
    img = raw.resize(PREVIEW_W, PREVIEW_H)

    # 屏幕提示
    msg1 = f"拍摄数量: {idx - 1}"
    msg2 = "点击屏幕拍照"
    img.draw_string(10, 10, msg1, color=image.COLOR_GREEN, scale=1.5)
    img.draw_string(10, 40, msg2, color=image.COLOR_WHITE, scale=1.2)
    # 十字准心
    cx, cy = PREVIEW_W // 2, PREVIEW_H // 2
    img.draw_line(cx - 20, cy, cx + 20, cy, color=image.COLOR_RED)
    img.draw_line(cx, cy - 20, cx, cy + 20, color=image.COLOR_RED)

    if pressed:
        # 拍照闪烁效果
        img.draw_rect(0, 0, PREVIEW_W, PREVIEW_H, color=image.COLOR_WHITE, thickness=6)

    disp.show(img)
