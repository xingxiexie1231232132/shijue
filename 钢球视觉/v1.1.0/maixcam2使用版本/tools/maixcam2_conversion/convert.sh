#!/bin/bash

set -e

model_name=$1
model_path=${model_name}.onnx
config_path=Config.json
images_dir=JPEGImages
images_num=88
input_names=images

# MaixCAM2 MaixPy nn.YOLO11 consumes three raw four-dimensional Detect maps.
# Run export_raw_yolo11.py before this converter.
output_names="/model.23/Concat_output_0,/model.23/Concat_1_output_0,/model.23/Concat_2_output_0"

if [ -z "$model_name" ] || [ ! -f "$model_path" ]; then
    echo "usage: bash convert.sh <model-name-without-.onnx>" >&2
    exit 2
fi

echo "current path: $(pwd)"

rm -rf tmp1
mkdir -p tmp1
onnx_extracted=tmp1/${model_name}_extracted.onnx
onnxsim_path=tmp1/$model_name.onnx
python extract_onnx.py "$model_path" "$onnx_extracted" "$input_names" "$output_names"
onnxsim "$onnx_extracted" "$onnxsim_path"

python gen_cali_images_tar.py "$images_dir" "$images_num"

mkdir -p out
tmp_config_path=tmp/$config_path

build_model() {
    npu_mode=$1
    output_suffix=$2
    rm -rf tmp
    mkdir tmp
    cp "$config_path" "$tmp_config_path"
    sed -i "/npu_mode/c\"npu_mode\": \"${npu_mode}\"," "$tmp_config_path"
    sed -i "/calibration_size/c\\\"calibration_size\": ${images_num}," "$tmp_config_path"
    pulsar2 build --target_hardware AX620E --input "$onnxsim_path" --output_dir tmp --config "$tmp_config_path"
    cp tmp/compiled.axmodel "out/${model_name}_${output_suffix}.axmodel"
}

echo "Building ${model_name}_vnpu.axmodel"
build_model NPU1 vnpu

echo "Building ${model_name}_npu.axmodel"
build_model NPU2 npu

rm -rf tmp
echo "Generate models done, in out dir"
