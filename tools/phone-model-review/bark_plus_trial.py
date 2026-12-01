"""Offline Bark Plus CPU trial; keep model/audio/results outside the repository.

Use the pinned upstream bark_loader.py for exact ANS unpacking. The default
meta-device load avoids a second full FP32 weight copy, without changing model
arithmetic or retained values. --stock-load exercises the upstream loader.
"""
import argparse
import gc
import importlib.util
import json
import os
from pathlib import Path
import resource
import shutil
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("base_assets", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("wav", nargs="+", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--stock-load", action="store_true")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    if args.output.resolve().is_relative_to(repo):
        parser.error("speech results must be outside the repository")
    manifest = json.loads((args.base_assets / "SOURCE.json").read_text())
    if manifest["repo"] != "nvidia/parakeet-tdt-0.6b-v3":
        parser.error("unexpected base processor repository")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    hub = args.output.parent / "hf-cache"
    cache = hub / "models--nvidia--parakeet-tdt-0.6b-v3"
    snapshot = cache / "snapshots" / manifest["revision"]
    snapshot.mkdir(parents=True, exist_ok=True)
    for name in manifest["files"]:
        shutil.copy2(args.base_assets / name, snapshot / name)
    (cache / "refs").mkdir(exist_ok=True)
    (cache / "refs" / "main").write_text(manifest["revision"])
    os.environ.update(HF_HUB_CACHE=str(hub), HF_HUB_OFFLINE="1",
                      TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS=str(args.threads))

    import numpy as np
    import soundfile as sf
    import torch
    import transformers
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    spec = importlib.util.spec_from_file_location("bark_loader", args.model / "bark_loader.py")
    loader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loader)
    start = time.perf_counter()
    if args.stock_load:
        model = loader.load_model(args.model / "model.bark", device="cpu")
    else:
        # Same checkpoint/config/FP32 values as load_model; assign preserves the
        # unpacked storage instead of allocating a second 2.5 GB model first.
        state, config = loader.load_state_dict(args.model / "model.bark")
        with torch.device("meta"):
            model = transformers.ParakeetForTDT(transformers.ParakeetTDTConfig.from_dict(config))
        missing, unexpected = model.load_state_dict(
            {k: v.float() for k, v in state.items()}, strict=False, assign=True)
        assert not unexpected and all("num_batches_tracked" in key for key in missing), (missing, unexpected)
        # Nonpersistent positional frequencies are not checkpoint weights.
        # Recreate them with the model's own CPU initializer after meta init.
        for module in model.modules():
            if hasattr(module, "compute_default_relative_positional_parameters"):
                module.inv_freq = torch.nn.Buffer(
                    module.compute_default_relative_positional_parameters(module.config), persistent=False)
            for name, buffer in module.named_buffers(recurse=False):
                if buffer.is_meta:
                    assert name == "num_batches_tracked", name
                    setattr(module, name, torch.zeros(buffer.shape, dtype=buffer.dtype))
        model.generation_config = transformers.GenerationConfig.from_pretrained(str(snapshot))
        model = model.eval().to(device="cpu", dtype=torch.float32)
        del state
        gc.collect()
    processor = transformers.AutoProcessor.from_pretrained(str(snapshot), local_files_only=True)
    report = {
        "backend": "Bark Plus, upstream packed weights -> Transformers FP32 CPU",
        "model": str(args.model), "base_processor_revision": manifest["revision"],
        "load_mode": "stock" if args.stock_load else "meta+assign, exact FP32, no duplicate initial weights",
        "threads": args.threads, "torch": torch.__version__, "transformers": transformers.__version__,
        "audio_convention": "mono mean; soxr to 16 kHz; 0.25 s leading silence, as upstream",
        "decode_timing": "processor + generate + text decode; file read/resampling excluded",
        "load_s": time.perf_counter() - start,
        "peak_rss_after_load_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "parameter_bytes": sum(p.numel() * p.element_size() for p in model.parameters()),
        "runs": [],
    }
    report["resident_after_load_kib"] = int(next(
        line.split()[1] for line in Path("/proc/self/status").read_text().splitlines()
        if line.startswith("VmRSS:")))
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print("loaded", round(report["load_s"], 3), "s", report["peak_rss_after_load_kib"], "KiB", flush=True)
    # Exactly the published transcribe() audio convention, with the pinned
    # processor retained between takes rather than resolving the cache again.
    for path in args.wav:
        wave, rate = sf.read(path, dtype="float32", always_2d=True)
        wave = wave.mean(1)
        if rate != 16000:
            import soxr
            wave = soxr.resample(wave, rate, 16000)
        wave = np.concatenate([np.zeros(4000, np.float32), wave.astype(np.float32)])
        for repeat in range(args.repeats):
            start = time.perf_counter()
            inputs = processor([wave], sampling_rate=16000, return_tensors="pt", padding=True)
            with torch.inference_mode():
                result = model.generate(**inputs)
            text = processor.batch_decode(result.sequences, skip_special_tokens=True)[0].strip()
            row = {"wav": str(path), "repeat": repeat, "text": text,
                   "decode_s": time.perf_counter() - start, "audio_s": sf.info(path).duration}
            report["runs"].append(row)
            report["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            args.output.write_text(json.dumps(report, indent=2) + "\n")
            print(path.name, repeat, round(row["decode_s"], 3), flush=True)


if __name__ == "__main__":
    main()
