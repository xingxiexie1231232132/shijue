"""Start the formal MaixCAM Pro YOLO11 vision runtime."""

from config import DEVICE_CLASS, YOLO11_MODEL_PATH
from model_loader import resolve_yolo11_model


def run_application():
    """Validate the configured Pro model, then start the vision loop."""
    model_path = resolve_yolo11_model(YOLO11_MODEL_PATH)
    print("runtime device: {}".format(DEVICE_CLASS))

    from vision_runtime import run_vision

    run_vision(model_path, device_class=DEVICE_CLASS)
