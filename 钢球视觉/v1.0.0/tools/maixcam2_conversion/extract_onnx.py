"""Extract the YOLO11 raw output subgraph used by Pulsar2."""

import sys

import onnx


def main():
    if len(sys.argv) != 5:
        raise SystemExit(
            "usage: extract_onnx.py INPUT OUTPUT INPUT_NAMES OUTPUT_NAMES"
        )

    input_names = [name.strip() for name in sys.argv[3].split(",") if name.strip()]
    output_names = [name.strip() for name in sys.argv[4].split(",") if name.strip()]
    onnx.utils.extract_model(sys.argv[1], sys.argv[2], input_names, output_names)


if __name__ == "__main__":
    main()
