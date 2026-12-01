#!/usr/bin/env python3
"""Reproduce the original-Nemotron trial decoder; never modifies its source."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True, help="Original bundle")
    parser.add_argument("--dst", type=Path, required=True, help="New external trial folder")
    args = parser.parse_args()
    if args.dst.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error("trial payloads must stay outside the repository")
    args.dst.mkdir(parents=True, exist_ok=False)
    model = onnx.load(args.src / "decoder_model.onnx")

    def promote(tensor):
        if tensor.data_type == TensorProto.FLOAT16:
            tensor.CopyFrom(numpy_helper.from_array(
                numpy_helper.to_array(tensor).astype(np.float32), tensor.name))

    for tensor in model.graph.initializer:
        promote(tensor)
    for node in model.graph.node:
        for attr in node.attribute:
            if attr.type == onnx.AttributeProto.TENSOR:
                promote(attr.t)
            if node.op_type == "Cast" and attr.name == "to" and attr.i == TensorProto.FLOAT16:
                attr.i = TensorProto.FLOAT
    for value in [*model.graph.value_info, *model.graph.input, *model.graph.output]:
        if value.type.HasField("tensor_type") and value.type.tensor_type.elem_type == TensorProto.FLOAT16:
            value.type.tensor_type.elem_type = TensorProto.FLOAT
    intermediate = args.dst / "decoder-fp32.onnx"
    onnx.save(model, intermediate)
    quantize_dynamic(intermediate, args.dst / "decoder_model.onnx",
                     weight_type=QuantType.QInt8, per_channel=True,
                     op_types_to_quantize=["MatMul", "LSTM", "Gather"],
                     use_external_data_format=True)
    quantized = onnx.load(args.dst / "decoder_model.onnx", load_external_data=False)
    files = {}
    for path in args.dst.glob("decoder_model.onnx*"):
        files[path.name] = {"bytes": path.stat().st_size,
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    report = {"source": str(args.src.resolve()), "onnx_version": onnx.__version__,
              "recipe": "Exact FP16-to-FP32 promotion then per-channel dynamic QInt8 LSTM/MatMul/Gather",
              "ops": dict(Counter(node.op_type for node in quantized.graph.node)), "files": files}
    (args.dst / "DECODER-QUANTIZATION.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"destination": str(args.dst), "files": files}, indent=2))


if __name__ == "__main__":
    main()
