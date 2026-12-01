"""Standard-ONNX Q3 storage expanded to Q4 immediately before MatMulNBits.

This packs already-quantized codes; it does not quantize floating weights.
Q3 code q with symmetric zero 4 becomes Q4 code q+4 with default zero 8,
so the represented floating weight is unchanged. Register each packed tensor
as both initializer and graph input: its default remains usable without feeds,
but optimizers must preserve runtime unpacking because callers may override it.
Requires opset >=18 and ORT's CPU MatMulNBits implementation (tested 1.24.3).
"""
import numpy as np
from onnx import TensorProto, helper, numpy_helper


def pack_q3_codes(codes):
    """[N, blocks, block_size] uint8 codes 0..7 -> [..., block_size/8, 3]."""
    codes = np.asarray(codes)
    if codes.ndim != 3 or codes.shape[-1] % 8 or codes.dtype != np.uint8:
        raise ValueError("expected uint8 [N, blocks, block_size divisible by 8]")
    if np.any(codes > 7):
        raise ValueError("Q3 codes must be in 0..7")
    groups = codes.reshape(*codes.shape[:-1], -1, 8).astype(np.uint32)
    word = np.bitwise_or.reduce(groups << (np.arange(8, dtype=np.uint32) * 3), axis=-1)
    return ((word[..., None] >> np.array([0, 8, 16], np.uint32)) & 255).astype(np.uint8)


def append_q3_unpack(graph, packed, prefix):
    """Append tensors/nodes; return dynamic Q4 B name [N, blocks, block_size/2].

    packed is pack_q3_codes()'s result. Its initializer is deliberately also an
    overridable graph input. Do not remove that input or constant-fold this path.
    No graph input feeds are needed when using the initializer's default value.
    """
    packed = np.asarray(packed)
    if packed.dtype != np.uint8 or packed.ndim != 4 or packed.shape[-1] != 3:
        raise ValueError("expected packed uint8 [N, blocks, groups_of_8, 3]")
    def const(suffix, value):
        name = prefix + suffix
        graph.initializer.append(numpy_helper.from_array(np.asarray(value), name))
        return name

    source = const("_q3", packed)
    if any(v.name == source for v in graph.input):
        raise ValueError("duplicate graph input " + source)
    graph.input.append(helper.make_tensor_value_info(source, TensorProto.UINT8, list(packed.shape)))
    def node(op, inputs, suffix, **attrs):
        name = prefix + suffix
        graph.node.append(helper.make_node(op, inputs, [name], name=name, **attrs))
        return name
    cast = node("Cast", [source], "_u32", to=TensorProto.UINT32)
    parts = [node("Gather", [cast, const("_index"+str(i), np.array([i], np.int64))],
                  "_byte"+str(i), axis=3) for i in range(3)]
    b1 = node("BitShift", [parts[1], const("_shift8", np.array(8, np.uint32))], "_b1", direction="LEFT")
    b2 = node("BitShift", [parts[2], const("_shift16", np.array(16, np.uint32))], "_b2", direction="LEFT")
    word = node("BitwiseOr", [node("BitwiseOr", [parts[0], b1], "_word01"), b2], "_word")
    pairs = node("BitShift", [word, const("_pairshifts", np.array([0, 6, 12, 18], np.uint32))],
                 "_pairs32", direction="RIGHT")
    pairs = node("Cast", [pairs], "_pairs", to=TensorProto.UINT8)
    mask = const("_mask7", np.array(7, np.uint8))
    offset = const("_offset4", np.array(4, np.uint8))
    low = node("Add", [node("BitwiseAnd", [pairs, mask], "_low3"), offset], "_low4")
    hi3 = node("BitShift", [pairs, const("_shift3", np.array(3, np.uint8))], "_hi3", direction="RIGHT")
    hi4 = node("Add", [node("BitwiseAnd", [hi3, mask], "_hi3masked"), offset], "_hi4")
    hi = node("BitShift", [hi4, const("_shift4", np.array(4, np.uint8))], "_hi", direction="LEFT")
    q4 = node("BitwiseOr", [low, hi], "_q4flat")
    shape = const("_q4shape", np.array([packed.shape[0], packed.shape[1], packed.shape[2]*4], np.int64))
    return node("Reshape", [q4, shape], "_q4")


