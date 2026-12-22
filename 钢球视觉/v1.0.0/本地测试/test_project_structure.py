import ast
import pathlib
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


class EntryStructureTests(unittest.TestCase):
    def test_main_is_only_a_thin_launcher(self):
        source = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        self.assertLessEqual(len(source.splitlines()), 12)
        self.assertIn("from application import run_application", source)
        self.assertIn("def main():", source)
        self.assertIn("main()", source)
        for forbidden in ("YOLO11", "camera.Camera", "detect(", "draw_", "calibration"):
            self.assertNotIn(forbidden, source)
        self.assertIsNotNone(tree)

    def test_formal_runtime_reads_persistent_calibration(self):
        source = (PROJECT_ROOT / "vision_runtime.py").read_text(encoding="utf-8")
        self.assertIn("load_calibration()", source)
        self.assertNotIn("import calibration", source)
        self.assertNotIn("from calibration import", source)

    def test_calibrator_and_data_are_separate(self):
        calibrator = (PROJECT_ROOT / "calibration.py").read_text(encoding="utf-8")
        store = (PROJECT_ROOT / "calibration_store.py").read_text(encoding="utf-8")
        self.assertIn("def find_pipe_by_horizontal_edges", calibrator)
        self.assertIn("def run_pipe_alignment", calibrator)
        self.assertIn("cv2.Sobel", calibrator)
        self.assertIn("cv2.MORPH_CLOSE", calibrator)
        self.assertIn("LOCK_CONFIRM_FRAMES = 12", calibrator)
        self.assertIn("def save_detected_alignment", calibrator)
        self.assertIn("Calibration saved:", calibrator)
        self.assertNotIn("from calibration_store", calibrator)
        self.assertNotIn("from renderer", calibrator)
        self.assertIn('DEVICE_CALIBRATION_PATH = "/root/calibration_data.json"', store)
        self.assertNotIn("import calibration", store)
        self.assertTrue((PROJECT_ROOT / "calibration_data.json").is_file())
    def test_removed_legacy_entries_are_absent(self):
        for relative in (
            "app.yaml",
            "vision_detector.py",
            "ball_tracker.py",
            "height_calibration.py",
            "2.0",
            "maixcam钢球识别固定参考",
            "tests",
        ):
            self.assertFalse((PROJECT_ROOT / relative).exists(), relative)


if __name__ == "__main__":
    unittest.main()
