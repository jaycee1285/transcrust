"""Time the pinned Phonon C engine with an external converted model bundle.

Uses upstream's ctypes binding unchanged; reports the actual selected GEMM mode
so an x86 fallback cannot be mistaken for ARM int8w execution.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import resource
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="pinned phonon-2-c checkout")
    parser.add_argument("library", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("wav", nargs="+", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--gemm", choices=("exact", "int8", "int8w"), default="exact")
    parser.add_argument("--pad-start", type=float, default=0.0)
    parser.add_argument("--no-segment", action="store_true")
    parser.add_argument("--resampler", choices=("c", "soxr"), default="c")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    if args.output.resolve().is_relative_to(repo):
        parser.error("speech results must be outside the repository")
    os.environ.update(P2_THREADS=str(args.threads), P2_GEMM=args.gemm, P2_CACHE_CODES="0",
                      PHONON2_LIB=str(args.library))
    if args.no_segment:
        os.environ.update(P2_SEGMENT="0", P2_REDECODE="0")
    import numpy as np
    import soundfile as sf
    sys.path.insert(0, str(args.source / "python"))
    import phonon2
    start = time.perf_counter()
    engine = phonon2.Engine(args.model, cache_codes=False)
    library = phonon2.load_library()
    library.p2_gemm_mode.restype = ctypes.c_char_p
    report = {"model": str(args.model), "threads": args.threads, "gemm_requested": args.gemm,
              "gemm_actual": library.p2_gemm_mode().decode(), "cache_codes": False,
              "pad_start_s": args.pad_start, "resampler": args.resampler,
              "segment_and_redecode_disabled": args.no_segment,
              "load_s": time.perf_counter() - start,
              "peak_rss_after_load_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              "runs": []}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print("loaded", round(report["load_s"], 3), report["gemm_actual"], flush=True)
    for path in args.wav:
        wave, rate = sf.read(path, dtype="float32", always_2d=True)
        wave = wave.mean(1)
        if rate != 16000:
            if args.resampler == "soxr":
                import soxr
                wave = soxr.resample(wave, rate, 16000)
            else:
                wave = phonon2.resample(wave, rate, 16000)
        if args.pad_start:
            wave = np.concatenate([np.zeros(int(args.pad_start * 16000), np.float32), wave])
        for repeat in range(args.repeats):
            start = time.perf_counter()
            result = engine.transcribe(wave, rate=16000)
            row = {"wav": str(path), "repeat": repeat, "text": result.text,
                   "decode_s": time.perf_counter() - start, "audio_s": sf.info(path).duration,
                   "mel_s": result.t_mel, "encoder_s": result.t_encoder, "decoder_s": result.t_decoder,
                   "tokens": [token.id for token in result.tokens],
                   "segments": len(result.segments)}
            report["runs"].append(row)
            report["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            args.output.write_text(json.dumps(report, indent=2) + "\n")
            print(path.name, repeat, round(row["decode_s"], 3), flush=True)
    engine.close()


if __name__ == "__main__":
    main()
