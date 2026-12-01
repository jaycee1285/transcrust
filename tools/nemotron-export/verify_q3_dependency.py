"""Synthetic chained-Q3 scheduling proof and activation barrier invariants.

Compares ungated/gated Q3 graphs with static Q4 using asymmetric zero points,
and verifies that optimized runtime dependencies prevent future-weight expansion.
No installed models or speech. Outputs must be under /tmp.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import helper, numpy_helper, TensorProto

from q3_runtime import append_q3_unpack_u8, pack_q3_codes


def options(output, label):
    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_cpu_mem_arena = False
    so.enable_mem_pattern = False
    so.add_session_config_entry('session.disable_prepacking','1')
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.optimized_model_filepath = str(output/(label+'-optimized.onnx'))
    so.enable_profiling = True
    so.profile_file_prefix = str(output/label)
    return so


def chained_graph(k, depth, dtype, gated):
    rng = np.random.default_rng(31)
    typ = TensorProto.FLOAT16 if dtype == np.float16 else TensorProto.FLOAT
    graph = helper.make_graph([], 'q3-chain',
        [helper.make_tensor_value_info('a',typ,['batch',k])],
        [helper.make_tensor_value_info(name,typ,['batch',k]) for name in ['dynamic','reference']])
    activation, reference = 'a','a'
    for i in range(depth):
        prefix = 'op'+str(i)
        codes = rng.integers(0,8,size=(k,k//128,128),dtype=np.uint8)
        scales = rng.uniform(.01,.03,size=(k,k//128)).astype(dtype)
        zeros = rng.integers(1,7,size=scales.shape,dtype=np.uint8)+4
        padded = np.full((k,(k//128+1)//2*2),8,np.uint8)
        padded[:,:k//128] = zeros
        q4 = codes+4
        values = [scales,padded[:,0::2]|padded[:,1::2]<<4,q4[...,0::2]|q4[...,1::2]<<4]
        names = [prefix+s for s in ['_scales','_zeros','_static']]
        graph.initializer.extend(numpy_helper.from_array(x,name) for x,name in zip(values,names,strict=True))
        b = append_q3_unpack_u8(graph,pack_q3_codes(codes),prefix,
                               activation_name=activation if gated else None)
        graph.node.append(helper.make_node('MatMulNBits',[activation,b]+names[:2],[prefix+'_product'],
            name=prefix+'_matmul',domain='com.microsoft',K=k,N=k,bits=4,block_size=128))
        graph.node.append(helper.make_node('MatMulNBits',[reference,names[2]]+names[:2],[prefix+'_refproduct'],
            name=prefix+'_refmatmul',domain='com.microsoft',K=k,N=k,bits=4,block_size=128))
        activation = 'dynamic' if i==depth-1 else prefix+'_activation'
        reference = 'reference' if i==depth-1 else prefix+'_refactivation'
        graph.node.extend([
            helper.make_node('Tanh',[prefix+'_product'],[activation],name=prefix+'_tanh'),
            helper.make_node('Tanh',[prefix+'_refproduct'],[reference],name=prefix+'_reftanh')])
    model = helper.make_model(graph,opset_imports=[helper.make_opsetid('',18),helper.make_opsetid('com.microsoft',1)],ir_version=10)
    onnx.checker.check_model(model)
    return model


def run_chain(output, k, depth, dtype, gated):
    label = ('gated' if gated else 'ungated')+('-half' if dtype==np.float16 else '-float')
    model = chained_graph(k,depth,dtype,gated)
    session = ort.InferenceSession(model.SerializeToString(),options(output,label),providers=['CPUExecutionProvider'])
    a = np.random.default_rng(32).normal(size=(3,k)).astype(dtype)
    bitwise = True
    maximum_rel_rms = 0.
    for batch in [1,3,14]:
        dynamic,reference = session.run(None,{'a':np.resize(a,(batch,k))})
        bitwise &= bool(np.array_equal(dynamic,reference))
        rel = float(np.linalg.norm(dynamic.astype(np.float32)-reference.astype(np.float32))/np.linalg.norm(reference.astype(np.float32)))
        maximum_rel_rms = max(maximum_rel_rms,rel)
        # ORT may propagate FP32 casts differently across the two FP16 chains.
        # Single-operator exact comparison lives in verify_q3_runtime.py.
        if dtype == np.float32:
            np.testing.assert_array_equal(dynamic,reference)
        else:
            assert rel < .003,rel
    profile_path = session.end_profiling()
    profile = json.loads(Path(profile_path).read_text())
    first = next(x for x in profile if x['name']=='model_run')
    order = [x['name'].removesuffix('_kernel_time') for x in profile if x.get('cat')=='Node'
             and first['ts']<=x['ts']<first['ts']+first['dur']]
    optimized = onnx.load(output/(label+'-optimized.onnx'))
    producers = {value:node for node in optimized.graph.node for value in node.output}
    ready,consume = {},{}
    for node in optimized.graph.node:
        if node.op_type=='MatMulNBits' and node.name.endswith('_matmul'):
            ready[producers[node.input[1]].name] = node.input[1]
            consume[node.name] = node.input[1]
            if gated:
                # Optimized B must still depend on this MatMul's actual A.
                queue,ancestors = [node.input[1]],set()
                while queue:
                    value = queue.pop()
                    if value in ancestors:
                        continue
                    ancestors.add(value)
                    if value in producers:
                        queue.extend(producers[value].input)
                prefix = node.name.removesuffix('_matmul')
                index = int(prefix.removeprefix('op'))
                original_activation = 'a' if index==0 else 'op'+str(index-1)+'_activation'
                assert original_activation in ancestors,node.name
                zero = next(n for n in optimized.graph.node if n.name==prefix+'_activation_zero')
                assert zero.op_type=='BitwiseXor' and zero.input[0]==zero.input[1]
    live,maximum,events = set(),0,[]
    for name in order:
        if name in ready:
            live.add(ready[name])
            maximum = max(maximum,len(live))
            events.append(['ready',ready[name],len(live)])
        if name in consume:
            assert consume[name] in live,(name,live)
            live.remove(consume[name])
            events.append(['consume',consume[name],len(live)])
    assert not live and len(events)==2*depth,(live,events)
    if gated:
        assert maximum==1,maximum
    return {'gated':gated,'dtype':str(np.dtype(dtype)),'shape':[k,k],'depth':depth,
        'bitwise_equal_static_q4':bitwise,'maximum_relative_rms_static_q4':maximum_rel_rms,
        'batches':[1,3,14],
        'maximum_expanded_q4_tensors_ready':maximum,'unconsumed_end':len(live),
        'optimized_nodes':dict(Counter(x.op_type for x in optimized.graph.node)),
        'activation_dependency_verified':gated,'events':events,'profile':profile_path}


def check_zero_invariant(output):
    codes = np.arange(128,dtype=np.uint8).reshape(1,1,128)%8
    graph = helper.make_graph([],'q3-zero-invariant',
        [helper.make_tensor_value_info('a',TensorProto.FLOAT16,[1])],[])
    b = append_q3_unpack_u8(graph,pack_q3_codes(codes),'op',activation_name='a')
    graph.output.extend([helper.make_tensor_value_info(b,TensorProto.UINT8,[1,1,64]),
        helper.make_tensor_value_info('op_activation_zero',TensorProto.UINT8,[])])
    model = helper.make_model(graph,opset_imports=[helper.make_opsetid('',18)],ir_version=10)
    session = ort.InferenceSession(model.SerializeToString(),options(output,'zero-invariant'),providers=['CPUExecutionProvider'])
    q4 = codes+4
    expected = q4[...,0::2]|q4[...,1::2]<<4
    values = [-np.inf,np.nan,np.inf,-65504.,-257.,-.5,0.,1.,255.,256.,65504.]
    for value in values:
        actual,zero = session.run(None,{'a':np.array([value],np.float16)})
        assert int(zero)==0,value
        np.testing.assert_array_equal(actual,expected)
    session.end_profiling()
    return {'nonfinite_and_extreme_activations_preserve_codes':True,'values_tested':len(values)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--k',type=int,default=384)
    parser.add_argument('--depth',type=int,default=8)
    args = parser.parse_args()
    if not args.output.resolve().is_relative_to(Path('/tmp')) or args.k<=0 or args.k%128 or args.depth<=0:
        parser.error('output must be under /tmp, K positive/divisible by128, depth positive')
    args.output.mkdir(parents=True,exist_ok=True)
    reports = [run_chain(args.output,args.k,args.depth,dtype,gated)
               for dtype in [np.float32,np.float16] for gated in [False,True]]
    report = {'ort':ort.__version__,'all_optimizations':True,'runs':reports,
              'barrier_invariants':check_zero_invariant(args.output)}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
