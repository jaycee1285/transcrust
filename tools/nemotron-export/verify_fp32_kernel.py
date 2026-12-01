"""Build small actual-weight FP32/Q4 CPU probes for native --kernel execution.

Only one existing packed matrix is read. Outputs match nemotron-memory's kernel
probe contract. Payloads/results must stay outside the repository.
"""
import argparse
import json
from pathlib import Path
import time

import numpy as np
import onnx
import onnxruntime as ort
from onnx import helper, numpy_helper, TensorProto

from fp32_control import promote_tensor


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--src',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--prepack',action='store_true')
    a = p.parse_args()
    if a.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error('kernel outputs must stay outside repository')
    a.output.mkdir(parents=True,exist_ok=True)
    model = onnx.load(a.src/'encoder_model.onnx',load_external_data=False)
    node = next(n for n in model.graph.node if n.op_type=='MatMulNBits'
                and '/feed_forward1/linear1/' in n.name)
    attrs = {x.name:helper.get_attribute_value(x) for x in node.attribute if x.name!='accuracy_level'}
    assert attrs['bits']==4 and attrs['K']%attrs['block_size']==0
    initializers = {x.name:x for x in model.graph.initializer}
    arrays = [numpy_helper.to_array(promote_tensor(initializers[name],a.src)[0]) for name in node.input[1:4]]
    q,s,z = arrays
    n,blocks,_ = q.shape
    codes = np.empty((n,blocks,attrs['block_size']),np.float32)
    codes[...,0::2],codes[...,1::2] = q&15,q>>4
    zeros = np.empty((n,z.shape[1]*2),np.float32)
    zeros[:,0::2],zeros[:,1::2] = z&15,z>>4
    weight = ((codes-zeros[:,:blocks,None])*s[...,None]).reshape(n,-1)[:,:attrs['K']].T.copy()
    result = {'matrix':node.name,'shape':[attrs['K'],attrs['N']],'python_ort':ort.__version__,
              'prepacking':a.prepack,'arms':[]}
    for accuracy in [0,4]:
        tensors = [numpy_helper.from_array(v,name) for v,name in zip([q,s,z,weight],['q','s','z','w'],strict=True)]
        nodes = [helper.make_node('MatMulNBits',['a','q','s','z'],['dynamic'],domain='com.microsoft',accuracy_level=accuracy,**attrs),
                 helper.make_node('MatMulNBits',['a','q','s','z'],['static'],domain='com.microsoft',accuracy_level=0,**attrs),
                 helper.make_node('MatMul',['a','w'],['reference']),
                 helper.make_node('Identity',['reference'],['source'])]
        graph = helper.make_graph(nodes,'fp32-q4-kernel',
            [helper.make_tensor_value_info('a',TensorProto.FLOAT,[1,14,attrs['K']])],
            [helper.make_tensor_value_info(name,TensorProto.FLOAT,[1,14,attrs['N']]) for name in ['dynamic','static','reference','source']],tensors)
        probe = helper.make_model(graph,opset_imports=[helper.make_opsetid('',17),helper.make_opsetid('com.microsoft',1)],ir_version=8)
        path = a.output/f'accuracy{accuracy}.onnx'
        onnx.save_model(probe,path)
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        so.enable_cpu_mem_arena = False
        so.enable_mem_pattern = False
        so.add_session_config_entry('session.disable_prepacking','0' if a.prepack else '1')
        session = ort.InferenceSession(str(path),so,providers=['CPUExecutionProvider'])
        x = np.sin(np.arange(14*attrs['K'],dtype=np.float32)*np.float32(.037)).reshape(1,14,attrs['K'])
        started = time.perf_counter()
        dynamic,static,reference,source = session.run(None,{'a':x})
        elapsed = time.perf_counter()-started
        rel = lambda u,v:float(np.linalg.norm(u-v)/np.linalg.norm(v))
        result['arms'].append({'accuracy_level':accuracy,'probe':str(path),
            'dynamic_vs_static_relative_rms':rel(dynamic,static),
            'dynamic_vs_dequantized_reference_rms':rel(dynamic,reference),
            'runtime_s_including_references':elapsed})
    (a.output/'python-report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
