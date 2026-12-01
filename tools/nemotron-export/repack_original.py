"""Research-only cascaded Q4->Q2 and retained FP16 pointwise weight packing.

No training, calibration speech, source download, or installed-file mutation.
Q2 CPU operators run FP32 (ORT 1.24 rejects its FLOAT16 Q2 kernel), with explicit
casts back to the original graph dtype. Decoder/frontend are copied unchanged.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np
import onnx
from onnx import helper, numpy_helper, TensorProto
from onnxruntime.quantization.matmul_nbits_quantizer import DefaultWeightOnlyQuantizer, DefaultWeightOnlyQuantConfig


def hqq_pack(weight, block_size):
    """ORT HQQ weights, with the fractional zero stored as a low-rank correction.

    CPU Q2 accepts packed integer zeros only. For each K block,
    s*(q-z_float) == s*(q-z_int) + s*(z_int-z_float). Summing A over that block
    applies the constant correction without expanding a full floating matrix.
    """
    import torch
    from onnxruntime.quantization.matmul_nbits_quantizer import HQQWeightOnlyQuantizer, HQQWeightOnlyQuantConfig
    torch.set_num_threads(4)
    assert weight.shape[0] % block_size == 0
    quantizer = HQQWeightOnlyQuantizer(HQQWeightOnlyQuantConfig(bits=2, block_size=block_size))
    values, scales, zeros = quantizer.quantize_internal(torch.from_numpy(weight.T.copy()),
        bits=2, group_size=block_size, axis=1)
    scales, zeros = scales.numpy(), zeros.numpy()
    n, blocks = scales.shape
    q = values.numpy().astype(np.uint8).reshape(n, blocks, block_size)
    packed = q[:, :, 0::4] | q[:, :, 1::4] << 2 | q[:, :, 2::4] << 4 | q[:, :, 3::4] << 6
    integer_zeros = np.rint(zeros).clip(0, 3).astype(np.uint8)
    padded = np.zeros((n, (blocks + 3) // 4 * 4), np.uint8)
    padded[:, :blocks] = integer_zeros
    packed_zeros = padded[:, 0::4] | padded[:, 1::4] << 2 | padded[:, 2::4] << 4 | padded[:, 3::4] << 6
    correction = ((integer_zeros.astype(np.float32) - zeros) * scales).T.copy()
    return packed, scales, packed_zeros, correction


def unpack(node, initializers):
    attrs = {a.name: helper.get_attribute_value(a) for a in node.attribute}
    assert attrs["bits"] == 4, "source must be the installed Q4 graph"
    packed = numpy_helper.to_array(initializers[node.input[1]])
    scales = numpy_helper.to_array(initializers[node.input[2]])
    n, blocks, _ = packed.shape
    values = np.empty((n, blocks, attrs["block_size"]), np.float32)
    values[:, :, 0::2] = packed & 15
    values[:, :, 1::2] = packed >> 4
    if len(node.input) > 3 and node.input[3]:
        zp = numpy_helper.to_array(initializers[node.input[3]])
        zeros = np.empty((n, zp.shape[1] * 2), np.float32)
        zeros[:, 0::2] = zp & 15
        zeros[:, 1::2] = zp >> 4
        zeros = zeros[:, :blocks]
    else:
        zeros = np.full((n, blocks), 8, np.float32)
    values = (values - zeros[:, :, None]) * scales.astype(np.float32)[:, :, None]
    return values.reshape(n, -1)[:, :attrs["K"]].T.copy(), scales.dtype


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--src", type=Path, required=True)
    p.add_argument("--dst", type=Path, required=True)
    p.add_argument("--matmul-bits", type=int, choices=[2, 3, 4], default=2)
    p.add_argument("--pointwise-bits", type=int, choices=[2, 4], default=4)
    p.add_argument("--block-size", type=int, default=128)
    p.add_argument("--q2-scope", choices=["all", "ffn", "ffn1", "ffn2"], default="all")
    p.add_argument("--method", choices=["rtn", "hqq"], default="rtn")
    p.add_argument("--q3-float32", action="store_true")
    p.add_argument("--q3-unpack", choices=["u32", "u8"], default="u32")
    p.add_argument("--q3-activation-gate", action="store_true")
    a = p.parse_args()
    if a.q3_activation_gate and (a.matmul_bits != 3 or a.q3_unpack != "u8"):
        p.error("--q3-activation-gate requires --matmul-bits 3 --q3-unpack u8")
    if a.dst.exists():
        p.error("destination exists; preserve prior trials")
    if a.dst.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error("trial payloads must stay outside the repository")
    a.dst.mkdir(parents=True)
    model = onnx.load(a.src / "encoder_model.onnx")
    if a.matmul_bits == 3 and next(v.version for v in model.opset_import if v.domain == "") < 18:
        # Adapt changed standard-op schemas before adding opset-18 byte operations.
        model = onnx.version_converter.convert_version(model, 18)
    graph = model.graph
    init = {i.name: i for i in graph.initializer}
    nodes, metrics = [], []
    quantizers = {bits: DefaultWeightOnlyQuantizer(DefaultWeightOnlyQuantConfig(
        bits=bits, block_size=a.block_size, is_symmetric=False)) for bits in [2, 4]}

    def q3_node(weight, inp, out, name, original_half):
        from q3_runtime import pack_q3_codes, append_q3_unpack
        if a.q3_unpack == "u8":
            from q3_runtime import append_q3_unpack_u8
            append_q3_unpack = append_q3_unpack_u8
        prefix = name + "__packed3"
        k, n = weight.shape
        blocks = (k + a.block_size - 1) // a.block_size
        transposed = np.pad(weight.T, ((0, 0), (0, blocks * a.block_size - k)))
        half = original_half and not a.q3_float32 and a.method == "rtn"
        if a.method == "hqq":
            import torch
            from onnxruntime.quantization.matmul_nbits_quantizer import HQQWeightOnlyQuantizer, HQQWeightOnlyQuantConfig
            torch.set_num_threads(4)
            h = HQQWeightOnlyQuantizer(HQQWeightOnlyQuantConfig(bits=3, block_size=a.block_size))
            q, s, z = h.quantize_internal(torch.from_numpy(transposed.copy()), bits=3,
                group_size=a.block_size, axis=1)
            codes = q.numpy().astype(np.uint8).reshape(n, blocks, a.block_size)
            scales = s.numpy()
            zeros = z.numpy() + 4  # Runtime Q4 codes are Q3 codes + 4.
        else:
            data = transposed.reshape(n, blocks, a.block_size)
            lo, hi = data.min(axis=2), data.max(axis=2)
            scales = np.maximum((hi - lo) / 7, np.finfo(np.float32).tiny)
            z = np.rint(-lo / scales).clip(0, 7).astype(np.uint8)
            scales = scales.astype(np.float16 if half else np.float32)
            scales = np.maximum(scales, np.finfo(scales.dtype).tiny)
            codes = (np.rint(data / scales.astype(np.float32)[:, :, None]) + z[:, :, None]).clip(0, 7).astype(np.uint8)
            zp = np.zeros((n, (blocks + 1) // 2 * 2), np.uint8)
            zp[:, :blocks] = z + 4
            zeros = zp[:, 0::2] | zp[:, 1::2] << 4
        packed = pack_q3_codes(codes)
        before = len(graph.node)
        bname = append_q3_unpack(graph, packed, prefix, activation_name=inp) if a.q3_activation_gate else append_q3_unpack(graph, packed, prefix)
        result = list(graph.node)[before:]
        del graph.node[before:]
        graph.initializer.extend([numpy_helper.from_array(scales, prefix + "_scales"),
            numpy_helper.from_array(zeros, prefix + "_zeros")])
        needs_cast = original_half and not half
        if needs_cast:
            result.append(helper.make_node("Cast", [inp], [prefix + "_input32"], to=TensorProto.FLOAT))
            inp = prefix + "_input32"
        result.append(helper.make_node("MatMulNBits", [inp, bname, prefix + "_scales", prefix + "_zeros"],
            [prefix + "_output32" if needs_cast else out], domain="com.microsoft", name=prefix,
            K=k, N=n, bits=4, block_size=a.block_size))
        if needs_cast:
            result.append(helper.make_node("Cast", [prefix + "_output32"], [out], to=TensorProto.FLOAT16))
        return result

    def packed_node(weight, inp, out, name, bits, original_half):
        correction = None
        if bits == 2 and a.method == "hqq":
            print("HQQ packing", name, list(weight.shape), flush=True)
            packed, scales, zeros, correction = hqq_pack(weight.astype(np.float32), a.block_size)
        else:
            packed, scales, zeros = quantizers[bits].qbits_block_quant(weight.astype(np.float32))
        prefix = name + f"__packed{bits}"
        names = [prefix + suffix for suffix in ["_weights", "_scales", "_zeros"]]
        graph.initializer.extend([numpy_helper.from_array(x, name) for x, name in
                                  zip([packed, scales, zeros], names, strict=True)])
        result = []
        if original_half:
            result.append(helper.make_node("Cast", [inp], [prefix + "_input32"], to=TensorProto.FLOAT))
            inp = prefix + "_input32"
        final = prefix + "_output32" if original_half else out
        quant_output = prefix + "_raw" if correction is not None else final
        result.append(helper.make_node("MatMulNBits", [inp] + names,
            [quant_output], name=prefix, domain="com.microsoft",
            K=weight.shape[0], N=weight.shape[1], bits=bits, block_size=a.block_size))
        if correction is not None:
            graph.initializer.extend([
                numpy_helper.from_array(correction, prefix + "_correction"),
                numpy_helper.from_array(np.array([-1, weight.shape[0] // a.block_size, a.block_size], np.int64), prefix + "_groups"),
                numpy_helper.from_array(np.array([-1], np.int64), prefix + "_axes"),
            ])
            result.extend([
                helper.make_node("Shape", [quant_output], [prefix + "_shape"]),
                helper.make_node("Reshape", [inp, prefix + "_groups"], [prefix + "_grouped"]),
                helper.make_node("ReduceSum", [prefix + "_grouped", prefix + "_axes"], [prefix + "_sums"], keepdims=0),
                helper.make_node("MatMul", [prefix + "_sums", prefix + "_correction"], [prefix + "_flat_correction"]),
                helper.make_node("Reshape", [prefix + "_flat_correction", prefix + "_shape"], [prefix + "_offset"]),
                helper.make_node("Add", [quant_output, prefix + "_offset"], [final]),
            ])
        if original_half:
            result.append(helper.make_node("Cast", [prefix + "_output32"], [out], to=TensorProto.FLOAT16))
        return result

    for index, node in enumerate(list(graph.node)):
        if node.op_type == "MatMulNBits":
            selected = (a.q2_scope == "all" or ("/feed_forward" in node.name if a.q2_scope == "ffn"
                else f"/feed_forward{a.q2_scope[-1]}/" in node.name))
            if a.matmul_bits == 4 or not selected:
                # This arm is the trusted Q4 baseline, not a second rounding of its weights.
                nodes.append(node)
                attrs = {v.name:helper.get_attribute_value(v) for v in node.attribute}
                metrics.append({"kind":"retained_q4", "name":node.name,
                    "shape":[attrs["K"],attrs["N"]], "bits":4})
                continue
            if len(node.input) > 4:
                raise ValueError("unhandled optional MatMulNBits inputs")
            weight, dtype = unpack(node, init)
            if a.matmul_bits == 3:
                nodes += q3_node(weight, node.input[0], node.output[0], node.name or f"mm{index}", dtype == np.float16)
            else:
                nodes += packed_node(weight, node.input[0], node.output[0], node.name or f"mm{index}",
                                     a.matmul_bits, dtype == np.float16)
            metrics.append({"kind":"cascaded_q4", "name":node.name, "shape":list(weight.shape), "bits":a.matmul_bits})
        elif node.op_type == "Conv" and node.input[1] in init:
            w = init[node.input[1]]
            attrs = {v.name: helper.get_attribute_value(v) for v in node.attribute}
            valid = len(w.dims) == 3 and w.dims[2] == 1 and attrs.get("group", 1) == 1
            valid &= all(v == 1 for v in attrs.get("strides", [1]))
            valid &= all(v == 0 for v in attrs.get("pads", [0, 0]))
            valid &= all(v == 1 for v in attrs.get("dilations", [1]))
            if not valid:
                nodes.append(node)
                continue
            prefix = (node.name or f"conv{index}") + "__pointwise"
            weight = numpy_helper.to_array(w)[:, :, 0].T.astype(np.float32).copy()
            nodes.append(helper.make_node("Transpose", [node.input[0]], [prefix + "_input"], perm=[0, 2, 1]))
            nodes += packed_node(weight, prefix + "_input", prefix + "_matmul", prefix,
                                 a.pointwise_bits, w.data_type == TensorProto.FLOAT16)
            last = prefix + "_matmul"
            if len(node.input) > 2 and node.input[2]:
                nodes.append(helper.make_node("Add", [last, node.input[2]], [prefix + "_biased"]))
                last = prefix + "_biased"
            nodes.append(helper.make_node("Transpose", [last], list(node.output), perm=[0, 2, 1]))
            metrics.append({"kind":"fp16_pointwise", "name":node.name, "shape":list(weight.shape), "bits":a.pointwise_bits})
        else:
            nodes.append(node)
    del graph.node[:]
    graph.node.extend(nodes)
    used = {x for node in nodes for x in node.input}
    retained = [i for i in graph.initializer if i.name in used]
    del graph.initializer[:]
    graph.initializer.extend(retained)
    if a.matmul_bits == 3:
        for opset in model.opset_import:
            if opset.domain == "":
                opset.version = max(opset.version, 18)
        model.ir_version = max(model.ir_version, 10)
    onnx.save_model(model, a.dst / "encoder_model.onnx", save_as_external_data=True,
        all_tensors_to_one_file=True, location="encoder_model.onnx.data", size_threshold=1024)
    for src in a.src.iterdir():
        if src.is_file() and not src.name.startswith("encoder"):
            shutil.copy2(src, a.dst / src.name)
    # The directory name is not allowed to silently change the streaming chunk recipe.
    (a.dst / "config.json").write_text(json.dumps({"encoder":{"chunk_mel_frames":112}}) + "\n")
    report = {"source":str(a.src), "cascaded":a.matmul_bits in (2, 3), "matmul_bits":a.matmul_bits,
        "pointwise_bits":a.pointwise_bits, "block_size":a.block_size, "q2_scope":a.q2_scope, "method":a.method,
        "q3_float32":a.q3_float32, "q3_unpack":a.q3_unpack,
        "q3_activation_gate":a.q3_activation_gate,
        "counts":dict(Counter(x["kind"] for x in metrics)), "operators":metrics, "files":{}}
    for src in a.dst.iterdir():
        if src.is_file():
            report["files"][src.name] = {"bytes":src.stat().st_size,
                "sha256":hashlib.file_digest(src.open("rb"), "sha256").hexdigest()}
    report["total_bytes"] = sum(v["bytes"] for v in report["files"].values())
    (a.dst / "QUANTIZATION.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ["operators", "files"]}), flush=True)


if __name__ == "__main__":
    main()
