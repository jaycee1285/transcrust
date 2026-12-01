"""Audit actual source/candidate matrices and emit exact-native-ORT kernel cases.

No speech is read. Payloads stay outside the repo. Generated cases wrap FP16
operators with FLOAT32 graph I/O so the native probe can run the exact linked
runtime without a Python/runtime-version assumption.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import onnx
from onnx import helper, numpy_helper, TensorProto

from repack_original import unpack
from q3_runtime import append_q3_unpack_u8


def load_owned_bundle(directory):
    """Read bounded ranges in our checksum-known local trial (which uses hardlinks)."""
    model = onnx.load(directory / "encoder_model.onnx", load_external_data=False)
    tensors = list(model.graph.initializer)
    tensors += [a.t for n in model.graph.node for a in n.attribute if a.type == onnx.AttributeProto.TENSOR]
    for tensor in tensors:
        if tensor.data_location != TensorProto.EXTERNAL:
            continue
        fields = {v.key:v.value for v in tensor.external_data}
        path = (directory / fields["location"]).resolve()
        if not path.is_relative_to(directory.resolve()):
            raise ValueError("external tensor escapes known bundle")
        offset, length = int(fields.get("offset",0)), int(fields["length"])
        if min(offset,length)<0 or offset+length>path.stat().st_size:
            raise ValueError("invalid external tensor range")
        with path.open("rb") as stream:
            stream.seek(offset)
            tensor.raw_data = stream.read(length)
        if len(tensor.raw_data)!=length:
            raise ValueError("short external tensor read")
        tensor.ClearField("external_data")
        tensor.data_location = TensorProto.DEFAULT
    return model


def zeros4(array, blocks):
    out = np.empty((array.shape[0], array.shape[1] * 2), np.uint8)
    out[:, 0::2], out[:, 1::2] = array & 15, array >> 4
    return out[:, :blocks]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if a.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error("matrix payloads must stay outside the repository")
    a.output.mkdir(parents=True, exist_ok=True)
    source = onnx.load(a.source / "encoder_model.onnx")
    candidate = load_owned_bundle(a.candidate)
    si = {x.name:x for x in source.graph.initializer}
    ci = {x.name:x for x in candidate.graph.initializer}
    names = ["/pre_encode/out/MatMul_Q4",
        "/layers.0/feed_forward1/linear1/MatMul_Q4",
        "/layers.0/feed_forward1/linear2/MatMul_Q4",
        "/layers.0/self_attn/linear_q/MatMul_Q4",
        "/layers.12/self_attn/linear_out/MatMul_Q4",
        "/layers.12/feed_forward2/linear2/MatMul_Q4",
        "/layers.23/self_attn/linear_pos/MatMul_Q4",
        "/layers.23/feed_forward2/linear2/MatMul_Q4"]
    source_nodes = {n.name:n for n in source.graph.node}
    report = []
    for index, name in enumerate(names):
        node = source_nodes[name]
        original, dtype = unpack(node, si)
        prefix = name + "__packed3"
        packed = numpy_helper.to_array(ci[prefix + "_q3"])
        word = packed.astype(np.uint32)
        word = word[..., 0] | word[..., 1] << 8 | word[..., 2] << 16
        codes = ((word[..., None] >> (np.arange(8, dtype=np.uint32) * 3)) & 7).astype(np.uint8)
        codes = codes.reshape(packed.shape[0], packed.shape[1], -1)
        scales = numpy_helper.to_array(ci[prefix + "_scales"])
        zpacked = numpy_helper.to_array(ci[prefix + "_zeros"])
        zp = zeros4(zpacked, scales.shape[1])
        k, n = original.shape
        represented = ((codes.astype(np.float32) + 4 - zp[:, :, None]) * scales.astype(np.float32)[:, :, None]).reshape(n, -1)[:, :k].T.copy()
        energy = np.sum(original.astype(np.float64) ** 2)
        qenergy = np.sum(represented.astype(np.float64) ** 2)
        error = np.sum((represented.astype(np.float64) - original) ** 2)
        original_zp = zeros4(numpy_helper.to_array(si[node.input[3]]), scales.shape[1])
        row = {"node":name, "shape":[k,n], "source_scale_dtype":str(dtype),
            "source_rms":float(np.sqrt(energy/original.size)),
            "quantized_rms":float(np.sqrt(qenergy/original.size)),
            "source_range":[float(original.min()),float(original.max())],
            "quantized_range":[float(represented.min()),float(represented.max())],
            "relative_weight_rms_error":float(np.sqrt(error/energy)),
            "rms_magnitude_ratio":float(np.sqrt(qenergy/energy)),
            "cosine":float(np.sum(original.astype(np.float64)*represented)/np.sqrt(energy*qenergy)),
            "source_non8_zero_fraction":float(np.mean(original_zp != 8)),
            "q3_zero_range":[int(zp.min())-4,int(zp.max())-4]}
        if index in [0,1,2,4]:
            typ = TensorProto.FLOAT16 if scales.dtype == np.float16 else TensorProto.FLOAT
            graph = helper.make_graph([], "actual-source-matrix",
                [helper.make_tensor_value_info("a", TensorProto.FLOAT, [1,3,k])],
                [helper.make_tensor_value_info(x, TensorProto.FLOAT, [1,3,n]) for x in ["dynamic","static","reference","source"]])
            inp = "a"
            if typ == TensorProto.FLOAT16:
                graph.node.append(helper.make_node("Cast", [inp], ["ah"], to=typ))
                graph.node.append(helper.make_node("Cast", ["ah"], ["ar"], to=TensorProto.FLOAT))
                inp = "ah"
            dynamic = append_q3_unpack_u8(graph, packed, "runtime")
            q4codes = codes + 4
            q4packed = q4codes[:, :, 0::2] | q4codes[:, :, 1::2] << 4
            values = [(q4packed,"static_b"),(scales,"scales"),(zpacked,"zeros"),
                (represented,"quantized_weight"),
                (numpy_helper.to_array(si[node.input[1]]),"source_b"),
                (numpy_helper.to_array(si[node.input[2]]),"source_scales"),
                (numpy_helper.to_array(si[node.input[3]]),"source_zeros")]
            graph.initializer.extend(numpy_helper.from_array(v, key) for v,key in values)
            for b, output, scale, zero in [(dynamic,"dynamic","scales","zeros"),
                ("static_b","static","scales","zeros"),("source_b","source","source_scales","source_zeros")]:
                actual = output + "h" if typ == TensorProto.FLOAT16 else output
                graph.node.append(helper.make_node("MatMulNBits", [inp,b,scale,zero], [actual],
                    domain="com.microsoft",K=k,N=n,bits=4,block_size=codes.shape[2]))
                if typ == TensorProto.FLOAT16:
                    graph.node.append(helper.make_node("Cast", [actual], [output], to=TensorProto.FLOAT))
            graph.node.append(helper.make_node("MatMul", ["ar" if typ == TensorProto.FLOAT16 else "a","quantized_weight"], ["reference"]))
            model = helper.make_model(graph,opset_imports=[helper.make_opsetid("",18),helper.make_opsetid("com.microsoft",1)],ir_version=10)
            onnx.checker.check_model(model)
            path = a.output / f"kernel-{index}.onnx"
            onnx.save_model(model,path)
            row["native_kernel_case"] = str(path)
        report.append(row)
        print(json.dumps(row),flush=True)
    (a.output / "weight-errors.json").write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()
