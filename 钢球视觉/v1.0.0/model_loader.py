"""Validate the explicitly configured MaixCAM Pro YOLO11 MUD and CVIModel."""

import os


EXPECTED_MUD_TYPE = "cvimodel"
EXPECTED_MODEL_TYPE = "yolo11"
EXPECTED_PAYLOAD_SUFFIX = ".cvimodel"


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


def mud_payload_name(mud_path):
    """Return the CVIModel filename referenced by a MaixCAM Pro MUD."""
    return _mud_value(mud_path, "model")


def validate_mud_dependency(mud_path):
    """Reject non-YOLO11 MUD files and missing MaixCAM Pro payloads."""
    if _mud_value(mud_path, "type").lower() != EXPECTED_MUD_TYPE:
        raise RuntimeError(
            "MaixCAM Pro MUD must use type={}: {}".format(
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

    model_file = mud_payload_name(mud_path)
    if not model_file:
        raise RuntimeError(
            "MaixCAM Pro MUD requires a model entry: {}".format(mud_path)
        )
    if os.path.splitext(model_file)[1].lower() != EXPECTED_PAYLOAD_SUFFIX:
        raise RuntimeError(
            "MaixCAM Pro requires {} payload, got {}".format(
                EXPECTED_PAYLOAD_SUFFIX,
                model_file,
            )
        )

    dependency = os.path.join(os.path.dirname(mud_path), model_file)
    if not os.path.isfile(dependency):
        raise FileNotFoundError(
            "MaixCAM Pro model file referenced by MUD is missing: {}".format(
                dependency
            )
        )
    if os.path.getsize(dependency) <= 0:
        raise RuntimeError(
            "MaixCAM Pro model payload is empty: {}".format(dependency)
        )
    return dependency


def resolve_yolo11_model(configured_path, app_dir=None):
    """Resolve one explicit MaixCAM Pro MUD without platform scanning."""
    if not configured_path:
        raise ValueError("MaixCAM Pro YOLO11 model path must be configured")
    app_dir = app_dir or os.path.dirname(os.path.abspath(__file__))
    path = configured_path
    if not os.path.isabs(path):
        path = os.path.join(app_dir, path)
    if not os.path.isfile(path):
        raise FileNotFoundError(
            "configured MaixCAM Pro MUD not found: {}".format(path)
        )
    validate_mud_dependency(path)
    return path
