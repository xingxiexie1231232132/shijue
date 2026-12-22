import pathlib
import sys
import tempfile
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config import DEVICE_CLASS, YOLO11_MODEL_PATH  # noqa: E402
from model_loader import (  # noqa: E402
    mud_payload_names,
    resolve_yolo11_model,
)


def make_maixcam2_model(root, model_type="yolo11", mud_type="axmodel", missing=""):
    directory = pathlib.Path(root) / "models" / "maixcam2"
    directory.mkdir(parents=True, exist_ok=True)
    mud = directory / "steel_ball.mud"
    npu = directory / "steel_ball_npu.axmodel"
    vnpu = directory / "steel_ball_vnpu.axmodel"
    mud.write_text(
        "[basic]\n"
        "type = {}\n"
        "model_npu = {}\n"
        "model_vnpu = {}\n\n"
        "[extra]\n"
        "model_type = {}\n".format(
            mud_type,
            npu.name,
            vnpu.name,
            model_type,
        ),
        encoding="utf-8",
    )
    if missing != "npu":
        npu.write_bytes(b"npu model")
    if missing != "vnpu":
        vnpu.write_bytes(b"vnpu model")
    return mud


class ModelLoaderTests(unittest.TestCase):
    def test_formal_configuration_is_fixed_to_maixcam2(self):
        self.assertEqual(DEVICE_CLASS, "maixcam2")
        self.assertEqual(YOLO11_MODEL_PATH, "models/maixcam2/steel_ball.mud")

    def test_explicit_maixcam2_model_is_resolved(self):
        with tempfile.TemporaryDirectory() as directory:
            expected = make_maixcam2_model(directory)
            actual = resolve_yolo11_model(
                "models/maixcam2/steel_ball.mud",
                app_dir=directory,
            )
            self.assertEqual(pathlib.Path(actual), expected)
            self.assertEqual(
                mud_payload_names(actual),
                ("steel_ball_npu.axmodel", "steel_ball_vnpu.axmodel"),
            )

    def test_missing_payload_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mud = make_maixcam2_model(directory, missing="vnpu")
            with self.assertRaises(FileNotFoundError):
                resolve_yolo11_model(str(mud), app_dir=directory)

    def test_yolo26_mud_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mud = make_maixcam2_model(directory, model_type="yolo26")
            with self.assertRaises(RuntimeError):
                resolve_yolo11_model(str(mud), app_dir=directory)

    def test_cvimodel_mud_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mud = make_maixcam2_model(directory, mud_type="cvimodel")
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
