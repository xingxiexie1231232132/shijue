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

    def test_low_latency_runtime_profile(self):
        from config import (
            DISPLAY_FPS_LIMIT, DRAW_DIAGNOSTICS, DUAL_BUFFER_ENABLE,
            WIRELESS_START_AFTER_FIRST_FRAME,
        )
        self.assertFalse(DUAL_BUFFER_ENABLE)
        self.assertGreaterEqual(DISPLAY_FPS_LIMIT, 30)
        self.assertFalse(DRAW_DIAGNOSTICS)
        self.assertTrue(WIRELESS_START_AFTER_FIRST_FRAME)

    def test_center_roi_keeps_full_frame_calibration_coordinates(self):
        from config import (
            CAMERA_FRAME_HEIGHT,
            CAMERA_FRAME_WIDTH,
            CENTER_ROI_INFERENCE,
            CENTER_ROI_SOURCE_HEIGHT,
        )
        self.assertEqual((CAMERA_FRAME_WIDTH, CAMERA_FRAME_HEIGHT), (320, 256))
        self.assertTrue(CENTER_ROI_INFERENCE)
        self.assertEqual(CENTER_ROI_SOURCE_HEIGHT, 86)
        source = (PROJECT_ROOT / "vision_runtime.py").read_text(encoding="utf-8")
        self.assertIn("inference_img = img.crop(", source)
        self.assertIn("inference_img = inference_img.resize(model_width, model_height)", source)
        self.assertIn("detector_detect(\n                inference_img,", source)
        self.assertIn("measured_y = measured_y / roi_scale_y + roi_y", source)
        self.assertIn("ball_radius_px = 0.5 * diameter_px", source)
        self.assertIn("WirelessVideo(\n            width,\n            height,", source)

    def test_formal_model_path_is_explicit_maixcam_pro(self):
        self.assertEqual(DEVICE_CLASS, "maixcam-pro")
        self.assertEqual(YOLO11_MODEL_PATH, "models/steel_ball.mud")
        self.assertTrue((PROJECT_ROOT / YOLO11_MODEL_PATH).is_file())


    def test_local_display_is_reserved_before_yolo_model_load(self):
        source = (PROJECT_ROOT / "vision_runtime.py").read_text(
            encoding="utf-8"
        )
        display_index = source.index("disp = display.Display()")
        model_index = source.index("detector = nn.YOLO11(")
        self.assertLess(display_index, model_index)
        self.assertIn(
            "display_show = disp.show if disp is not None else None",
            source,
        )

if __name__ == "__main__":
    unittest.main()
