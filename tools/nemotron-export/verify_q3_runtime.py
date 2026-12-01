"""Synthetic Q3 runtime-unpack parity/optimizer probe; writes only under /tmp.

Run with tools/nemotron-export/.venv/bin/python PATH --output /tmp/q3-probe.
No speech or installed models are read. Optimized graph is a private artifact.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

import numpy as np
import onnx
import onnxruntime as ort
from onnx import helper, numpy_helper, TensorProto

from q3_runtime import append_q3_unpack, append_q3_unpack_u8, pack_q3_codes


def rss():
    fields = {}
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(('VmRSS:', 'VmHWM:', 'VmSwap:')):
            key, value, *_ = line.split()
            fields[key[:-1]] = int(value) * 1024
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--k', type=int, default=1024)
    parser.add_argument('--n', type=int, default=4096)
    parser.add_argument('--ops', type=int, default=1)
    parser.add_argument('--dtype', choices=['float32', 'float16'], default='float32')
    parser.add_argument('--unpack', choices=['u32', 'u8'], default='u8')
    parser.add_argument('--asymmetric', action='store_true')
    parser.add_argument('--activation-gate', action='store_true')
    args = parser.parse_args()
    if not args.output.resolve().is_relative_to(Path('/tmp')):
        parser.error('synthetic graph outputs must be under /tmp')
    if args.k % 128 or min(args.k, args.n, args.ops) <= 0:
        parser.error('K must be divisible by 128; dimensions and ops must be positive')
    if args.activation_gate and args.unpack != 'u8':
        parser.error('activation gate requires --unpack u8')
    args.output.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(30)
    n, k, block = args.n, args.k, 128
    dtype = np.float32 if args.dtype == 'float32' else np.float16
    tensor_type = TensorProto.FLOAT if dtype == np.float32 else TensorProto.FLOAT16
    codes = rng.integers(0, 8, size=(n, k//block, block), dtype=np.uint8)
    packed = pack_q3_codes(codes)
    q4codes = codes+4
    reference_q4 = q4codes[..., 0::2] | q4codes[..., 1::2] << 4
    scales = rng.uniform(.005, .08, size=(n, k//block)).astype(dtype)
    zeros = rng.integers(1,7,size=(n,k//block),dtype=np.uint8) if args.asymmetric else np.full((n,k//block),4,np.uint8)
    padded_zeros = np.full((n,(k//block+1)//2*2),8,np.uint8)
    padded_zeros[:,:k//block] = zeros+4
    packed_zeros = padded_zeros[:,0::2] | padded_zeros[:,1::2]<<4
    graph = helper.make_graph([], 'q3-runtime',
        [helper.make_tensor_value_info('a', tensor_type, ['batch', k])],
        [helper.make_tensor_value_info('y'+str(i), tensor_type, ['batch', n]) for i in range(args.ops)] +
        [helper.make_tensor_value_info('reference', tensor_type, ['batch', n])],
        [numpy_helper.from_array(scales, 'scales'), numpy_helper.from_array(reference_q4, 'reference_q4')])
    graph.initializer.append(numpy_helper.from_array(packed_zeros,'zeros'))
    extra_inputs = ['zeros'] if args.asymmetric else []
    for i in range(args.ops):
        unpack = append_q3_unpack if args.unpack == 'u32' else append_q3_unpack_u8
        kwargs = {'activation_name':'a'} if args.activation_gate else {}
        q4 = unpack(graph, packed, 'op'+str(i),**kwargs)
        graph.node.append(helper.make_node('MatMulNBits', ['a', q4, 'scales']+extra_inputs, ['y'+str(i)],
            name='op'+str(i)+'_matmul', domain='com.microsoft', K=k, N=n, bits=4, block_size=128))
    graph.node.append(helper.make_node('MatMulNBits', ['a', 'reference_q4', 'scales']+extra_inputs, ['reference'],
        name='reference_matmul', domain='com.microsoft', K=k, N=n, bits=4, block_size=128))
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 18),
        helper.make_opsetid('com.microsoft', 1)], ir_version=10)
    onnx.checker.check_model(model)
    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_cpu_mem_arena = False
    so.enable_mem_pattern = False
    so.add_session_config_entry('session.disable_prepacking', '1')
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.optimized_model_filepath = str(args.output/'optimized.onnx')
    so.enable_profiling = True
    so.profile_file_prefix = str(args.output/'profile')
    before = rss()
    session = ort.InferenceSession(model.SerializeToString(), so, providers=['CPUExecutionProvider'])
    loaded = rss()
    a = rng.normal(size=(3, k)).astype(dtype)
    started = time.perf_counter()
    outputs = session.run(None, {'a': a})
    elapsed = time.perf_counter()-started
    first_run_memory = rss()
    for output in outputs[:-1]:
        np.testing.assert_array_equal(output, outputs[-1])
    for batch in [1,14]:
        other = session.run(None, {'a':rng.normal(size=(batch,k)).astype(dtype)})
        for output in other[:-1]:
            np.testing.assert_array_equal(output, other[-1])
    weight = ((codes.astype(np.float32)-zeros[...,None])*scales.astype(np.float32)[..., None]).reshape(n, k).T
    expected = a.astype(np.float32) @ weight
    rel = float(np.linalg.norm(outputs[0].astype(np.float32)-expected)/np.linalg.norm(expected))
    tolerance = 1e-5 if dtype == np.float32 else 0.001
    assert rel < tolerance, rel
    # All-zero Q3 codes represent -4*scale. This feed must change runtime B.
    override = session.run(['y0'], {'a':a, 'op0_q3':pack_q3_codes(np.zeros_like(codes))})[0]
    override_weight = (-zeros.astype(np.float32)[...,None]*scales[...,None]*np.ones_like(codes,dtype=np.float32)).reshape(n,k).T
    override_ref = a.astype(np.float32)@override_weight
    override_rel = float(np.linalg.norm(override.astype(np.float32)-override_ref)/np.linalg.norm(override_ref))
    assert override_rel < tolerance and not np.array_equal(override, outputs[0])
    profile_path = session.end_profiling()
    profile = json.loads(Path(profile_path).read_text())
    first_run = next(x for x in profile if x['name'] == 'model_run')
    order = [x['name'].removesuffix('_kernel_time') for x in profile if x.get('cat') == 'Node'
             and first_run['ts'] <= x['ts'] < first_run['ts']+first_run['dur']]
    # ORT's sequential executor consumes each unpack before starting the next.
    # Verify this rather than presuming graph declaration order controls it.
    begin_suffix = '_u32' if args.unpack == 'u32' else '_byte2/GatherSliceToSplitFusion'
    events = [name for name in order if name.endswith((begin_suffix, '_matmul')) and name != 'reference_matmul']
    assert len(events) == 2*args.ops, events
    for begin, end in zip(events[::2], events[1::2], strict=True):
        assert begin.removesuffix(begin_suffix) == end.removesuffix('_matmul'), events
    optimized = onnx.load(args.output/'optimized.onnx')
    initializers = {x.name:x for x in optimized.graph.initializer}
    ops = Counter(x.op_type for x in optimized.graph.node)
    for i in range(args.ops):
        assert 'op'+str(i)+'_q3' in initializers
        assert 'op'+str(i)+'_q4' not in initializers
        if args.activation_gate:
            zero = next(x for x in optimized.graph.node if x.name == 'op'+str(i)+'_activation_zero')
            assert zero.op_type == 'BitwiseXor' and zero.input[0] == zero.input[1]
            barrier = next(x for x in optimized.graph.node if x.name == 'op'+str(i)+'_activation_ready_q3')
            assert zero.output[0] in barrier.input and barrier.op_type == 'BitwiseOr'
    assert ops['BitShift'] >= args.ops * 5, ops
    after = rss()
    report = {'ort':ort.__version__, 'opset':18, 'ir_version':10,
        'shape':[k,n], 'dtype':args.dtype, 'unpack':args.unpack,'ops':args.ops,
        'asymmetric':args.asymmetric,'activation_gate':args.activation_gate,'q3_bytes_per_op':packed.nbytes,
        'q4_bytes_per_op':reference_q4.nbytes, 'all_optimization_enabled':True,
        'prepacking':False,'cpu_arena':False,'memory_pattern':False,
        'overridable_initializers':[v.name for v in session.get_overridable_initializers()],
        'optimized_nodes':dict(ops),
        'profile':profile_path,
        'first_run_unpack_matmul_order':events,
        'optimized_initializer_bytes':sum(len(x.raw_data) for x in initializers.values()),
        'bitwise_equal_to_static_q4':True,'relative_rms_float_reference':rel,
        'bitwise_verified_batch_sizes':[1,3,14],
        'override_relative_rms':override_rel,'runtime_s':elapsed,
        'before_session':before,'after_session':loaded,'after_first_run':first_run_memory,
        'after_numpy_reference_and_override':after,
        'scope':'synthetic Python process, not native ASR memory acceptance'}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
