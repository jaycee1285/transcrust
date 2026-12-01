"""Pinned RE-USE CPU ONNX trial, using the published 16 kHz spectral contract.

Not wired into dictation. Writes audio and timings outside the repository.
"""
import argparse
import hashlib
import json
from pathlib import Path
import resource
import time

import numpy as np
import onnxruntime as ort
import soundfile as sf
import torch


def enhance(session, audio):
    wave = torch.from_numpy(audio)
    window = torch.hann_window(640)
    spectrum = torch.stft(wave, n_fft=640, hop_length=80, window=window,
                          center=True, pad_mode="reflect", return_complex=True)
    magnitude = torch.log1p(spectrum.abs()).numpy()[None]
    phase = spectrum.angle().numpy()[None]
    start = time.perf_counter()
    mag, pha = session.run(None, {"magnitude": magnitude, "phase": phase})
    inference_s = time.perf_counter() - start
    # Published port blanks frames with >50% nonpositive magnitude predictions.
    blank = (mag <= 0).mean(axis=1, keepdims=True) > .5
    linear = np.expm1(np.maximum(0, mag))
    linear = np.where(blank, 0, linear)
    enhanced = torch.from_numpy((linear * np.exp(1j * pha))[0])
    result = torch.istft(enhanced, n_fft=640, hop_length=80, window=window,
                          center=True, length=len(audio)).numpy()
    identity = torch.istft(spectrum, n_fft=640, hop_length=80, window=window,
                           center=True, length=len(audio)).numpy()
    return result, inference_s, float(np.max(np.abs(identity - audio)))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    p.add_argument("wav", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--seconds", type=float, default=3)
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args()
    if a.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error("private audio must stay outside repo")
    expected = "72c17f2519fab313876c0cb46cd3c7c92d5e52ba81d1e5de9d2a31b8aca39351"
    with a.model.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            p.error("unexpected RE-USE export")
    torch.set_num_threads(a.threads)
    audio, rate = sf.read(a.wav, dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)[:int(rate * a.seconds)]
    if rate != 16000:
        import soxr
        audio = soxr.resample(audio, rate, 16000)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = a.threads
    opts.inter_op_num_threads = 1
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    start = time.perf_counter()
    session = ort.InferenceSession(str(a.model), sess_options=opts,
                                   providers=["CPUExecutionProvider"])
    report = {"load_s": time.perf_counter() - start, "threads": a.threads,
              "audio_s": len(audio) / 16000, "runs": []}
    a.output.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261129)
    noise = rng.standard_normal(len(audio)).astype(np.float32)
    noise *= np.sqrt(np.mean(audio**2) / (10 * np.mean(noise**2)))
    for condition, wave in [("clean", audio), ("noise10db", audio + noise)]:
        sf.write(a.output / f"{condition}.wav", wave, 16000, subtype="FLOAT")
        for repeat in range(2):
            start = time.perf_counter()
            result, infer_s, identity_error = enhance(session, wave)
            row = {"condition": condition, "repeat": repeat, "inference_s": infer_s,
                   "total_s": time.perf_counter() - start,
                   "identity_max_error": identity_error,
                   "output_finite": bool(np.isfinite(result).all()),
                   "rms_in": float(np.sqrt(np.mean(wave**2))),
                   "rms_out": float(np.sqrt(np.mean(result**2)))}
            report["runs"].append(row)
            sf.write(a.output / f"{condition}-enhanced.wav", result, 16000, subtype="FLOAT")
            report["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            (a.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
