"""MaixCAM 低开销画面绘制：动态中轴、钢球准星和厘米标尺。"""

from maix import app, camera, display, image, time

from ball_position import AxisTransform
from calibration_store import axis_for_frame, load_calibration


PANEL_COLOR = image.Color.from_rgb(0, 0, 0)
AXIS_COLOR = image.Color.from_rgb(0, 220, 255)
ZERO_COLOR = image.Color.from_rgb(255, 220, 0)
PIPE_COLOR = image.Color.from_rgb(255, 80, 80)
BALL_COLOR = image.Color.from_rgb(0, 235, 80)
MINOR_COLOR = image.Color.from_rgb(112, 126, 140)


def draw_ball_reticle(img, center_x, center_y, radius_px=None, color=BALL_COLOR):
    """以小球质心和半径绘制圆准星，不绘制外接矩形。"""
    center_x = int(round(center_x))
    center_y = int(round(center_y))
    if radius_px is None:
        radius = 6
    else:
        radius = int(round(radius_px))
        radius = max(3, min(24, radius))
    img.draw_circle(center_x, center_y, radius, color, 2)
    img.draw_cross(center_x, center_y, color, max(10, radius * 2), 1)


class VisionRenderer:
    """所有固定几何在初始化缓存；动态标尺只计算三个点。"""

    __slots__ = (
        "width", "height", "axis_transform", "axis_start", "axis_end",
        "zero_point", "pipe_bounds", "draw_full_ruler", "draw_axis_endpoints",
        "draw_projected_marker", "draw_diagnostics", "ruler_min", "ruler_max",
        "panel_height", "ruler_panel_height", "ruler_panel_top", "ruler_baseline_y",
    )

    def __init__(
        self,
        width,
        height,
        axis_transform,
        calibration,
        draw_full_ruler=True,
        draw_axis_endpoints=False,
        draw_projected_marker=False,
        draw_diagnostics=True,
    ):
        self.width = int(width)
        self.height = int(height)
        self.axis_transform = axis_transform
        self.axis_start = (int(round(axis_transform.x0)), int(round(axis_transform.y0)))
        self.axis_end = (int(round(axis_transform.x1)), int(round(axis_transform.y1)))
        self.zero_point = (int(round(axis_transform.zero_point[0])), int(round(axis_transform.zero_point[1])))
        self.draw_full_ruler = bool(draw_full_ruler)
        self.draw_axis_endpoints = bool(draw_axis_endpoints)
        self.draw_projected_marker = bool(draw_projected_marker)
        self.draw_diagnostics = bool(draw_diagnostics)
        self.ruler_min = -5.0
        self.ruler_max = 5.0
        self.panel_height = 38
        self.ruler_panel_height = min(36, max(28, self.height // 4))
        self.ruler_panel_top = self.height - self.ruler_panel_height
        self.ruler_baseline_y = self.height - 7

        bounds = calibration.get("pipe_bounds")
        if bounds and len(bounds) == 4:
            sx = (self.width - 1) / float(calibration["reference_width"] - 1)
            sy = (self.height - 1) / float(calibration["reference_height"] - 1)
            self.pipe_bounds = (
                int(round(float(bounds[0]) * sx)),
                int(round(float(bounds[1]) * sy)),
                int(round(float(bounds[2]) * sx)),
                int(round(float(bounds[3]) * sy)),
            )
        else:
            self.pipe_bounds = None

    def _position_x(self, position_cm, pixels_per_cm):
        unit_x = self.axis_transform.dx / self.axis_transform.axis_length
        return int(round(self.zero_point[0] + unit_x * float(position_cm) * float(pixels_per_cm)))

    def _draw_dynamic_ruler(self, img, pixels_per_cm):
        if not self.draw_full_ruler:
            return
        scale = max(0.1, float(pixels_per_cm))
        x_min = self._position_x(self.ruler_min, scale)
        x_zero = self._position_x(0.0, scale)
        x_max = self._position_x(self.ruler_max, scale)
        img.draw_rect(0, self.ruler_panel_top, self.width, self.ruler_panel_height, PANEL_COLOR, -1)
        img.draw_line(0, self.ruler_panel_top, self.width - 1, self.ruler_panel_top, MINOR_COLOR, 1)
        img.draw_line(x_min, self.ruler_baseline_y, x_max, self.ruler_baseline_y, AXIS_COLOR, 2)
        for tick_x, label, color, size in (
            (x_min, "-5cm", AXIS_COLOR, 1),
            (x_zero, "0cm", ZERO_COLOR, 2),
            (x_max, "+5cm", AXIS_COLOR, 1),
        ):
            img.draw_line(tick_x, self.ruler_baseline_y - (13 if size == 2 else 8), tick_x, self.ruler_baseline_y, color, size)
            label_width = int(image.string_size(label).width())
            left = max(1, min(self.width - label_width - 1, tick_x - label_width // 2))
            img.draw_string(left, self.ruler_panel_top + 2, label, color=color)

    def draw_guides(self, img, pixels_per_cm=None):
        """绘制红色管道预估轮廓、动态中轴和动态三点标尺。"""
        start_x, start_y = self.axis_start
        end_x, end_y = self.axis_end
        if self.pipe_bounds is not None:
            left, top, right, bottom = self.pipe_bounds
            img.draw_rect(left, top, max(1, right - left), max(1, bottom - top), PIPE_COLOR, 1)
        img.draw_line(start_x, start_y, end_x, end_y, AXIS_COLOR, 2)
        if self.draw_axis_endpoints:
            img.draw_cross(start_x, start_y, AXIS_COLOR, 7, 2)
            img.draw_cross(end_x, end_y, AXIS_COLOR, 7, 2)
        img.draw_cross(self.zero_point[0], self.zero_point[1], ZERO_COLOR, 9, 2)
        if pixels_per_cm is None:
            pixels_per_cm = self.axis_transform.axis_length / abs(self.axis_transform.cm_span)
        self._draw_dynamic_ruler(img, pixels_per_cm)

    def draw_dynamic(self, img, ball_x, ball_y, ball_radius_px, projected_x, projected_y, position_cm, pixels_per_cm):
        if ball_x is not None:
            draw_ball_reticle(img, ball_x, ball_y, ball_radius_px, BALL_COLOR)
            if self.draw_projected_marker and projected_x is not None:
                img.draw_circle(int(round(projected_x)), int(round(projected_y)), 3, ZERO_COLOR, -1)
        if position_cm is not None and self.draw_full_ruler:
            marker_x = self._position_x(position_cm, pixels_per_cm)
            img.draw_circle(marker_x, self.ruler_baseline_y, 4, image.COLOR_GREEN, -1)

    def draw_status(
        self,
        img,
        position_cm,
        velocity_cm_s,
        acceleration_cm_s2,
        loop_fps,
    ):
        img.draw_rect(0, 0, self.width, self.panel_height, PANEL_COLOR, -1)
        if position_cm is None:
            img.draw_string(4, 3, "D --  V --  A --", color=image.COLOR_RED)
        else:
            velocity = float(velocity_cm_s or 0.0)
            acceleration = float(acceleration_cm_s2 or 0.0)
            img.draw_string(
                4,
                3,
                "D:{:+.2f}cm V:{:+.1f} A:{:+.1f}".format(
                    position_cm, velocity, acceleration
                ),
                color=image.COLOR_WHITE,
            )
        img.draw_string(
            4,
            20,
            "FPS:{:.1f}".format(max(0.0, float(loop_fps or 0.0))),
            color=BALL_COLOR,
        )

    def render(
        self,
        img,
        ball_x,
        ball_y,
        projected_x,
        projected_y,
        position_cm,
        velocity_cm_s,
        acceleration_cm_s2,
        loop_fps,
        ball_radius_px=None,
        pixels_per_cm=None,
    ):
        if pixels_per_cm is None:
            pixels_per_cm = (
                self.axis_transform.axis_length
                / abs(self.axis_transform.cm_span)
            )
        self.draw_guides(img, pixels_per_cm)
        self.draw_dynamic(
            img,
            ball_x,
            ball_y,
            ball_radius_px,
            projected_x,
            projected_y,
            position_cm,
            pixels_per_cm,
        )
        self.draw_status(
            img,
            position_cm,
            velocity_cm_s,
            acceleration_cm_s2,
            loop_fps,
        )


def _close_resource(resource, method_name, label):
    if resource is None:
        return
    method = getattr(resource, method_name, None)
    if method is None:
        return
    try:
        method()
    except Exception as exc:
        print("{} cleanup failed: {}".format(label, exc))


def run_camera_display(calibration=None):
    """不加载神经网络，预览已保存的动态标定。"""
    calibration = calibration or load_calibration()
    width = int(calibration["reference_width"])
    height = int(calibration["reference_height"])
    cam = None
    disp = None
    try:
        cam = camera.Camera(width, height)
        disp = display.Display()
        axis_start, axis_end = axis_for_frame(calibration, width, height)
        transform = AxisTransform(axis_start, axis_end, calibration["axis_start_cm"], calibration["axis_end_cm"])
        renderer = VisionRenderer(width, height, transform, calibration, draw_full_ruler=True, draw_axis_endpoints=True, draw_diagnostics=False)
        scale = transform.axis_length / abs(transform.cm_span)
        while not app.need_exit():
            img = cam.read()
            if img is None:
                time.sleep_ms(10)
                continue
            renderer.draw_guides(img, scale)
            img.draw_rect(0, 0, width, 24, PANEL_COLOR, -1)
            img.draw_string(6, 5, "CALIBRATION  PIPE AXIS READY", color=image.COLOR_WHITE)
            disp.show(img)
    finally:
        _close_resource(cam, "close", "camera")
        _close_resource(disp, "close", "display")