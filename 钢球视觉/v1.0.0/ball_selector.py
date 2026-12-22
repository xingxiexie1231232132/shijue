"""Low-overhead YOLO ball candidate selection and geometry measurement."""


MIN_VALID_DIAMETER_PX = 1.0


def ball_geometry(obj):
    """Return centroid, reticle radius and horizontal scale diameter.

    The physical scale runs along the horizontal pipe axis. Using box width
    keeps the 1 cm ball scale independent of vertical ROI resize and box-height
    fluctuation.
    """
    x = float(obj.x)
    y = float(obj.y)
    w = float(obj.w)
    h = float(obj.h)
    if w <= 0.0 or h <= 0.0:
        return None
    diameter_px = w
    if diameter_px < MIN_VALID_DIAMETER_PX:
        return None
    radius_px = 0.25 * (w + h)
    return x + 0.5 * w, y + 0.5 * h, radius_px, diameter_px


class BallSelector:
    """Select one ball and boost candidates near the latest valid detection."""

    __slots__ = (
        "target_class_id",
        "hotspot_boost",
        "hotspot_min_radius_px",
        "hotspot_radius_scale",
        "hotspot_growth_px",
        "hotspot_hold_frames",
        "last_x",
        "last_y",
        "last_diameter",
        "velocity_x",
        "velocity_y",
        "missing_frames",
    )

    def __init__(
        self,
        target_class_id=0,
        hotspot_boost=0.30,
        hotspot_min_radius_px=24.0,
        hotspot_radius_scale=3.5,
        hotspot_growth_px=2.0,
        hotspot_hold_frames=12,
    ):
        self.target_class_id = (
            None if target_class_id is None else int(target_class_id)
        )
        self.hotspot_boost = max(0.0, float(hotspot_boost))
        self.hotspot_min_radius_px = max(1.0, float(hotspot_min_radius_px))
        self.hotspot_radius_scale = max(1.0, float(hotspot_radius_scale))
        self.hotspot_growth_px = max(0.0, float(hotspot_growth_px))
        self.hotspot_hold_frames = max(0, int(hotspot_hold_frames))
        self.reset()

    def reset(self):
        self.last_x = None
        self.last_y = None
        self.last_diameter = 0.0
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        self.missing_frames = 0

    def _missing(self):
        if self.last_x is None:
            return
        self.missing_frames += 1
        if self.missing_frames > self.hotspot_hold_frames:
            self.reset()

    @staticmethod
    def _geometry(obj):
        try:
            return ball_geometry(obj)
        except (AttributeError, TypeError, ValueError):
            return None

    def _hotspot_value(self, geometry):
        if geometry is None or self.last_x is None or self.hotspot_boost <= 0.0:
            return 0.0

        x, y, _radius, diameter = geometry
        radius = max(
            self.hotspot_min_radius_px,
            self.hotspot_radius_scale * max(self.last_diameter, diameter),
        ) + self.hotspot_growth_px * self.missing_frames
        radius_squared = radius * radius

        # Keep the last-observation hotspot for direction reversals and also
        # score a capped predicted hotspot for continuous fast movement.
        dx_last = x - self.last_x
        dy_last = y - self.last_y
        distance_squared = dx_last * dx_last + dy_last * dy_last

        prediction_steps = min(3, self.missing_frames + 1)
        shift_x = self.velocity_x * prediction_steps
        shift_y = self.velocity_y * prediction_steps
        shift_squared = shift_x * shift_x + shift_y * shift_y
        max_shift = radius * 0.75
        if shift_squared > max_shift * max_shift and shift_squared > 0.0:
            scale = max_shift / (shift_squared ** 0.5)
            shift_x *= scale
            shift_y *= scale
        dx_predicted = x - (self.last_x + shift_x)
        dy_predicted = y - (self.last_y + shift_y)
        predicted_squared = dx_predicted * dx_predicted + dy_predicted * dy_predicted
        if predicted_squared < distance_squared:
            distance_squared = predicted_squared
        if distance_squared >= radius_squared:
            return 0.0

        closeness = 1.0 - distance_squared / radius_squared
        return self.hotspot_boost * (0.40 + 0.60 * closeness)

    def _accept(self, geometry):
        if geometry is None:
            return
        x, y, _radius, diameter = geometry
        if self.last_x is None:
            self.velocity_x = 0.0
            self.velocity_y = 0.0
        else:
            measured_vx = x - self.last_x
            measured_vy = y - self.last_y
            self.velocity_x = 0.45 * self.velocity_x + 0.55 * measured_vx
            self.velocity_y = 0.45 * self.velocity_y + 0.55 * measured_vy
        self.last_x = x
        self.last_y = y
        self.last_diameter = diameter
        self.missing_frames = 0

    def select(self, objects):
        if not objects:
            self._missing()
            return None

        best = None
        best_geometry = None
        best_value = float("-inf")
        target_class_id = self.target_class_id

        for obj in objects:
            if target_class_id is not None and obj.class_id != target_class_id:
                continue
            geometry = self._geometry(obj)
            value = float(obj.score) + self._hotspot_value(geometry)
            if best is None or value > best_value:
                best = obj
                best_geometry = geometry
                best_value = value

        if best is None:
            self._missing()
            return None
        self._accept(best_geometry)
        return best


def select_ball(objects, target_class_id=0):
    """Compatibility helper for stateless callers and local tests."""
    return BallSelector(target_class_id).select(objects)