def append_q3_unpack_u8(graph, packed, prefix, activation_name=None):
    """Same API/values as append_q3_unpack, with exclusively UINT8 temporaries.

    Form four 6-bit pairs from three bytes. Truncated bits 6..7 are harmless:
    the final low/high 3-bit masks discard them. This avoids a full UINT32
    packed-weight copy and its larger Gather/shift intermediates. With a
    nonempty activation_name, unpacking also depends on the actual activation
    data. This prevents early expansion of future layers' weights. The gathered
    scalar is cast to a byte and XORed with itself, giving exactly zero even
    for negative/nonfinite activations; OR with that zero leaves every code
    unchanged. Keep the overridable initializer barrier as well.
    """
    packed = np.asarray(packed)
    if packed.dtype != np.uint8 or packed.ndim != 4 or packed.shape[-1] != 3:
        raise ValueError("expected packed uint8 [N, blocks, groups_of_8, 3]")
    def const(suffix, value):
        name = prefix + suffix
        graph.initializer.append(numpy_helper.from_array(np.asarray(value), name))
        return name
    source = const("_q3", packed)
    if any(v.name == source for v in graph.input):
        raise ValueError("duplicate graph input " + source)
    graph.input.append(helper.make_tensor_value_info(source, TensorProto.UINT8, list(packed.shape)))
    def node(op, inputs, suffix, **attrs):
        name = prefix + suffix
        graph.node.append(helper.make_node(op, inputs, [name], name=name, **attrs))
        return name
    if activation_name is not None:
        flat = node("Reshape", [activation_name,const("_activation_shape",np.array([-1],np.int64))], "_activation_flat")
        first = node("Gather", [flat,const("_activation_index",np.array(0,np.int64))], "_activation_first",axis=0)
        byte = node("Cast", [first], "_activation_byte",to=TensorProto.UINT8)
        zero = node("BitwiseXor", [byte,byte], "_activation_zero")
        source = node("BitwiseOr", [source,zero], "_activation_ready_q3")
    shifts = {i:const("_shift"+str(i), np.array(i,np.uint8)) for i in [2,3,4,6]}
    def shift(value, bits, direction, suffix):
        return node("BitShift", [value, shifts[bits]], suffix, direction=direction)
    b0,b1,b2 = [node("Gather", [source, const("_index"+str(i), np.array([i],np.int64))],
                     "_byte"+str(i), axis=3) for i in range(3)]
    p1 = node("BitwiseOr", [shift(b0,6,"RIGHT","_b0right6"),shift(b1,2,"LEFT","_b1left2")], "_pair1")
    p2 = node("BitwiseOr", [shift(b1,4,"RIGHT","_b1right4"),shift(b2,4,"LEFT","_b2left4")], "_pair2")
    p3 = shift(b2,2,"RIGHT","_pair3")
    pairs = node("Concat", [b0,p1,p2,p3], "_pairs", axis=3)
    mask = const("_mask7", np.array(7,np.uint8))
    offset = const("_offset4", np.array(4,np.uint8))
    low = node("Add", [node("BitwiseAnd", [pairs,mask], "_low3"),offset], "_low4")
    high3 = shift(pairs,3,"RIGHT","_hi3")
    high4 = node("Add", [node("BitwiseAnd", [high3,mask], "_hi3masked"),offset], "_hi4")
    high = shift(high4,4,"LEFT","_hi")
    q4 = node("BitwiseOr", [low,high], "_q4flat")
    shape = const("_q4shape", np.array([packed.shape[0],packed.shape[1],packed.shape[2]*4],np.int64))
    return node("Reshape", [q4,shape], "_q4")
