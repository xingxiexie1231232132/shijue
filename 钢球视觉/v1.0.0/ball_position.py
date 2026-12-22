"""钢球追踪使用的轴向几何和自适应滤波。

正式循环使用 AxisTransform：所有固定轴参数只在启动时计算一次。
模块不依赖 MaixPy，可直接进行本地单元测试。
"""

import math


class AxisTransform:
    """预计算二维画面坐标与水管轴向物理坐标之间的变换。"""

    __slots__ = (
        "x0",
        "y0",
        "x1",
        "y1",
        "dx",
        "dy",
        "inverse_length_squared",
        "axis_length",
        "start_cm",
        "end_cm",
        "cm_span",
        "zero_ratio",
        "zero_point",
    )

    def __init__(self, axis_start, axis_end, start_position_cm, end_position_cm):
        self.x0 = float(axis_start[0])
        self.y0 = float(axis_start[1])
        self.x1 = float(axis_end[0])
        self.y1 = float(axis_end[1])
        self.dx = self.x1 - self.x0
        self.dy = self.y1 - self.y0

        length_squared = self.dx * self.dx + self.dy * self.dy
        if length_squared <= 0.0:
            raise ValueError("calibration endpoints must be different")
        self.inverse_length_squared = 1.0 / length_squared
        self.axis_length = math.sqrt(length_squared)

        self.start_cm = float(start_position_cm)
        self.end_cm = float(end_position_cm)
        self.cm_span = self.end_cm - self.start_cm
        if self.cm_span == 0.0:
            raise ValueError("physical calibration positions must be different")

        self.zero_ratio = -self.start_cm / self.cm_span
        self.zero_point = self.point(self.zero_ratio)

    def point(self, ratio):
        """返回轴向比例对应的画面坐标。"""
        return (
            self.x0 + float(ratio) * self.dx,
            self.y0 + float(ratio) * self.dy,
        )

    def ratio_for_position(self, position_cm):
        """把物理位置换算为轴向比例。"""
        return (float(position_cm) - self.start_cm) / self.cm_span

    def position_for_ratio(self, ratio):
        """把轴向比例换算为物理位置。"""
        return self.start_cm + float(ratio) * self.cm_span

    def measure(self, x, y):
        """一次完成投影、距离、物理位置和投影点计算。"""
        relative_x = float(x) - self.x0
        relative_y = float(y) - self.y0
        ratio = (
            relative_x * self.dx + relative_y * self.dy
        ) * self.inverse_length_squared
        projected_x = self.x0 + ratio * self.dx
        projected_y = self.y0 + ratio * self.dy
        perpendicular_x = relative_x - ratio * self.dx
        perpendicular_y = relative_y - ratio * self.dy
        distance = math.sqrt(
            perpendicular_x * perpendicular_x
            + perpendicular_y * perpendicular_y
        )
        return (
            self.start_cm + ratio * self.cm_span,
            ratio,
            distance,
            projected_x,
            projected_y,
        )

    def position_from_ratio(self, ratio, pixels_per_cm=None):
        """由轴向投影比例求位置；有钢球观测时使用实时像素比例。"""
        if pixels_per_cm is not None and float(pixels_per_cm) > 0.0:
            return (float(ratio) - self.zero_ratio) * self.axis_length / float(pixels_per_cm)
        return self.position_for_ratio(ratio)

    def measure_dynamic(self, x, y, pixels_per_cm=None):
        """投影一次，并用实时钢球直径更新轴向距离。"""
        _fixed_position, ratio, distance, projected_x, projected_y = self.measure(x, y)
        position_cm = self.position_from_ratio(ratio, pixels_per_cm)
        return position_cm, ratio, distance, projected_x, projected_y
    def velocity_cm_s(self, velocity_x, velocity_y, pixels_per_cm=None):
        """Convert projected pixel velocity with the same scale used by position."""
        if pixels_per_cm is not None and float(pixels_per_cm) > 0.0:
            axis_velocity_px_s = (
                float(velocity_x) * self.dx + float(velocity_y) * self.dy
            ) / self.axis_length
            return axis_velocity_px_s / float(pixels_per_cm)
        ratio_per_second = (
            float(velocity_x) * self.dx + float(velocity_y) * self.dy
        ) * self.inverse_length_squared
        return ratio_per_second * self.cm_span

