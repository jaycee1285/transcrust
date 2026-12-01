"""Compare synthetic encoder outputs from the reference and query-blocked C libs.

Usage: python3 phonon_attention_parity.py MODEL_DIR REFERENCE_SO CANDIDATE_SO
The two libraries are built from the pinned C engine, with the same decoder
and subsampler patches. Only the candidate has the attention allocation patch.
This is a numeric parity check, not an ASR process memory measurement.
"""
import array
import ctypes as C
import os
import sys


def library(path):
    lib = C.CDLL(path)
    lib.p2_engine_open.argtypes = [C.c_char_p]
    lib.p2_engine_open.restype = C.c_void_p
    lib.p2_engine_model.argtypes = [C.c_void_p]
    lib.p2_engine_model.restype = C.c_void_p
    lib.p2_engine_close.argtypes = [C.c_void_p]
    lib.p2_encoder.argtypes = [C.c_void_p, C.POINTER(C.c_float), C.c_int,
                              C.POINTER(C.POINTER(C.c_float)), C.POINTER(C.c_int)]
    lib.p2_encoder.restype = C.c_int
    C.c_int.in_dll(lib, "p2_verbose").value = 0
    return lib


def encode(lib, model, samples, frames):
    output, rows = C.POINTER(C.c_float)(), C.c_int()
    if lib.p2_encoder(model, samples, frames, C.byref(output), C.byref(rows)):
        raise RuntimeError("encoder failed")
    try:
        # The public encoder returns [rows, P2_JOINT_DIM=640].
        return rows.value, C.string_at(output, rows.value * 640 * 4)
    finally:
        libc.free(output)


if len(sys.argv) != 4:
    raise SystemExit(__doc__)
os.environ.update(P2_THREADS="4", P2_PACKED_DECODER="1", P2_SUBSAMPLE_BLOCK="16",
                  P2_CACHE_CODES="0")
libc = C.CDLL(None)
libc.free.argtypes = [C.c_void_p]
reference, candidate = library(sys.argv[2]), library(sys.argv[3])
handles = [reference.p2_engine_open(os.fsencode(sys.argv[1])),
           candidate.p2_engine_open(os.fsencode(sys.argv[1]))]
if not all(handles):
    raise RuntimeError("failed to open both models")
models = [lib.p2_engine_model(handle) for lib, handle in zip((reference, candidate), handles)]
state, checks = 2463534242, 0
try:
    for frames in (7, 9, 127, 255, 257, 511, 513, 1025, 3001, 5001):
        values = array.array("f")
        for _ in range(frames * 128):
            state ^= (state << 13) & 0xffffffff
            state ^= state >> 17
            state ^= (state << 5) & 0xffffffff
            values.append((state % 8193 - 4096) / 2048)
        samples = (C.c_float * len(values)).from_buffer(values)
        expected_rows, expected = encode(reference, models[0], samples, frames)
        blocks = (1, 31, 32, 64, 128, 0) if frames <= 513 else (31, 64, 128, 0)
        for block in blocks:
            os.environ["P2_ATTENTION_QUERY_BLOCK"] = str(block)
            rows, actual = encode(candidate, models[1], samples, frames)
            if rows != expected_rows or actual != expected:
                raise AssertionError(f"encoder mismatch: frames={frames}, block={block}, rows={rows}")
            checks += 1
            print(f"mel_frames={frames} rows={rows} query_block={block}: bit-identical", flush=True)
    # Auto mode chunks encoder sequences beyond 500 rows. Also check the
    # full 626-query attention matrix, keeping every key/value in one pass.
    os.environ["P2_CHUNK"] = "0"
    expected_rows, expected = encode(reference, models[0], samples, frames)
    for block in (31, 64, 128):
        os.environ["P2_ATTENTION_QUERY_BLOCK"] = str(block)
        rows, actual = encode(candidate, models[1], samples, frames)
        if rows != expected_rows or actual != expected:
            raise AssertionError(f"full attention mismatch: frames={frames}, block={block}")
        checks += 1
        print(f"full_attention mel_frames={frames} rows={rows} query_block={block}: bit-identical", flush=True)
    print(f"{checks} complete synthetic encoder comparisons bit-identical")
finally:
    for lib, handle in zip((reference, candidate), handles):
        lib.p2_engine_close(handle)
