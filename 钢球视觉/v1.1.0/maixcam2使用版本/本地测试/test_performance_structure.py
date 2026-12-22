import pathlib
import sys
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ball_position import AxisTransform  # noqa: E402
from config import DEVICE_CLASS, YOLO11_MODEL_PATH  # noqa: E402


class PerformanceArchitectureTests(unittest.TestCase):
    def test_axis_transform_reuses_precomputed_geometry(self):
        transform = AxisTransform(
            (5.0, 80.0),
            (475.0, 80.0),
            -12.5,
            12.5,
        )
        position, ratio, distance, projected_x, projected_y = (
            transform.measure(240.0, 82.0)
        )
        self.assertAlmostEqual(position, 0.0)
        self.assertAlmostEqual(ratio, 0.5)
        self.assertAlmostEqual(distance, 2.0)
        self.assertAlmostEqual(projected_x, 240.0)
        self.assertAlmostEqual(projected_y, 80.0)
        self.assertAlmostEqual(transform.velocity_cm_s(47.0, 0.0), 2.5)

    def test_static_components_are_created_before_frame_loop(self):
        source = (PROJECT_ROOT / "vision_runtime.py").read_text(
            encoding="utf-8"
        )
        loop_index = source.index("while not app.need_exit():")
        for token in (
            "load_calibration()",
            "AxisTransform(",
            "BallSelector(",
            "VisionRenderer(",
            "PerformanceStats(",
        ):
            self.assertLess(source.index(token), loop_index, token)

    def test_render_and_display_are_rate_gated(self):
        source = (PROJECT_ROOT / "vision_runtime.py").read_text(
            encoding="utf-8"
        )
        gate_index = source.index("if should_display:")
        self.assertGreater(source.index("render_frame(", gate_index), gate_index)
        self.assertGreater(source.index("display_show(img)", gate_index), gate_index)
        self.assertIn("DISPLAY_FPS_LIMIT", source)

    def test_formal_model_path_is_explicit_maixcam2(self):
        self.assertEqual(DEVICE_CLASS, "maixcam2")
        self.assertEqual(YOLO11_MODEL_PATH, "models/maixcam2/steel_ball.mud")
        self.assertTrue((PROJECT_ROOT / YOLO11_MODEL_PATH).is_file())


if __name__ == "__main__":
    unittest.main()
