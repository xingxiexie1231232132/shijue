import pathlib
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


class ReferenceCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (PROJECT_ROOT / "calibration.py").read_text(encoding="utf-8")

    def test_uses_reference_resolution_and_edge_pipeline(self):
        self.assertIn("CAM_W = 320", self.source)
        self.assertIn("CAM_H = 256", self.source)
        self.assertIn("cv2.COLOR_RGB2GRAY", self.source)
        self.assertIn("cv2.Sobel", self.source)
        self.assertIn("cv2.MORPH_CLOSE", self.source)
        self.assertIn("cv2.MORPH_OPEN", self.source)

    def test_requires_stable_center_and_side_alignment(self):
        self.assertIn("CENTER_TOL_X = 4", self.source)
        self.assertIn("CENTER_TOL_Y = 5", self.source)
        self.assertIn("SIDE_TOL_PX = 5", self.source)
        self.assertIn("LOCK_CONFIRM_FRAMES = 12", self.source)
        self.assertIn("aligned_now = (", self.source)
        self.assertIn("center_ok and", self.source)
        self.assertIn("sides_ok", self.source)

    def test_standalone_entry_is_present(self):
        self.assertIn("def run_pipe_alignment", self.source)
        self.assertIn("if __name__ == '__main__':", self.source)
        self.assertIn("run_pipe_alignment()", self.source)
    def test_locked_alignment_is_persisted_for_the_formal_runtime(self):
        self.assertIn("def save_detected_alignment", self.source)
        self.assertIn('DEVICE_CALIBRATION_PATH = "/root/calibration_data.json"', self.source)
        self.assertIn("Calibration saved:", self.source)
        self.assertIn('"axis_start_cm": -12.5', self.source)
        self.assertIn('"axis_end_cm": 12.5', self.source)
        self.assertIn('"ball_diameter_cm": 1.0', self.source)


if __name__ == "__main__":
    unittest.main()
