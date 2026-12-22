import pathlib
import sys
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config import (  # noqa: E402
    WEB_STREAM_ENABLE,
    WEB_STREAM_SIGNALING_PORT,
    WEB_STREAM_WEB_PORT,
    WEB_STREAM_WIFI_AUTO_CONNECT,
    WEB_STREAM_WIFI_NETWORKS,
)


class WirelessStreamStructureTests(unittest.TestCase):
    def test_wireless_stream_auto_connects_with_primary_and_secondary_hotspots(self):
        self.assertTrue(WEB_STREAM_ENABLE)
        self.assertTrue(WEB_STREAM_WIFI_AUTO_CONNECT)
        self.assertEqual(WEB_STREAM_WIFI_NETWORKS[0][0], "")
        self.assertEqual(WEB_STREAM_WIFI_NETWORKS[1][0], "AAJD")
        self.assertEqual(WEB_STREAM_WEB_PORT, 8000)
        self.assertEqual(WEB_STREAM_SIGNALING_PORT, 8001)

    def test_browser_stream_contains_http_webrtc_and_record_download(self):
        source = (PROJECT_ROOT / "wireless_stream.py").read_text(encoding="utf-8")
        self.assertIn("webrtc.WebRTC", source)
        self.assertIn("ReusableHTTPServer", source)
        self.assertIn("/detections.json", source)
        self.assertIn("MediaRecorder", source)
        self.assertIn("downloadLink.download", source)

    def test_network_failure_is_fail_open_for_control_loop(self):
        source = (PROJECT_ROOT / "vision_runtime.py").read_text(encoding="utf-8")
        loop_index = source.index("while not app.need_exit():")
        start_index = source.index("wireless_stream.start(")
        self.assertLess(start_index, loop_index)
        self.assertIn("wireless preview disabled; vision continues", source)
        self.assertLess(source.index("serial_send_position(position_cm"), source.index("wireless_update("))


if __name__ == "__main__":
    unittest.main()
