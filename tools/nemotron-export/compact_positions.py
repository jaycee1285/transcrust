"""Keep the exact relative-position rows used by streaming Nemotron.

The NeMo export embeds 9999 FP32 rows, although a 1120 ms chunk plus
70 cached encoder frames needs only 167. This changes neither quantization
nor retained values. A separate Gather bounds check rejects oversized requests
before Slice can silently clip the smaller table. The source is never modified.
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import onnx
from onnx import helper, numpy_helper


def compact(src: Path, dst: Path, max_encoded_frames: int = 14):
    if max_encoded_frames < 1:
        raise ValueError("max_encoded_frames must be positive")
    if dst.exists():
        raise ValueError(f"destination already exists: {dst}")
    model = onnx.load(src / "encoder_model.onnx", load_external_data=False)
    nodes = {n.name: n for n in model.graph.node}
    producers = {o: n for n in model.graph.node for o in n.output}
    position_slice = nodes["/pos_enc/Slice"]
    table_node = producers[position_slice.input[0]]
    table = numpy_helper.to_array(table_node.attribute[0].t)
    if table_node.op_type != "Constant" or table.shape != (1, 9999, 1024):
        raise ValueError("unrecognized NeMo relative-position table")
    cache_frames = int(numpy_helper.to_array(nodes["/Constant_10"].attribute[0].t))
    if cache_frames != 70:
        raise ValueError(f"unexpected channel-cache width: {cache_frames}")
    center_nodes = [nodes["/pos_enc/Constant"], nodes["/pos_enc/Constant_1"]]
    if any(int(numpy_helper.to_array(n.attribute[0].t)) != 5000 for n in center_nodes):
        raise ValueError("unrecognized relative-position center")
    radius = cache_frames + max_encoded_frames
    if radius > 5000:
        raise ValueError("requested position range exceeds the source table")
    kept = table[:, 5000 - radius:5000 + radius - 1, :].copy()
    table_node.attribute[0].t.CopyFrom(numpy_helper.from_array(kept))
    for node in center_nodes:
        node.attribute[0].t.CopyFrom(numpy_helper.from_array(np.array(radius, np.int64)))

    # Range + Gather alone is unsafe: ORT fuses that pair back into a clipping
    # Slice. Make the start depend on a distinct one-element bounds check:
    # Gather([0], max(total_frames - radius, 0)) is zero for valid inputs and
    # fails for every oversized input. Integer addition preserves the original
    # Slice indices exactly; no floating-point operation touches the table.
    start_unsqueeze = nodes["/pos_enc/Unsqueeze"]
    index = list(model.graph.node).index(start_unsqueeze)
    replacements = [
        helper.make_node("Constant", [], ["compact_positions_zero"], name="compact_positions/zero",
                         value=numpy_helper.from_array(np.array(0, np.int64))),
        helper.make_node("Constant", [], ["compact_positions_guard"], name="compact_positions/guard",
                         value=numpy_helper.from_array(np.array([0], np.int64))),
        helper.make_node("Sub", ["/Add_output_0", "/pos_enc/Constant_output_0"],
                         ["compact_positions_excess"], name="compact_positions/excess"),
        helper.make_node("Max", ["compact_positions_excess", "compact_positions_zero"],
                         ["compact_positions_guard_index"], name="compact_positions/guard_index"),
        helper.make_node("Gather", ["compact_positions_guard", "compact_positions_guard_index"],
                         ["compact_positions_checked_zero"], axis=0, name="compact_positions/check"),
        helper.make_node("Add", ["/pos_enc/Sub_output_0", "compact_positions_checked_zero"],
                         ["compact_positions_checked_start"], name="compact_positions/checked_start"),
    ]
    start_unsqueeze.input[0] = "compact_positions_checked_start"
    for offset, node in enumerate(replacements):
        model.graph.node.insert(index + offset, node)
    helper.set_model_props(model, {
        **{p.key: p.value for p in model.metadata_props},
        "transcrust.position_cache_frames": str(cache_frames),
        "transcrust.max_encoded_chunk_frames": str(max_encoded_frames),
        "transcrust.position_table": "exact centered crop; explicit Gather overflow guard",
    })
    dst.mkdir(parents=True)
    # Preserve original external-data offsets and bytes: rewriting the protobuf
    # never needs to load, requantize or repack the acoustic weights.
    for path in src.iterdir():
        if path.is_file() and path.name != "encoder_model.onnx":
            shutil.copy2(path, dst / path.name)
    onnx.save_model(model, dst / "encoder_model.onnx")
    onnx.checker.check_model(str(dst / "encoder_model.onnx"))
    report = {
        "source": str(src.resolve()),
        "source_graph_sha256": hashlib.sha256((src / "encoder_model.onnx").read_bytes()).hexdigest(),
        "source_graph_bytes": (src / "encoder_model.onnx").stat().st_size,
        "graph_bytes": (dst / "encoder_model.onnx").stat().st_size,
        "graph_sha256": hashlib.sha256((dst / "encoder_model.onnx").read_bytes()).hexdigest(),
        "table_shape": list(kept.shape),
        "max_encoded_chunk_frames": max_encoded_frames,
        "channel_cache_frames": cache_frames,
        "retained_values": f"bit-identical {table.dtype} source rows",
    }
    (dst / "COMPACT-POSITIONS.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True)
    parser.add_argument("--dst", type=Path, required=True)
    parser.add_argument("--max-encoded-frames", type=int, default=14,
                        help="post-subsampling current frames; 14 for the 1120 ms export")
    args = parser.parse_args()
    compact(args.src, args.dst, args.max_encoded_frames)
