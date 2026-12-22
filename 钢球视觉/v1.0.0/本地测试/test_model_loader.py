import pathlib
import sys
import tempfile
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config import DEVICE_CLASS, YOLO11_MODEL_PATH  # noqa: E402
from model_loader import mud_payload_name, resolve_yolo11_model  # noqa: E402


def make_maixcam_pro_model(root, model_type="yolo11", mud_type="cvimodel", missing=False):
    directory = pathlib.Path(root) / "models"
    directory.mkdir(parents=True, exist_ok=True)
    mud = directory / "steel_ball.mud"
    payload = directory / "steel_ball.cvimodel"
    mud.write_text(
        "[basic]\n"
        "type = {}\n"
        "model = {}\n\n"
        "[extra]\n"
        "model_type = {}\n".format(mud_type, payload.name, model_type),
        encoding="utf-8",
    )
    if not missing:
        payload.write_bytes(b"cvi model")
    return mud


class ModelLoaderTests(unittest.TestCase):
    def test_formal_configuration_is_fixed_to_maixcam_pro(self):
        self.assertEqual(DEVICE_CLASS, "maixcam-pro")
        self.assertEqual(YOLO11_MODEL_PATH, "models/steel_ball.mud")

    def test_explicit_maixcam_pro_model_is_resolved(self):
        with tempfile.TemporaryDirectory() as directory:
            expected = make_maixcam_pro_model(directory)
            actual = resolve_yolo11_model(
                "models/steel_ball.mud",
                app_dir=directory,
            )
            self.assertEqual(pathlib.Path(actual), expected)
            self.assertEqual(mud_payload_name(actual), "steel_ball.cvimodel")

    def test_missing_payload_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mud = make_maixcam_pro_model(directory, missing=True)
            with self.assertRaises(FileNotFoundError):
                resolve_yolo11_model(str(mud), app_dir=directory)

    def test_yolo26_mud_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mud = make_maixcam_pro_model(directory, model_type="yolo26")
            with self.assertRaises(RuntimeError):
                resolve_yolo11_model(str(mud), app_dir=directory)

    def test_axmodel_mud_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mud = make_maixcam_pro_model(directory, mud_type="axmodel")
            with self.assertRaises(RuntimeError):
                resolve_yolo11_model(str(mud), app_dir=directory)

    def test_empty_configured_path_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_yolo11_model("")

    def test_runtime_contains_no_device_detection(self):
        loader = (PROJECT_ROOT / "model_loader.py").read_text(encoding="utf-8")
        application = (PROJECT_ROOT / "application.py").read_text(encoding="utf-8")
        for token in (
            "detect_device_class",
            "resolve_yolo11_for_device",
            "platform.machine",
            "/proc/device-tree",
        ):
            self.assertNotIn(token, loader)
            self.assertNotIn(token, application)


if __name__ == "__main__":
    unittest.main()
