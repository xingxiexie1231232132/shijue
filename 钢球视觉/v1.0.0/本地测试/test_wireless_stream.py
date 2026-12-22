import pathlib
import sys
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config import (  # noqa: E402
    LOCAL_DISPLAY_ENABLE,
    SIGNALING_PORT,
    WEB_PORT,
    WIFI_PASSWORD,
    WIFI_SSID,
    WIRELESS_STREAM_ENABLE,
    WIRELESS_STREAM_AUTO_START,
)
from wireless_stream import WEB_PAGE, WirelessVideo  # noqa: E402


class WirelessStreamTests(unittest.TestCase):
    def test_wireless_control_is_enabled_but_stream_waits_for_manual_start(self):
        self.assertTrue(WIRELESS_STREAM_ENABLE)
        self.assertFalse(WIRELESS_STREAM_AUTO_START)
        self.assertTrue(LOCAL_DISPLAY_ENABLE)
        self.assertEqual(WIFI_SSID, "")
        self.assertEqual(WIFI_PASSWORD, "")
        self.assertEqual(WEB_PORT, 8000)
        self.assertEqual(SIGNALING_PORT, 8001)

    def test_stream_keeps_rgb_yolo_and_dedicated_yuv_webrtc(self):
        source = (PROJECT_ROOT / "wireless_stream.py").read_text(encoding="utf-8")
        runtime = (PROJECT_ROOT / "vision_runtime.py").read_text(encoding="utf-8")
        self.assertIn("getattr(self.main_camera, \"add_channel\", None)", source)
        self.assertIn("image.Format.FMT_YVU420SP", source)
        self.assertIn("image.Format.FMT_RGB888", runtime)
        self.assertNotIn("img.to_format(", runtime)
        self.assertIn("WirelessVideo(", runtime)
        self.assertIn("streamer.start(cam)", runtime)
        self.assertLess(runtime.index("streamer.start(cam)"), runtime.index("while not app.need_exit():"))
        self.assertIn("streamer.service(close_local_display, resume_local_display)", runtime)
        self.assertIn("self.stream_camera.close()", source)
        self.assertIn("self.stream_camera_owned", source)
        self.assertNotIn("from maix import camera, err, image, webrtc", source)
        self.assertIn("setInterval(pollState,55)", WEB_PAGE)
        self.assertIn("target=self._startup_wireless", source)
        self.assertIn("wireless startup scheduled; vision starts immediately", source)
        self.assertIn("self.request_stream(WIRELESS_STREAM_AUTO_START)", source)

    def test_stream_defaults_to_normal_mode(self):
        stream = WirelessVideo(
            320, 256, (0, 128), (319, 128), -12.5, 12.5,
            (0, 106, 319, 150), -5, 5, 12.76,
        )
        self.assertFalse(stream.requested_streaming)
        self.assertFalse(stream.state["stream_requested"])
        self.assertFalse(stream.state["stream_active"])
        self.assertEqual(stream.state["runtime_mode"], "normal")

    def test_failed_stream_start_returns_to_normal_mode(self):
        stream = WirelessVideo(
            320, 256, (0, 128), (319, 128), -12.5, 12.5,
            (0, 106, 319, 150), -5, 5, 12.76,
        )
        stream.active = True
        events = []
        stream._start_stream = lambda: False
        stream.request_stream(True)
        stream.service(
            lambda: events.append("display_off"),
            lambda: events.append("display_on"),
        )
        self.assertEqual(events, ["display_off", "display_on"])
        self.assertFalse(stream.requested_streaming)
        self.assertFalse(stream.state["stream_requested"])

    def test_browser_draws_fps_and_bottom_ruler_without_ball_reticle(self):
        self.assertIn("canvas.width / data.frame_width", WEB_PAGE)
        self.assertIn("mapPoint(data.axis_start, data)", WEB_PAGE)
        self.assertIn("data.scale_px_per_cm", WEB_PAGE)
        self.assertIn("rulerX(Number(data.position_cm))", WEB_PAGE)
        self.assertIn("[0,'0cm','#ffdc00']", WEB_PAGE)
        self.assertIn("'FPS '+Number(data.fps||0).toFixed(1)", WEB_PAGE)
        self.assertIn("stun:stun.l.google.com:19302", WEB_PAGE)
        self.assertNotIn("mapPoint(data.ball_center, data)", WEB_PAGE)
        self.assertNotIn("data.velocity_cm_s", WEB_PAGE)
        self.assertNotIn("data.acceleration_cm_s2", WEB_PAGE)
        self.assertNotIn("data.score", WEB_PAGE)
        self.assertNotIn("D --  V --  A --", WEB_PAGE)
    def test_recording_captures_complete_composited_canvas(self):
        self.assertIn("canvas.captureStream(20)", WEB_PAGE)
        self.assertIn("context.drawImage(video", WEB_PAGE)
        self.assertIn("drawOverlay(latest)", WEB_PAGE)

    def test_state_keeps_one_coordinate_system(self):
        stream = WirelessVideo(
            320,
            256,
            (0, 128),
            (319, 128),
            -12.5,
            12.5,
            (0, 106, 319, 150),
            -5,
            5,
            12.76,
        )
        stream.active = True
        stream.publish(30, 8, (80, 130), 6, -6.25, 1.2, 3.4, 0.9, 12.8)
        self.assertEqual(stream.state["frame_width"], 320)
        self.assertEqual(stream.state["frame_height"], 256)
        self.assertEqual(stream.state["axis_start"], [0, 128])
        self.assertEqual(stream.state["axis_end"], [319, 128])
        self.assertEqual(stream.state["ball_center"], [80.0, 130.0])
        self.assertEqual(stream.state["position_cm"], -6.25)
        self.assertEqual(stream.state["scale_px_per_cm"], 12.8)


if __name__ == "__main__":
    unittest.main()

