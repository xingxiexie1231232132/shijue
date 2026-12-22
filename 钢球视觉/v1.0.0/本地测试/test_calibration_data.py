import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from calibration_store import (  # noqa: E402
    DEVICE_CALIBRATION_PATH,
    DEFAULT_CALIBRATION,
    axis_for_frame,
    calibration_data_path,
    load_calibration,
    save_calibration,
)


class CalibrationDataTests(unittest.TestCase):
    def test_default_path_prefers_device_record_then_local_fallback(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with mock.patch("calibration_store.os.path.isfile", return_value=True):
                self.assertEqual(calibration_data_path(), DEVICE_CALIBRATION_PATH)
            with mock.patch("calibration_store.os.path.isfile", return_value=False):
                self.assertEqual(
                    pathlib.Path(calibration_data_path()),
                    PROJECT_ROOT / "calibration_data.json",
                )

    def test_environment_can_override_calibration_path(self):
        override = str(PROJECT_ROOT / "custom-calibration.json")
        with mock.patch.dict(
            "os.environ", {"MAIXPY_CALIBRATION_PATH": override}, clear=True
        ):
            self.assertEqual(calibration_data_path(), override)
    def test_shipped_record_has_expected_fixed_reference(self):
        data = load_calibration(str(PROJECT_ROOT / "calibration_data.json"))
        self.assertEqual(data["reference_width"], 320)
        self.assertEqual(data["reference_height"], 256)
        self.assertEqual(data["axis_start"], [0.0, 128.0])
        self.assertEqual(data["axis_end"], [319.0, 128.0])
        self.assertEqual(data["axis_start_cm"], -12.5)
        self.assertEqual(data["axis_end_cm"], 12.5)
        self.assertEqual(data["ball_diameter_cm"], 1.0)
        self.assertAlmostEqual(data["reference_pixels_per_cm"], 12.76)
        self.assertEqual(data["camera_height_cm"], 17.6)

    def test_saved_record_is_read_by_the_shared_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "calibration_data.json"
            record = dict(DEFAULT_CALIBRATION)
            record["axis_start"] = [10.0, 70.0]
            record["axis_end"] = [300.0, 90.0]
            save_calibration(record, str(path))
            loaded = load_calibration(str(path))
            self.assertEqual(loaded["axis_start"], [10.0, 70.0])
            self.assertEqual(loaded["axis_end"], [300.0, 90.0])

    def test_record_survives_deleting_the_executable_calibrator(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = pathlib.Path(directory)
            data_path = directory / "calibration_data.json"
            executable = directory / "calibration.py"
            executable.write_text("# disposable calibrator\n", encoding="utf-8")
            record = dict(DEFAULT_CALIBRATION)
            record["camera_height_cm"] = 18.2
            save_calibration(record, str(data_path))
            executable.unlink()
            self.assertFalse(executable.exists())
            self.assertEqual(load_calibration(str(data_path))["camera_height_cm"], 18.2)

    def test_axis_scales_with_model_frame(self):
        data = load_calibration(str(PROJECT_ROOT / "calibration_data.json"))
        start, end = axis_for_frame(data, 320, 256)
        self.assertEqual(start, (0, 128))
        self.assertEqual(end, (319, 128))

    def test_corrupt_record_is_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "calibration_data.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                load_calibration(str(path))


if __name__ == "__main__":
    unittest.main()
