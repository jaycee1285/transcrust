"""VoxNexus-ASR-en-24M-v1 (offline-int8 ONNX, k2 zipformer2 transducer) over a folder of WAVs.

  nix develop path:$PWD -c .venv/bin/python -I voxnexus_bench.py --model <dir> --out <dir> [--greedy] a.wav b.wav ...

Card settings: modified beam search, 4 active paths, blank penalty 0. Writes <stem>.txt (raw) and
timings.tsv (stem, audio s, decode s). The model dir holds encoder/decoder/joiner.onnx + tokens.txt.
"""
import argparse
import time
from pathlib import Path

import numpy as np
import sherpa_onnx
import soundfile


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--greedy", action="store_true")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("wavs", nargs="+", type=Path)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    m = a.model
    t0 = time.time()
    rec = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(m / "encoder.onnx"), decoder=str(m / "decoder.onnx"), joiner=str(m / "joiner.onnx"),
        tokens=str(m / "tokens.txt"), num_threads=a.threads, sample_rate=16000, feature_dim=80,
        decoding_method="greedy_search" if a.greedy else "modified_beam_search", max_active_paths=4,
        blank_penalty=0.0)
    print(f"load {time.time() - t0:.2f}s")
    rows = []
    for w in a.wavs:
        audio, rate = soundfile.read(str(w), dtype="float32", always_2d=True)
        audio = audio.mean(axis=1)
        # Whole files can run minutes; cut at 30 s like the other small engines' segmenters,
        # on the quietest 100 ms within the last 5 s of each window.
        win, out, start = 30 * rate, [], 0
        t = time.time()
        while start < len(audio):
            end = min(start + win, len(audio))
            if end < len(audio):
                look = audio[end - 5 * rate:end]
                hop = rate // 10
                e = [np.sum(look[i:i + hop] ** 2) for i in range(0, len(look) - hop, hop)]
                end = end - 5 * rate + int(np.argmin(e)) * hop + hop // 2
            s = rec.create_stream()
            s.accept_waveform(rate, audio[start:end])
            rec.decode_stream(s)
            out.append(s.result.text.strip())
            start = end
        dt = time.time() - t
        text = " ".join(x for x in out if x)
        (a.out / (w.stem + ".txt")).write_text(text + "\n")
        rows.append(f"{w.stem}\t{len(audio) / rate:.1f}\t{dt:.2f}")
        print(f"{w.stem}: {len(audio) / rate:.1f}s audio, {dt:.2f}s, RTF {dt / (len(audio) / rate):.3f}")
    (a.out / "timings.tsv").write_text("\n".join(rows) + "\n")


if __name__ == "__main__":
    main()
