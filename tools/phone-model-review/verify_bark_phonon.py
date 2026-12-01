"""Read every converted matrix back and compare exact trained Bark values."""
import argparse
import json
import mmap
from pathlib import Path

import numpy as np

from bark_to_phonon import Bark


def source_names(name):
    if name.startswith("layers."):
        name = "encoder." + name
        if ".self_attn.qkv_proj." in name:
            return [name.replace("qkv_proj", part) for part in ("q_proj", "k_proj", "v_proj")]
    elif name.startswith("subsampling."):
        name = "encoder." + name
    return [name]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("converted", type=Path)
    args = parser.parse_args()
    bark = Bark(args.source)
    entries = json.loads((args.converted / "weights.json").read_text())
    file = (args.converted / "weights.bin").open("rb")
    data = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)
    checked, source_matrices = 0, 0
    for name, entry in entries.items():
        kind = entry.get("dtype")
        names = source_names(name)
        if kind == "five_value":
            k, n = entry["shape"]
            sign_bytes = np.frombuffer(data, np.uint8, k * n // 4, entry["signs_offset"])
            signs = ((sign_bytes[:, None] >> np.array([0, 2, 4, 6], np.uint8)) & 3).reshape(k, n)
            flag_bytes = np.frombuffer(data, np.uint8, k * n // 8, entry["flags_offset"])
            flags = ((flag_bytes[:, None] >> np.arange(8, dtype=np.uint8)) & 1).reshape(k, n)
            low = np.frombuffer(data, "<f4", n, entry["lo_offset"])
            high = np.frombuffer(data, "<f4", n, entry["hi_offset"])
            actual = ((signs.astype(np.int8) - 1).astype(np.float32) * np.where(flags, high, low)).T
            expected = np.concatenate([bark.floats(source).reshape(bark.records[source][0]["shape"][0], -1)
                                       for source in names])
        elif kind == "int8":
            expected_q, expected_scale = bark.integers(names[0])
            transpose = name in ("subsampling.linear.weight", "encoder_projector.weight")
            expected = expected_q.T if transpose else expected_q
            actual = np.frombuffer(data, np.int8, expected.size, entry["offset"]).reshape(entry["shape"])
            actual_scale = np.frombuffer(data, "<f4", expected_scale.size, entry["scales_offset"])
            assert actual_scale.tobytes() == expected_scale.tobytes(), name + " scales"
        elif kind == "float32" and name.startswith("layers.") and ".feed_forward" in name and name.endswith(".weight"):
            expected = bark.floats(names[0]).T
            actual = np.frombuffer(data, "<f4", expected.size, entry["offset"]).reshape(entry["shape"])
        else:
            continue
        assert actual.shape == expected.shape and actual.tobytes() == expected.tobytes(), name
        checked += 1
        source_matrices += len(names)
        print("checked", name, flush=True)
    print(json.dumps({"converted_matrices_bit_identical": checked,
                      "source_matrices_bit_identical": source_matrices,
                      "includes": "all packed planes/levels, int8 codes/scales, four FP32 seven-symbol matrices"}), flush=True)


if __name__ == "__main__":
    main()