def project_onto_axis(point, axis_start, axis_end):
    """兼容测试接口：返回轴向比例与垂直距离。"""
    transform = AxisTransform(axis_start, axis_end, 0.0, 1.0)
    _position, ratio, distance, _x, _y = transform.measure(point[0], point[1])
    return ratio, distance


def axis_point(ratio, axis_start, axis_end):
    """兼容接口：返回轴向比例对应的画面坐标。"""
    x0, y0 = axis_start
    x1, y1 = axis_end
    return (
        x0 + ratio * (x1 - x0),
        y0 + ratio * (y1 - y0),
    )


def position_from_pixel(
    point,
    axis_start,
    axis_end,
    start_position_cm,
    end_position_cm,
):
    """兼容接口：把画面点投影到轴并换算为厘米。"""
    transform = AxisTransform(
        axis_start,
        axis_end,
        start_position_cm,
        end_position_cm,
    )
    position_cm, ratio, distance, _x, _y = transform.measure(
        point[0], point[1]
    )
    return position_cm, ratio, distance


def velocity_from_pixel(
    velocity_x,
    velocity_y,
    axis_start,
    axis_end,
    start_position_cm,
    end_position_cm,
):
    """兼容接口：把像素速度换算为轴向厘米速度。"""
    transform = AxisTransform(
        axis_start,
        axis_end,
        start_position_cm,
        end_position_cm,
    )
    return transform.velocity_cm_s(velocity_x, velocity_y)


class AdaptiveAlphaBetaFilter:
    """带速度预测的二维自适应 Alpha-Beta 滤波器。"""

    __slots__ = (
        "alpha_slow",
        "alpha_fast",
        "beta_slow",
        "beta_fast",
        "inverse_fast_error_squared",
        "reset_ms",
        "x",
        "y",
        "vx",
        "vy",
        "last_ms",
    )

    def __init__(
        self,
        alpha_slow=0.20,
        alpha_fast=0.95,
        beta_slow=0.01,
        beta_fast=0.12,
        fast_error_px=10.0,
        reset_ms=250,
    ):
        if fast_error_px <= 0.0:
            raise ValueError("fast_error_px must be positive")
        self.alpha_slow = float(alpha_slow)
        self.alpha_fast = float(alpha_fast)
        self.beta_slow = float(beta_slow)
        self.beta_fast = float(beta_fast)
        self.inverse_fast_error_squared = 1.0 / (
            float(fast_error_px) * float(fast_error_px)
        )
        self.reset_ms = int(reset_ms)
        self.reset()

    def reset(self):
        self.x = None
        self.y = None
        self.vx = 0.0
        self.vy = 0.0
        self.last_ms = None

    def update(self, measured_x, measured_y, now_ms):
        measured_x = float(measured_x)
        measured_y = float(measured_y)
        if self.x is None:
            self.x = measured_x
            self.y = measured_y
            self.last_ms = now_ms
            return self.x, self.y

        dt = (now_ms - self.last_ms) * 0.001
        if dt < 0.005:
            dt = 0.005
        elif dt > 0.100:
            dt = 0.100

        predicted_x = self.x + self.vx * dt
        predicted_y = self.y + self.vy * dt
        error_x = measured_x - predicted_x
        error_y = measured_y - predicted_y

        # 与 (hypot(error) / fast_error_px) ** 2 等价，省去开方和幂运算。
        motion = (
            error_x * error_x + error_y * error_y
        ) * self.inverse_fast_error_squared
        if motion > 1.0:
            motion = 1.0

        alpha = self.alpha_slow + (
            self.alpha_fast - self.alpha_slow
        ) * motion
        beta = self.beta_slow + (
            self.beta_fast - self.beta_slow
        ) * motion

        self.x = predicted_x + alpha * error_x
        self.y = predicted_y + alpha * error_y
        inverse_dt = 1.0 / dt
        self.vx += beta * error_x * inverse_dt
        self.vy += beta * error_y * inverse_dt
        self.last_ms = now_ms
        return self.x, self.y

    def mark_missing(self, now_ms):
        if (
            self.last_ms is not None
            and now_ms - self.last_ms >= self.reset_ms
        ):
            self.reset()


