"""TranscribePsy2-250M-EU-sub (.nemo) -> the four files transcrust/mopvox load for Parakeet.

  nix develop path:$PWD -c .venv/bin/python -I export_psy2.py --nemo <file.nemo> --nemo128 <dir>/nemo128.onnx \
      --wav <check.wav> --out build

Writes build/fp32, build/int8 and build/w4a8, each holding encoder + decoder_joint + nemo128.onnx + vocab.txt.
The decode files are named the way the loaders look for them (encoder-model*.onnx,
decoder_joint-model.int8.onnx), so any folder drops into --wav via TRANSCRUST_MODEL_PATH.

Gates printed at the end, both on --wav:
  mel     nemo128.onnx (shared with v3/Ultra) against this model's own preprocessor
  greedy  NeMo's own greedy transcript, for comparison with the ONNX decode in transcrust
"""
import argparse
import collections
import shutil
from pathlib import Path

import numpy as np
import onnx
import soundfile
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer

# Same block as Ultra's keeper (tools/ultra-export/variants.py, variant C).
BLOCK = 128


def ops(path: Path) -> str:
    c = collections.Counter(n.op_type for n in onnx.load(str(path), load_external_data=False).graph.node)
    return f"MatMulNBits {c['MatMulNBits']}, MatMulInteger {c['MatMulInteger']}, MatMul {c['MatMul']}"


def strip_value_info(src: Path, dst: Path) -> None:
    # ORT's int8 quantizer trips on stale inferred shapes in exported joints (ultra-export footgun 4).
    m = onnx.load(str(src))
    del m.graph.value_info[:]
    onnx.save(m, str(dst))


def w4a8(src: Path, dst: Path) -> None:
    q = MatMulNBitsQuantizer(onnx.load(str(src)), bits=4, block_size=BLOCK, is_symmetric=False)
    q.process()
    m = q.model.model
    for node in m.graph.node:
        if node.op_type == "MatMulNBits":
            for a in list(node.attribute):
                if a.name == "accuracy_level":
                    node.attribute.remove(a)
            # accuracy_level 4 = int8 activations in the kernel: the difference between a usable
            # and an unusable decode rate on CPU (same setting as Parakeet w4a8).
            node.attribute.append(onnx.helper.make_attribute("accuracy_level", 4))
    onnx.save(m, str(dst))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--nemo", required=True, type=Path)
    p.add_argument("--nemo128", required=True, type=Path)
    p.add_argument("--wav", required=True, type=Path)
    p.add_argument("--out", default=Path("build"), type=Path)
    a = p.parse_args()

    import nemo.collections.asr as nemo_asr

    raw = a.out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    model = nemo_asr.models.ASRModel.restore_from(str(a.nemo), map_location="cpu").eval()
    model.preprocessor.featurizer.dither = 0.0
    model.preprocessor.featurizer.pad_to = 0

    if not (raw / "encoder-model.onnx").exists():
        model.export(str(raw / "model.onnx"))  # NeMo splits RNNT/TDT into encoder- and decoder_joint-
    vocab = [*model.tokenizer.vocab, "<blk>"]
    (raw / "vocab.txt").write_text("".join(f"{t} {i}\n" for i, t in enumerate(vocab)))
    joint_clean = raw / "decoder_joint-model.clean.onnx"
    strip_value_info(raw / "decoder_joint-model.onnx", joint_clean)
    joint_int8 = raw / "decoder_joint-model.int8.onnx"
    quantize_dynamic(str(joint_clean), str(joint_int8), weight_type=QuantType.QUInt8)

    encoders = {
        "fp32": ("encoder-model.onnx", lambda d: shutil.copy(raw / "encoder-model.onnx", d)),
        "int8": ("encoder-model.int8.onnx",
                 lambda d: quantize_dynamic(str(raw / "encoder-model.onnx"), str(d), weight_type=QuantType.QUInt8)),
        "w4a8": ("encoder-model.int4.onnx", lambda d: w4a8(raw / "encoder-model.onnx", d)),
    }
    for name, (fname, make) in encoders.items():
        d = a.out / name
        d.mkdir(parents=True, exist_ok=True)
        make(d / fname)
        shutil.copy(joint_int8, d / "decoder_joint-model.int8.onnx")
        shutil.copy(raw / "vocab.txt", d / "vocab.txt")
        shutil.copy(a.nemo128, d / "nemo128.onnx")
        size = sum(f.stat().st_size for f in d.iterdir()) / 1e6
        print(f"{name}: {size:.0f} MB total, encoder {(d / fname).stat().st_size / 1e6:.0f} MB, {ops(d / fname)}")

    # Gate: mel parity. nemo128.onnx is v3's preprocessor graph; this model claims the same
    # 128-bin per-feature front end, so the two must agree before any WER means anything.
    import onnxruntime as ort

    audio, rate = soundfile.read(str(a.wav), dtype="float32")
    assert rate == 16000 and audio.ndim == 1, (rate, audio.shape)
    sess = ort.InferenceSession(str(a.nemo128))
    onnx_feats = sess.run(None, {"waveforms": audio[None, :], "waveforms_lens": np.array([len(audio)], dtype=np.int64)})[0]
    with torch.no_grad():
        nemo_feats, _ = model.preprocessor(input_signal=torch.from_numpy(audio)[None, :],
                                           length=torch.tensor([len(audio)]))
    nemo_feats = nemo_feats.numpy()
    t = min(onnx_feats.shape[2], nemo_feats.shape[2])
    diff = np.abs(onnx_feats[..., 2:t] - nemo_feats[..., 2:t])  # first two frames differ by start padding
    print(f"mel gate: shapes onnx {onnx_feats.shape} nemo {nemo_feats.shape}; max |d| {diff.max():.4g}, mean {diff.mean():.4g}")

    hyp = model.transcribe([str(a.wav)], batch_size=1)[0]
    print("nemo greedy:", getattr(hyp, "text", hyp))


if __name__ == "__main__":
    main()
