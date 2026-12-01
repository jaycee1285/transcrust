"""Package a verified Redux ONNX export for the existing single-utterance loader.

Photon's feature graph returns one extra masked frame. The current Rust loader
gets its encoder length from the feature shape, so trim to features_lens inside
this graph. This keeps the model's valid length without changing shared ASR code.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np
import onnx
from onnx import helper, numpy_helper


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("export", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--accuracy-level", type=int, choices=(0, 4), default=0)
    a = p.parse_args()
    if a.destination.exists():
        p.error("destination already exists")
    if a.destination.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error("payloads must stay outside repo")
    pre = onnx.load(a.export / "preprocessor.onnx")
    # Preserve every original consumer/output except the public feature output.
    assert any(o.name == "features" for o in pre.graph.output)
    for node in pre.graph.node:
        for index, output in enumerate(node.output):
            if output == "features":
                node.output[index] = "phone_features_full"
        for index, inp in enumerate(node.input):
            if inp == "features":
                node.input[index] = "phone_features_full"
    pre.graph.initializer.extend([
        numpy_helper.from_array(np.array([0], np.int64), "phone_trim_start"),
        numpy_helper.from_array(np.array([2], np.int64), "phone_trim_axis"),
    ])
    pre.graph.node.append(helper.make_node(
        "Slice", ["phone_features_full", "phone_trim_start", "features_lens", "phone_trim_axis"],
        ["features"], name="phone_trim_to_valid_features"))
    # This adapter is for batch one, as all tc_transcribe phone calls are.
    for value in list(pre.graph.input) + list(pre.graph.output):
        value.type.tensor_type.shape.dim[0].dim_value = 1
    helper.set_model_props(pre, {"transcrust.adapter": "batch1; trim features to features_lens"})
    a.destination.mkdir(parents=True)
    onnx.save(pre, a.destination / "nemo128.onnx")
    encoder = onnx.load(a.export / "encoder-model.onnx")
    nbits = [n for n in encoder.graph.node if n.op_type == "MatMulNBits"]
    if not nbits or any(next(x.i for x in n.attribute if x.name == "bits") != 2 for n in nbits):
        raise ValueError("expected exact 2-bit Redux export")
    for node in nbits:
        attrs = [x for x in node.attribute if x.name != "accuracy_level"]
        del node.attribute[:]
        node.attribute.extend(attrs + [helper.make_attribute("accuracy_level", a.accuracy_level)])
    onnx.save(encoder, a.destination / "encoder-model.int2.onnx")
    for name in ("decoder_joint-model.onnx", "vocab.txt", "config.json"):
        shutil.copy2(a.export / name, a.destination / name)
    manifest = {"source": "moondream/parakeet-redux",
                "revision": "2bf128600aac4b16946f7ed8372e56117fe5e23b",
                "exporter_revision": "1c285ba78d6f1880803f65355133a5ad3559a407",
                "license": "CC-BY-4.0", "bits": 2, "accuracy_level": a.accuracy_level,
                "preprocessor": "source Photon recipe, feature axis trimmed to valid length, batch1",
                "decoder": "original exported FP32, unchanged", "files": {}}
    for path in a.destination.iterdir():
        with path.open("rb") as f:
            manifest["files"][path.name] = {"bytes": path.stat().st_size,
                "sha256": hashlib.file_digest(f, "sha256").hexdigest()}
    (a.destination / "SOURCE.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (a.destination / "NOTICE").write_text(
        "Moondream Parakeet Redux, derived from NVIDIA Parakeet TDT 0.6B v3.\n"
        "Both CC-BY-4.0. https://huggingface.co/moondream/parakeet-redux\n"
        "ONNX conversion by eschmidbauer, CC-BY-4.0.\n"
        "https://huggingface.co/eschmidbauer/parakeet-redux-onnx\n"
        f"Local changes: exact 2-bit weight packing; accuracy_level={a.accuracy_level}; "
        "batch-one valid-feature trimming.\n")
    onnx.checker.check_model(str(a.destination / "nemo128.onnx"))
    onnx.checker.check_model(str(a.destination / "encoder-model.int2.onnx"))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
