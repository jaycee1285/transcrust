"""Exact FP16->FP32 encoder-value promotion for an existing Q4 ASR bundle.

No weight requantization: Q4 code/zero payloads remain byte-identical. The
optional MatMulNBits accuracy level changes runtime arithmetic, so recognition
and memory must be tested separately. One tensor is copied at a time; no full
floating model is materialized. Original files are never modified.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper, external_data_helper


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()


def promote_tensor(tensor, base):
    if external_data_helper.uses_external_data(tensor):
        # Trial bundles deliberately hardlink immutable payloads. ONNX 1.23's
        # generic loader rejects hardlinks; read the explicit bounded range
        # ourselves, while requiring its resolved path to stay in the bundle.
        info = {x.key:x.value for x in tensor.external_data}
        path = (base/info['location']).resolve()
        if not path.is_relative_to(base.resolve()):
            raise ValueError('external payload escapes bundle')
        offset = int(info.get('offset',0))
        length = int(info.get('length',path.stat().st_size-offset))
        if offset<0 or length<0 or offset+length>path.stat().st_size:
            raise ValueError('invalid external payload range')
        with path.open('rb') as stream:
            stream.seek(offset)
            payload = stream.read(length)
        local = TensorProto()
        local.CopyFrom(tensor)
        local.ClearField('external_data')
        local.data_location = TensorProto.DEFAULT
        local.raw_data = payload
        array = numpy_helper.to_array(local)
    else:
        array = numpy_helper.to_array(tensor)
    if tensor.data_type == TensorProto.FLOAT16:
        return numpy_helper.from_array(array.astype(np.float32),tensor.name),True
    return numpy_helper.from_array(array,tensor.name),False


def promote_type(typ):
    if typ.HasField('tensor_type') and typ.tensor_type.elem_type==TensorProto.FLOAT16:
        typ.tensor_type.elem_type = TensorProto.FLOAT
    if typ.HasField('sequence_type'):
        promote_type(typ.sequence_type.elem_type)
    if typ.HasField('optional_type'):
        promote_type(typ.optional_type.elem_type)


def promote_graph(graph, base, metrics):
    for value in list(graph.input)+list(graph.output)+list(graph.value_info):
        promote_type(value.type)
    for node in graph.node:
        for attr in node.attribute:
            if attr.type==onnx.AttributeProto.TENSOR:
                converted,changed = promote_tensor(attr.t,base)
                attr.t.CopyFrom(converted)
                metrics['half_tensor_attributes_promoted'] += changed
            elif attr.type==onnx.AttributeProto.TENSORS:
                for t in attr.tensors:
                    converted,changed = promote_tensor(t,base)
                    t.CopyFrom(converted)
                    metrics['half_tensor_attributes_promoted'] += changed
            elif attr.type==onnx.AttributeProto.GRAPH:
                promote_graph(attr.g,base,metrics)
            elif attr.type==onnx.AttributeProto.GRAPHS:
                for subgraph in attr.graphs:
                    promote_graph(subgraph,base,metrics)
            elif attr.type==onnx.AttributeProto.INT and attr.name in ['to','dtype','stash_type','output_type'] and attr.i==TensorProto.FLOAT16:
                attr.i = TensorProto.FLOAT
                metrics['half_dtype_attributes_promoted'] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--src',type=Path,required=True)
    parser.add_argument('--dst',type=Path,required=True)
    parser.add_argument('--accuracy',type=int,choices=[0,4],required=True)
    args = parser.parse_args()
    if args.dst.exists() or args.dst.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error('destination must be new and outside the repository')
    args.dst.mkdir(parents=True)
    model = onnx.load(args.src/'encoder_model.onnx',load_external_data=False)
    if model.functions:
        raise ValueError('local functions need an explicit promotion implementation')
    if any(a.type in [onnx.AttributeProto.GRAPH,onnx.AttributeProto.GRAPHS]
           for n in model.graph.node for a in n.attribute):
        raise ValueError('nested graph initializers need an explicit external-data implementation')
    matrices = [n for n in model.graph.node if n.op_type=='MatMulNBits']
    protected = {n.input[i] for n in matrices for i in [1,3] if len(n.input)>i and n.input[i]}
    metrics = {'half_tensor_attributes_promoted':0,'half_dtype_attributes_promoted':0,
               'half_initializers_promoted':0,'half_initializer_original_bytes':0,
               'unchanged_q4_payloads':{},'matmul_count':len(matrices)}
    with (args.dst/'encoder_model.onnx.data').open('wb') as stream:
        for tensor in model.graph.initializer:
            old_type = tensor.data_type
            original_bytes = math.prod(tensor.dims)*2 if old_type==TensorProto.FLOAT16 else 0
            converted,changed = promote_tensor(tensor,args.src)
            payload = converted.raw_data
            if tensor.name in protected:
                if changed:
                    raise ValueError('packed Q4 code/zero unexpectedly floating: '+tensor.name)
                metrics['unchanged_q4_payloads'][tensor.name] = {
                    'bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest()}
            metrics['half_initializers_promoted'] += changed
            metrics['half_initializer_original_bytes'] += original_bytes
            # Align payloads without retaining a second full model in memory.
            padding = (-stream.tell())%64
            stream.write(bytes(padding))
            offset = stream.tell()
            stream.write(payload)
            tensor.CopyFrom(converted)
            external_data_helper.set_external_data(tensor,'encoder_model.onnx.data',offset,len(payload))
            tensor.ClearField('raw_data')
    promote_graph(model.graph,args.src,metrics)
    for node in matrices:
        for attr in list(node.attribute):
            if attr.name=='accuracy_level':
                node.attribute.remove(attr)
        node.attribute.append(helper.make_attribute('accuracy_level',args.accuracy))
    onnx.save_model(model,args.dst/'encoder_model.onnx')
    onnx.checker.check_model(str(args.dst/'encoder_model.onnx'))
    for source in args.src.iterdir():
        if source.is_file() and not source.name.startswith('encoder_model') and source.name!='VARIANT.json':
            shutil.copy2(source,args.dst/source.name)
    manifest = {'source':str(args.src.resolve()),'source_graph_sha256':digest(args.src/'encoder_model.onnx'),
                'transform':'all encoder FP16 values/constants/scales/dtypes exactly promoted to FP32',
                'matmul_accuracy_level':args.accuracy,'weights_requantized':False,
                'chunk_mel_frames':112,'metrics':metrics,
                'files':{p.name:{'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(args.dst.iterdir()) if p.is_file()}}
    (args.dst/'FP32-CONTROL.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({k:v for k,v in manifest.items() if k!='metrics'},indent=2))


if __name__=='__main__':
    main()
