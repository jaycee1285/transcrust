"""VoxNexus load/short-clip timing and hotword biasing probe (2026-12-13).

  nix develop path:$PWD -c .venv/bin/python -I voxnexus_probe.py --model <dir> --short a.wav ... \
      --bench-out <dir> [--hotwords "Chili,Flo,Mater,Todoroki" --score 2.0] bench1.wav ...

Load: three recognizers built in one process (first pays disk + ORT graph optimisation), at 1 and 4 threads.
Short: decode of the first 1/2/3 s of each --short WAV (command length).
Hotwords: names are split into tokens.txt pieces by longest match (no bpe.model ships), written one
per line, and passed with modified_beam_search; raw text per bench WAV goes to --bench-out.
"""
import argparse
import time
from pathlib import Path

import numpy as np
import sherpa_onnx
import soundfile


def make(m: Path, threads: int, hotwords: Path | None = None, score: float = 1.5):
    kw = dict(encoder=str(m / "encoder.onnx"), decoder=str(m / "decoder.onnx"), joiner=str(m / "joiner.onnx"),
              tokens=str(m / "tokens.txt"), num_threads=threads, sample_rate=16000, feature_dim=80,
              decoding_method="modified_beam_search", max_active_paths=4, blank_penalty=0.0)
    if hotwords:
        kw.update(hotwords_file=str(hotwords), hotwords_score=score)
    return sherpa_onnx.OfflineRecognizer.from_transducer(**kw)


def pieces(word: str, vocab: set[str]) -> list[str]:
    s, out, i = "▁" + word, [], 0
    while i < len(s):
        for j in range(len(s), i, -1):
            if s[i:j] in vocab:
                out.append(s[i:j])
                i = j
                break
        else:
            raise SystemExit(f"cannot split {word!r} at {s[i:]!r}")
    return out


def decode(rec, audio, rate=16000) -> str:
    s = rec.create_stream()
    s.accept_waveform(rate, audio)
    rec.decode_stream(s)
    return s.result.text.strip()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True, type=Path)
    p.add_argument("--short", nargs="*", type=Path, default=[])
    p.add_argument("--hotwords", default="")
    p.add_argument("--score", type=float, default=1.5)
    p.add_argument("--bench-out", type=Path)
    p.add_argument("bench", nargs="*", type=Path)
    a = p.parse_args()
    m = a.model

    for threads in (1, 4):
        times = []
        for _ in range(3):
            t = time.perf_counter()
            r = make(m, threads)
            times.append(time.perf_counter() - t)
        print(f"load x3, {threads} thread(s): " + ", ".join(f"{x:.2f}s" for x in times))

    rec = make(m, 4)
    decode(rec, np.zeros(16000, dtype=np.float32))  # first-run warmup
    for w in a.short:
        audio, rate = soundfile.read(str(w), dtype="float32")
        for secs in (1, 2, 3):
            clip = audio[: secs * rate]
            t = time.perf_counter()
            text = decode(rec, clip, rate)
            print(f"short {w.stem[:24]} {secs}s: {1000 * (time.perf_counter() - t):.0f} ms  {text!r}")

    if a.hotwords and a.bench_out:
        vocab = {line.split()[0] for line in (m / "tokens.txt").read_text().splitlines() if line.split()}
        a.bench_out.mkdir(parents=True, exist_ok=True)
        hw = a.bench_out / "hotwords.txt"
        lines = [" ".join(pieces(w.strip(), vocab)) for w in a.hotwords.split(",") if w.strip()]
        hw.write_text("\n".join(lines) + "\n")
        print("hotwords:", lines)
        rec = make(m, 4, hw, a.score)
        for w in a.bench:
            audio, rate = soundfile.read(str(w), dtype="float32", always_2d=True)
            audio = audio.mean(axis=1)
            out, start, win = [], 0, 30 * rate
            while start < len(audio):
                end = min(start + win, len(audio))
                out.append(decode(rec, audio[start:end], rate))
                start = end
            (a.bench_out / (w.stem + ".txt")).write_text(" ".join(x for x in out if x) + "\n")


if __name__ == "__main__":
    main()
