import json
import pathlib
import sys
import unittest
from unittest import mock


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pc_wireless_receiver as receiver  # noqa: E402


class PcWirelessReceiverTests(unittest.TestCase):
    def test_page_is_always_on_receiver_with_manual_connection_fields(self):
        self.assertIn('id="ip"', receiver.PAGE)
        self.assertIn('id="ssid"', receiver.PAGE)
        self.assertIn('id="password"', receiver.PAGE)
        self.assertIn("电脑网页：在线", receiver.PAGE)
        self.assertIn("设备：未连接", receiver.PAGE)
        self.assertIn("信令：未连接", receiver.PAGE)
        self.assertIn("视频：无画面", receiver.PAGE)

    def test_page_uses_pc_proxy_for_http_and_device_for_webrtc(self):
        self.assertIn("/api/status", receiver.PAGE)
        self.assertIn("/api/stream/${action}", receiver.PAGE)
        self.assertIn("/api/wifi", receiver.PAGE)
        self.assertIn("ws://${host()}:8001", receiver.PAGE)
        self.assertIn("setInterval(poll,55)", receiver.PAGE)

    def test_password_is_not_saved_to_local_storage(self):
        self.assertNotIn("localStorage.setItem('maixcam.password'", receiver.PAGE)
        self.assertIn("password.value=''", receiver.PAGE)

    def test_invalid_device_ip_is_rejected_before_network_request(self):
        with self.assertRaises(ValueError):
            receiver._valid_ip("example.com")
        self.assertEqual(receiver._valid_ip("192.168.3.144"), "192.168.3.144")

    def test_wifi_payload_is_forwarded_only_to_selected_device(self):
        response = mock.MagicMock()
        response.read.return_value = json.dumps({"accepted": True}).encode("utf-8")
        response.__enter__.return_value = response
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            result = receiver._device_request(
                "192.168.3.144",
                "/wifi/configure",
                "POST",
                {"ssid": "test", "password": "secret"},
            )
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://192.168.3.144:8000/wifi/configure")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(result, {"accepted": True})


    def test_overlay_keeps_only_fps_and_bottom_position_ruler(self):
        page = receiver.PAGE
        self.assertIn("rulerX(Number(d.position_cm))", page)
        self.assertIn("[0,'0cm','#ffdc00']", page)
        self.assertIn("'FPS '+Number(d.fps||0).toFixed(1)", page)
        self.assertNotIn("d.ball_center", page)
        self.assertNotIn("d.velocity_cm_s", page)
        self.assertNotIn("d.acceleration_cm_s2", page)
        self.assertNotIn("D --  V --  A --", page)

if __name__ == "__main__":
    unittest.main()
