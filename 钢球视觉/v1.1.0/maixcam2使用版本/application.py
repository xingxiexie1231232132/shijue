"""固定 MaixCAM2 模型后启动统一视觉循环。"""

from config import DEVICE_CLASS, YOLO11_MODEL_PATH
from model_loader import resolve_yolo11_model


def run_application():
    """加载明确指定的 MaixCAM2 YOLO11 模型并启动视觉逻辑。"""
    model_path = resolve_yolo11_model(YOLO11_MODEL_PATH)
    print("runtime device: {}".format(DEVICE_CLASS))

    from vision_runtime import run_vision

    run_vision(model_path, device_class=DEVICE_CLASS)
