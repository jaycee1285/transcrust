"""Offline paired research runner. Output may contain private speech: use /tmp."""
import argparse
import faulthandler
import json
import os
from pathlib import Path
import resource
import time


def main():
    p = argparse.ArgumentParser()
    p.add_argument("backend", choices=["redux", "bark"])
    p.add_argument("model", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("wav", nargs="+", type=Path)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--repeats", type=int, default=2)
    a = p.parse_args()
    if a.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error("speech results must be outside the repository")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["OMP_NUM_THREADS"] = str(a.threads)
    import soundfile as sf
    faulthandler.dump_traceback_later(60, repeat=True)
    print("loading", a.backend, flush=True)
    start = time.perf_counter()
    if a.backend == "redux":
        import torch
        from kestrel.config import RuntimeConfig
        from kestrel.models.parakeet_tdt.runtime import ParakeetTdtRuntime
        # The SDK engine's asynchronous startup stalled before loading weights
        # on this host. Invoke the same model runtime directly, without cloud
        # reporting or the generic multi-model scheduler.
        model = ParakeetTdtRuntime(RuntimeConfig(
            model="moondream/parakeet-redux", model_path=str(a.model),
            device="cpu", dtype=torch.float32, cpu_threads=a.threads))
        def decode(path):
            value = model.forward("transcribe", [{"audio": str(path), "timestamps": "none"}])[0]
            if isinstance(value, Exception):
                raise value
            return value["text"]
    else:
        import sherpa_onnx
        model = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(a.model / "encoder.int8.onnx"),
            decoder=str(a.model / "decoder.int8.onnx"),
            joiner=str(a.model / "joiner.int8.onnx"),
            tokens=str(a.model / "tokens.txt"), model_type="nemo_transducer",
            num_threads=a.threads)
        def decode(path):
            wave, rate = sf.read(path, dtype="float32", always_2d=True)
            stream = model.create_stream()
            stream.accept_waveform(rate, wave.mean(1))
            model.decode_stream(stream)
            return stream.result.text.replace("<unk>", "").strip()
    report = {"backend": a.backend, "threads": a.threads,
              "load_s": time.perf_counter() - start, "runs": []}
    print("loaded", a.backend, round(report["load_s"], 3), "s", flush=True)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    for path in a.wav:
        for repeat in range(a.repeats):
            start = time.perf_counter()
            text = decode(path)
            row = {"wav": str(path), "repeat": repeat, "text": text,
                   "decode_s": time.perf_counter() - start,
                   "audio_s": sf.info(path).duration}
            report["runs"].append(row)
            report["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            a.output.write_text(json.dumps(report, indent=2) + "\n")
            print(path.name, repeat, round(row["decode_s"], 3), flush=True)
    if a.backend == "redux":
        model.shutdown()
    faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    main()
