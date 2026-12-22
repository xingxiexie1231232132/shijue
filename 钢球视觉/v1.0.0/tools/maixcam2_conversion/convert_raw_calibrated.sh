#!/bin/bash
set -euo pipefail

model_name=${1:-}
images_dir=${2:-JPEGImages_60new}
images_num=${3:-88}
config_path=${4:-Config.raw-head.json}
model_path="${model_name}.onnx"
input_names=images
output_names="/model.23/Concat_output_0,/model.23/Concat_1_output_0,/model.23/Concat_2_output_0"

if [ -z "$model_name" ] || [ ! -f "$model_path" ]; then
    echo "usage: bash convert_raw_calibrated.sh MODEL_NAME [IMAGE_DIR] [IMAGE_COUNT] [CONFIG]" >&2
    exit 2
fi
if [ ! -d "$images_dir" ] || [ ! -f "$config_path" ]; then
    echo "calibration directory or config file is missing" >&2
    exit 2
fi

echo "Converting ${model_path} with ${images_num} images from ${images_dir}"

rm -rf tmp1
mkdir -p tmp1
onnx_extracted="tmp1/${model_name}_extracted.onnx"
onnxsim_path="tmp1/${model_name}.onnx"
python extract_onnx.py "$model_path" "$onnx_extracted" "$input_names" "$output_names"
onnxsim "$onnx_extracted" "$onnxsim_path"
python pack_calibration.py "$images_dir" "$images_num"

mkdir -p out

build_model() {
    local npu_mode=$1
    local output_suffix=$2
    rm -rf tmp
    mkdir tmp
    cp "$config_path" tmp/Config.json
    sed -i "/npu_mode/c\"npu_mode\": \"${npu_mode}\"," tmp/Config.json
    sed -i "/calibration_size/c\\\"calibration_size\": ${images_num}," tmp/Config.json
    pulsar2 build \
        --target_hardware AX620E \
        --input "$onnxsim_path" \
        --output_dir tmp \
        --config tmp/Config.json
    cp tmp/compiled.axmodel "out/${model_name}_${output_suffix}.axmodel"
}

build_model NPU1 vnpu
build_model NPU2 npu
rm -rf tmp
echo "Generated out/${model_name}_vnpu.axmodel and out/${model_name}_npu.axmodel"
