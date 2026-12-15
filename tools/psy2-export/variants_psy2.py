"""Joint and encoder variants for TranscribePsy2-250M, one change each (2026-12-13).

Found on the first run: the per-tensor int8 joint (Ultra's recipe) garbles sub-words on this
640-wide model ("shepher", "bo af af") while the fp32 joint matches NeMo's own greedy text
word for word. And plain w4a8 leaves the 48 pointwise convs (kernel 1, ~118 MB fp32) untouched,
because MatMulNBits only sees MatMul.

  nix develop path:$PWD -c .venv/bin/python -I variants_psy2.py --build <out>/raw --nemo128 <nemo128.onnx> --out <out>

Joints (all with the fp32 encoder, so only the joint changes):
  J0-fp32     the exported joint, unquantized
  J1-int8pc   dynamic int8, per-channel weights
  J2-int8-out dynamic int8, output projection (joint_net.2, 640x8208) kept fp32
  J3-w4mm     the three joint MatMuls at int4/acc4; LSTM and embedding fp32
Encoders (with whichever joint is named by --joint):
  E-w4a8-pw   pointwise convs rewritten as MatMul, then w4a8 like Parakeet's keeper
"""
import argparse
import shutil
from pathlib import Path

import numpy as np
import onnx
from onnx import helper, numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic
from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer

BLOCK = 128


def nbits(model, exclude=()):
    q = MatMulNBitsQuantizer(model, bits=4, block_size=BLOCK, is_symmetric=False, nodes_to_exclude=list(exclude))
    q.process()
    m = q.model.model
    for node in m.graph.node:
        if node.op_type == "MatMulNBits":
            for a in list(node.attribute):
                if a.name == "accuracy_level":
                    node.attribute.remove(a)
            # accuracy_level 4: int8 activations, the usable CPU decode rate (Parakeet w4a8's setting).
            node.attribute.append(helper.make_attribute("accuracy_level", 4))
    return m


def pointwise_to_matmul(model):
    """Conv(x[B,C,T], W[O,C,1], b) -> Transpose(x)[B,T,C] @ W^T[C,O] + b -> Transpose -> [B,O,T]."""
    g = model.graph
    inits = {i.name: i for i in g.initializer}
    out_nodes, n = [], 0
    for node in g.node:
        w = inits.get(node.input[1]) if node.op_type == "Conv" and len(node.input) > 1 else None
        attrs = {a.name: helper.get_attribute_value(a) for a in node.attribute}
        if w is None or len(w.dims) != 3 or w.dims[2] != 1 or attrs.get("group", 1) != 1:
            out_nodes.append(node)
            continue
        wt = numpy_helper.to_array(w)[:, :, 0].T.copy()  # [C, O]
        wname = node.input[1] + "_mm"
        g.initializer.append(numpy_helper.from_array(wt.astype(np.float32), wname))
        x, y, base = node.input[0], node.output[0], node.name or f"pw{n}"
        t_in, mm = f"{base}_tin", f"{base}_mm"
        out_nodes.append(helper.make_node("Transpose", [x], [t_in], perm=[0, 2, 1], name=f"{base}/Transpose_in"))
        if len(node.input) > 2 and node.input[2]:
            out_nodes.append(helper.make_node("MatMul", [t_in, wname], [mm + "_raw"], name=f"{base}/MatMul"))
            out_nodes.append(helper.make_node("Add", [mm + "_raw", node.input[2]], [mm], name=f"{base}/Add"))
        else:
            out_nodes.append(helper.make_node("MatMul", [t_in, wname], [mm], name=f"{base}/MatMul"))
        out_nodes.append(helper.make_node("Transpose", [mm], [y], perm=[0, 2, 1], name=f"{base}/Transpose_out"))
        n += 1
    del g.node[:]
    g.node.extend(out_nodes)
    used = {i for nd in g.node for i in nd.input}
    keep = [i for i in g.initializer if i.name in used]
    del g.initializer[:]
    g.initializer.extend(keep)
    print(f"pointwise convs rewritten: {n}")
    return model


def folder(out: Path, name: str, raw: Path, nemo128: Path) -> Path:
    d = out / name
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(raw / "vocab.txt", d / "vocab.txt")
    shutil.copy(nemo128, d / "nemo128.onnx")
    return d


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--build", required=True, type=Path, help="raw export dir from export_psy2.py")
    p.add_argument("--nemo128", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--joint", default="J0-fp32", help="joint folder to pair with encoder variants")
    p.add_argument("--only", choices=["joints", "encoders"], default=None)
    a = p.parse_args()
    raw, out = a.build, a.out
    joint_src = raw / "decoder_joint-model.clean.onnx"
    # The phone apps hardcode decoder_joint-model.int8.onnx (ultra-export footgun 3), so every
    # variant ships under that name whatever its real precision.
    jname = "decoder_joint-model.int8.onnx"

    if a.only in (None, "joints"):
        for name in ["J0-fp32", "J1-int8pc", "J2-int8-out", "J3-w4mm"]:
            d = folder(out, name, raw, a.nemo128)
            shutil.copy(raw / "encoder-model.onnx", d / "encoder-model.onnx")
            if name == "J0-fp32":
                shutil.copy(joint_src, d / jname)
            elif name == "J1-int8pc":
                quantize_dynamic(str(joint_src), str(d / jname), weight_type=QuantType.QUInt8, per_channel=True)
            elif name == "J2-int8-out":
                quantize_dynamic(str(joint_src), str(d / jname), weight_type=QuantType.QUInt8,
                                 nodes_to_exclude=["/joint/joint_net/joint_net.2/MatMul"])
            else:
                onnx.save(nbits(onnx.load(str(joint_src))), str(d / jname))
            print(f"{name}: joint {(d / jname).stat().st_size / 1e6:.1f} MB")

    if a.only in (None, "encoders"):
        d = folder(out, "E-w4a8-pw", raw, a.nemo128)
        shutil.copy(out / a.joint / jname, d / jname)
        m = pointwise_to_matmul(onnx.load(str(raw / "encoder-model.onnx")))
        onnx.save(nbits(m), str(d / "encoder-model.int4.onnx"))
        size = sum(f.stat().st_size for f in d.iterdir()) / 1e6
        print(f"E-w4a8-pw: encoder {(d / 'encoder-model.int4.onnx').stat().st_size / 1e6:.0f} MB, folder {size:.0f} MB, joint from {a.joint}")


if __name__ == "__main__":
    main()
