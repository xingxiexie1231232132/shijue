"""Export an Ultralytics YOLO11 Detect checkpoint with three raw head maps.

Recent Ultralytics releases export a decoded ``[1, 4 + nc, anchors]`` tensor.
MaixCAM2 MaixPy's YOLO11 decoder instead consumes the three pre-decode Detect
feature maps, one for each stride. This exporter preserves the trained weights
and changes only the exported Detect.forward interface.
"""

import argparse
import types
from pathlib import Path

import onnx
import torch
from ultralytics import YOLO


OUTPUT_NAMES = (
    "/model.23/Concat_output_0",
    "/model.23/Concat_1_output_0",
    "/model.23/Concat_2_output_0",
)


def _raw_detect_forward(self, features):
    return tuple(
        torch.cat((self.cv2[index](features[index]), self.cv3[index](features[index])), 1)
        for index in range(self.nl)
    )


def export_raw(checkpoint, output, height, width):
    yolo = YOLO(str(checkpoint))
    model = yolo.model.float().eval()
    detect = model.model[-1]

    if detect.__class__.__name__ != "Detect":
        raise RuntimeError("checkpoint does not end in a YOLO Detect head")
    if int(detect.nl) != 3:
        raise RuntimeError("MaixPy YOLO11 requires exactly three Detect scales")
    if int(detect.nc) <= 0:
        raise RuntimeError("checkpoint has no detection classes")

    detect.forward = types.MethodType(_raw_detect_forward, detect)
    sample = torch.zeros(1, 3, int(height), int(width), dtype=torch.float32)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    with torch.no_grad():
        raw_outputs = model(sample)
    expected_channels = int(detect.reg_max) * 4 + int(detect.nc)
    expected_shapes = (
        (1, expected_channels, height // 8, width // 8),
        (1, expected_channels, height // 16, width // 16),
        (1, expected_channels, height // 32, width // 32),
    )
    actual_shapes = tuple(tuple(int(v) for v in item.shape) for item in raw_outputs)
    if actual_shapes != expected_shapes:
        raise RuntimeError(
            "unexpected raw Detect shapes: {} != {}".format(actual_shapes, expected_shapes)
        )

    torch.onnx.export(
        model,
        sample,
        str(output),
        input_names=["images"],
        output_names=list(OUTPUT_NAMES),
        opset_version=11,
        do_constant_folding=True,
        dynamo=False,
    )

    graph = onnx.load(str(output), load_external_data=False)
    exported_shapes = tuple(
        tuple(dim.dim_value for dim in value.type.tensor_type.shape.dim)
        for value in graph.graph.output
    )
    if exported_shapes != expected_shapes:
        raise RuntimeError(
            "exported ONNX shapes are wrong: {} != {}".format(
                exported_shapes,
                expected_shapes,
            )
        )
    print("raw YOLO11 ONNX: {}".format(output))
    print("outputs: {}".format(tuple(zip(OUTPUT_NAMES, exported_shapes))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint")
    parser.add_argument("output")
    parser.add_argument("--height", type=int, default=256)
    parser.add_argument("--width", type=int, default=320)
    args = parser.parse_args()
    export_raw(args.checkpoint, args.output, args.height, args.width)


if __name__ == "__main__":
    main()
