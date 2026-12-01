"""Check exact encoder/cache parity and the compact table's overflow guard."""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort


def session(path):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    start = time.perf_counter()
    result = ort.InferenceSession(str(path / "encoder_model.onnx"), options,
                                  providers=["CPUExecutionProvider"])
    return result, time.perf_counter() - start


def empty_cache():
    return {
        "cache_last_channel": np.zeros((1, 24, 70, 1024), np.float32),
        "cache_last_time": np.zeros((1, 24, 1024, 8), np.float32),
        "cache_last_channel_len": np.zeros(1, np.int64),
    }


def verify(src, candidate):
    original, original_load = session(src)
    compact, compact_load = session(candidate)
    names = [o.name for o in original.get_outputs()]
    assert names == [o.name for o in compact.get_outputs()]
    caches = [empty_cache(), empty_cache()]
    rng = np.random.default_rng(20261129)
    rows = []
    # Full 1120/560 ms inputs include the nine frontend context frames.
    # Recurrent 1120 ms runs fill the 70-frame cache, then exercise final tails.
    widths = [121] * 7 + [65] * 11 + [10, 17, 64, 120, 121]
    for index, width in enumerate(widths):
        if index in (7, 18):
            caches = [empty_cache(), empty_cache()]
        mel = rng.standard_normal((1, 128, width), dtype=np.float32)
        if index == 0:
            mel.fill(0)
        outputs, timings = [], []
        # Alternate order to keep clock/cache bias visible in the report.
        order = [0, 1] if index % 2 == 0 else [1, 0]
        runs = {}
        for which in order:
            feed = {"audio_signal": mel, "length": np.array([width], np.int64),
                    **caches[which]}
            start = time.perf_counter()
            values = (original, compact)[which].run(None, feed)
            runs[which] = (values, time.perf_counter() - start)
        for which in (0, 1):
            values, elapsed = runs[which]
            outputs.append(dict(zip(names, values)))
            timings.append(elapsed)
        for name in names:
            a, b = outputs[0][name], outputs[1][name]
            assert a.shape == b.shape and a.dtype == b.dtype
            assert a.tobytes() == b.tobytes(), (index, width, name,
                                              np.max(np.abs(a.astype(float) - b.astype(float))))
        for which in (0, 1):
            for key in caches[which]:
                expected = key + "_next"
                if key == "cache_last_channel_len":
                    expected = "cache_last_channel_next_len"
                caches[which][key] = outputs[which][expected]
        rows.append({"mel_frames": width, "source_s": timings[0], "compact_s": timings[1],
                     "outputs_bit_identical": True,
                     "channel_cache_len": int(caches[0]["cache_last_channel_len"][0])})

    # 128 mel frames subsample to 15 current frames, exceeding the retained 14.
    # The independent bounds-check Gather must reject it; Slice alone clips.
    overflow_rejected = False
    try:
        compact.run(None, {"audio_signal": np.zeros((1, 128, 128), np.float32),
                           "length": np.array([128], np.int64), **empty_cache()})
    except ort.capi.onnxruntime_pybind11_state.InvalidArgument as error:
        if "indices element out of data bounds" not in str(error):
            raise
        overflow_rejected = True
    assert overflow_rejected, "oversized compact request unexpectedly succeeded"
    report = {"source": str(src), "candidate": str(candidate),
              "threads": 4, "load_s": {"source": original_load, "compact": compact_load},
              "cases": rows, "overflow_128_mel_frames_rejected": overflow_rejected,
              "scope": "exact encoder and recurrent cache parity; no phone speed claim"}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    verify(args.src, args.candidate)
