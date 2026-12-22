"""固定 MaixCAM2 的 YOLO11 MUD 与 AXModel 完整性校验。"""

import os


EXPECTED_MUD_TYPE = "axmodel"
EXPECTED_MODEL_TYPE = "yolo11"
EXPECTED_PAYLOAD_SUFFIX = ".axmodel"


def _mud_value(path, wanted_key):
    try:
        with open(path, "r", encoding="utf-8") as stream:
            for raw_line in stream:
                key, separator, value = raw_line.partition("=")
                if separator and key.strip().lower() == wanted_key.lower():
                    return value.strip().strip("\"'")
    except (OSError, UnicodeError):
        return ""
    return ""


def mud_payload_names(mud_path):
    """返回 MaixCAM2 的 NPU/VNPU 两份 AXModel 文件名。"""
    return (
        _mud_value(mud_path, "model_npu"),
        _mud_value(mud_path, "model_vnpu"),
    )


def validate_mud_dependency(mud_path):
    """拒绝非 YOLO11、非 AXModel 或载荷不完整的 MUD。"""
    if _mud_value(mud_path, "type").lower() != EXPECTED_MUD_TYPE:
        raise RuntimeError(
            "MaixCAM2 MUD must use type={}: {}".format(
                EXPECTED_MUD_TYPE,
                mud_path,
            )
        )
    if _mud_value(mud_path, "model_type").lower() != EXPECTED_MODEL_TYPE:
        raise RuntimeError(
            "configured MUD is not model_type={}: {}".format(
                EXPECTED_MODEL_TYPE,
                mud_path,
            )
        )

    model_files = mud_payload_names(mud_path)
    if not all(model_files):
        raise RuntimeError(
            "MaixCAM2 MUD requires both model_npu and model_vnpu: {}".format(
                mud_path
            )
        )

    dependencies = []
    for model_file in model_files:
        if os.path.splitext(model_file)[1].lower() != EXPECTED_PAYLOAD_SUFFIX:
            raise RuntimeError(
                "MaixCAM2 requires {} payload, got {}".format(
                    EXPECTED_PAYLOAD_SUFFIX,
                    model_file,
                )
            )
        dependency = os.path.join(os.path.dirname(mud_path), model_file)
        if not os.path.isfile(dependency):
            raise FileNotFoundError(
                "MaixCAM2 model file referenced by MUD is missing: {}".format(
                    dependency
                )
            )
        if os.path.getsize(dependency) <= 0:
            raise RuntimeError(
                "MaixCAM2 model payload is unexpectedly small: {}".format(
                    dependency
                )
            )
        dependencies.append(dependency)
    return tuple(dependencies)


def resolve_yolo11_model(configured_path, app_dir=None):
    """解析唯一的显式 MaixCAM2 MUD 路径，不执行平台或模型扫描。"""
    if not configured_path:
        raise ValueError("MaixCAM2 YOLO11 model path must be configured")
    app_dir = app_dir or os.path.dirname(os.path.abspath(__file__))
    path = configured_path
    if not os.path.isabs(path):
        path = os.path.join(app_dir, path)
    if not os.path.isfile(path):
        raise FileNotFoundError("configured MaixCAM2 MUD not found: {}".format(path))
    validate_mud_dependency(path)
    return path