class MotionKinematics:
    """Compute signed instantaneous velocity and low-noise acceleration."""

    __slots__ = ("alpha", "reset_ms", "last_velocity", "last_ms", "acceleration")

    def __init__(self, alpha=0.35, reset_ms=250):
        self.alpha = min(1.0, max(0.01, float(alpha)))
        self.reset_ms = int(reset_ms)
        self.reset()

    def reset(self):
        self.last_velocity = None
        self.last_ms = None
        self.acceleration = 0.0

    def update(self, velocity_cm_s, now_ms):
        velocity = float(velocity_cm_s)
        if self.last_velocity is None or self.last_ms is None:
            self.last_velocity = velocity
            self.last_ms = int(now_ms)
            self.acceleration = 0.0
            return velocity, self.acceleration
        elapsed_ms = int(now_ms) - self.last_ms
        if elapsed_ms <= 0 or elapsed_ms >= self.reset_ms:
            self.last_velocity = velocity
            self.last_ms = int(now_ms)
            self.acceleration = 0.0
            return velocity, self.acceleration
        dt = max(0.005, elapsed_ms * 0.001)
        measured = (velocity - self.last_velocity) / dt
        self.acceleration += self.alpha * (measured - self.acceleration)
        self.last_velocity = velocity
        self.last_ms = int(now_ms)
        return velocity, self.acceleration

    def mark_missing(self, now_ms):
        if self.last_ms is not None and int(now_ms) - self.last_ms >= self.reset_ms:
            self.reset()


def validate_calibration(
    axis_start, axis_end, start_position_cm, end_position_cm, width, height
):
    """在启动阶段验证标定点和物理量。"""
    if width <= 0 or height <= 0:
        raise ValueError("image dimensions must be positive")
    for name, point in (("start", axis_start), ("end", axis_end)):
        if not (0 <= point[0] < width and 0 <= point[1] < height):
            raise ValueError(
                "{} calibration point is outside the image".format(name)
            )
    AxisTransform(
        axis_start,
        axis_end,
        start_position_cm,
        end_position_cm,
    )


class AdaptiveBallScale:
    """Fuse the fixed pipe scale with the smoothed 1 cm ball scale."""

    __slots__ = (
        "ball_diameter_cm",
        "fixed_px_per_cm",
        "dynamic_px_per_cm",
        "current_px_per_cm",
        "alpha",
        "min_px_per_cm",
        "max_px_per_cm",
        "average_gap_ratio",
        "dynamic_only_gap_ratio",
    )

    def __init__(
        self,
        initial_px_per_cm,
        ball_diameter_cm=1.0,
        alpha=0.18,
        average_gap_ratio=0.08,
        dynamic_only_gap_ratio=0.15,
    ):
        initial = float(initial_px_per_cm)
        if initial <= 0.0:
            raise ValueError("initial scale must be positive")
        self.ball_diameter_cm = max(0.001, float(ball_diameter_cm))
        self.fixed_px_per_cm = initial
        self.dynamic_px_per_cm = initial
        self.current_px_per_cm = initial
        self.alpha = min(1.0, max(0.01, float(alpha)))
        self.average_gap_ratio = max(0.0, float(average_gap_ratio))
        self.dynamic_only_gap_ratio = max(
            self.average_gap_ratio + 0.001,
            float(dynamic_only_gap_ratio),
        )
        # Keep gross false boxes from permanently destroying the scale state.
        self.min_px_per_cm = initial * 0.35
        self.max_px_per_cm = initial * 2.50

    def update(self, diameter_px):
        diameter_px = float(diameter_px)
        if diameter_px <= 0.0:
            return self.current_px_per_cm

        candidate = diameter_px / self.ball_diameter_cm
        if candidate < self.min_px_per_cm:
            candidate = self.min_px_per_cm
        elif candidate > self.max_px_per_cm:
            candidate = self.max_px_per_cm

        self.dynamic_px_per_cm += self.alpha * (
            candidate - self.dynamic_px_per_cm
        )
        gap_ratio = abs(
            self.dynamic_px_per_cm - self.fixed_px_per_cm
        ) / self.fixed_px_per_cm

        if gap_ratio <= self.average_gap_ratio:
            dynamic_weight = 0.50
        elif gap_ratio >= self.dynamic_only_gap_ratio:
            dynamic_weight = 1.0
        else:
            transition = (
                gap_ratio - self.average_gap_ratio
            ) / (
                self.dynamic_only_gap_ratio - self.average_gap_ratio
            )
            dynamic_weight = 0.50 + 0.50 * transition

        self.current_px_per_cm = self.fixed_px_per_cm + dynamic_weight * (
            self.dynamic_px_per_cm - self.fixed_px_per_cm
        )
        return self.current_px_per_cm
