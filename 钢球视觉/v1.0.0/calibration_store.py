"""Persistent fixed-axis calibration shared by every runtime module.

The executable calibrator is deliberately not imported here. Removing
``calibration.py`` therefore never removes or invalidates recorded data.
"""

import json
import os


CALIBRATION_FILE_NAME = "calibration_data.json"
DEVICE_CALIBRATION_PATH = "/root/calibration_data.json"

DEFAULT_CALIBRATION = {
    "schema_version": 2,
    "reference_width": 320,
    "reference_height": 256,
    "axis_start": [0.0, 128.0],
    "axis_end": [319.0, 128.0],
    "axis_start_cm": -12.5,
    "axis_end_cm": 12.5,
    "ruler_min_cm": -5.0,
    "ruler_max_cm": 5.0,
    "camera_height_cm": 17.6,
    "pipe_bounds": [0.0, 106.0, 319.0, 150.0],
    "pipe_inner_rgb_low": [35, 45, 25],
    "pipe_inner_rgb_high": [185, 205, 175],
    "pipe_outer_rgb_low": [125, 125, 125],
    "pipe_outer_rgb_high": [255, 255, 255],
    "ball_diameter_cm": 1.0,
    "reference_pixels_per_cm": 12.76,
    "full_width_pipe_calibrated": True,
}

def calibration_data_path():
    """Choose an override, the device record, or the shipped local record."""
    override = os.environ.get("MAIXPY_CALIBRATION_PATH")
    if override:
        return override

    if os.path.isfile(DEVICE_CALIBRATION_PATH):
        return DEVICE_CALIBRATION_PATH

    return os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        CALIBRATION_FILE_NAME,
    )


def _default_copy():
    data = dict(DEFAULT_CALIBRATION)
    data["axis_start"] = list(DEFAULT_CALIBRATION["axis_start"])
    data["axis_end"] = list(DEFAULT_CALIBRATION["axis_end"])
    return data


def normalize_calibration(data):
    """Merge defaults, normalize types, and validate calibration values."""
    merged = _default_copy()
    if data:
        merged.update(data)

    merged["schema_version"] = int(merged["schema_version"])
    merged["reference_width"] = int(merged["reference_width"])
    merged["reference_height"] = int(merged["reference_height"])
    merged["axis_start"] = [float(value) for value in merged["axis_start"]]
    merged["axis_end"] = [float(value) for value in merged["axis_end"]]
    for key in (
        "axis_start_cm",
        "axis_end_cm",
        "ruler_min_cm",
        "ruler_max_cm",
        "camera_height_cm",
        "ball_diameter_cm",
        "reference_pixels_per_cm",
    ):
        merged[key] = float(merged[key])

    validate_calibration_data(merged)
    return merged


def validate_calibration_data(data):
    """Reject data that cannot define a physical fixed-axis reference."""
    width = int(data["reference_width"])
    height = int(data["reference_height"])
    if width <= 1 or height <= 1:
        raise ValueError("reference image dimensions must be greater than one")

    for name in ("axis_start", "axis_end"):
        point = data[name]
        if len(point) != 2:
            raise ValueError("{} must contain x and y".format(name))
        if not (0.0 <= point[0] < width and 0.0 <= point[1] < height):
            raise ValueError("{} is outside the reference image".format(name))

    if data["axis_start"] == data["axis_end"]:
        raise ValueError("calibration axis endpoints must differ")
    if data["axis_start_cm"] == data["axis_end_cm"]:
        raise ValueError("physical calibration positions must differ")
    if data["ruler_min_cm"] >= data["ruler_max_cm"]:
        raise ValueError("ruler_min_cm must be less than ruler_max_cm")
    if data["camera_height_cm"] <= 0.0:
        raise ValueError("camera_height_cm must be positive")
    if data["ball_diameter_cm"] <= 0.0:
        raise ValueError("ball_diameter_cm must be positive")
    if data["reference_pixels_per_cm"] <= 0.0:
        raise ValueError("reference_pixels_per_cm must be positive")

    bounds = data.get("pipe_bounds")
    if bounds is None or len(bounds) != 4:
        raise ValueError("pipe_bounds must contain left, top, right, bottom")
    left, top, right, bottom = [float(value) for value in bounds]
    if not (0.0 <= left < right < width and 0.0 <= top < bottom < height):
        raise ValueError("pipe_bounds is outside the reference image")

    for prefix in ("pipe_inner_rgb", "pipe_outer_rgb"):
        low = data[prefix + "_low"]
        high = data[prefix + "_high"]
        if len(low) != 3 or len(high) != 3:
            raise ValueError(prefix + " range must contain RGB channels")
        for low_value, high_value in zip(low, high):
            if not (0 <= int(low_value) <= int(high_value) <= 255):
                raise ValueError(prefix + " range is invalid")


def load_calibration(path=None):
    """Load recorded data, falling back to the shipped fixed reference."""
    path = path or calibration_data_path()
    if not os.path.isfile(path):
        return normalize_calibration(DEFAULT_CALIBRATION)
    with open(path, "r", encoding="utf-8") as stream:
        recorded = json.load(stream)
    required_schema = int(DEFAULT_CALIBRATION["schema_version"])
    recorded_schema = int(recorded.get("schema_version", 0))
    if recorded_schema < required_schema:
        print(
            "Calibration schema {} is outdated; using schema {} defaults".format(
                recorded_schema,
                required_schema,
            )
        )
        return normalize_calibration(DEFAULT_CALIBRATION)
    return normalize_calibration(recorded)

def save_calibration(data, path=None):
    """Atomically persist normalized calibration and return what was saved."""
    path = path or calibration_data_path()
    normalized = normalize_calibration(data)
    directory = os.path.dirname(os.path.abspath(path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)

    temporary_path = path + ".tmp"
    try:
        with open(temporary_path, "w", encoding="utf-8") as stream:
            json.dump(normalized, stream, indent=2, sort_keys=True)
            stream.write("\n")
        replace = getattr(os, "replace", None)
        if replace is not None:
            replace(temporary_path, path)
        else:
            if os.path.exists(path):
                os.remove(path)
            os.rename(temporary_path, path)
    except Exception:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)
        raise
    return normalized


def axis_for_frame(calibration, width, height):
    """Scale recorded reference-axis points to a runtime frame size."""
    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise ValueError("frame dimensions must be positive")
    reference_width = int(calibration["reference_width"])
    reference_height = int(calibration["reference_height"])
    sx = (width - 1) / float(reference_width - 1)
    sy = (height - 1) / float(reference_height - 1)

    def scaled(point):
        return (
            int(round(point[0] * sx)),
            int(round(point[1] * sy)),
        )

    return scaled(calibration["axis_start"]), scaled(calibration["axis_end"])
