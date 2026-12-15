# TranscribePsy2-250M → int4 (onnx-asr layout)

Builds [qvac/TranscribePsy2-250M-EU-sub](https://huggingface.co/qvac/TranscribePsy2-250M-EU-sub)
(`.nemo` sha256 `b27ac21d…2f54`, matches the repo's `SHA256SUMS`) into the four files transcrust
loads for Parakeet. It is the Parakeet FastConformer-TDT family, cut down: 24 layers at 640 wide
(Ultra: 1024), a 1-layer prediction LSTM (Ultra: 2), 8,202 tokens (v3/Ultra: 8,192), the same
128-bin per-feature mel. Built and measured 2026-12-13.

```sh
cd tools/psy2-export
nix develop path:$PWD -c bash -c 'uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python --index-strategy unsafe-best-match -r requirements.txt'
nix develop path:$PWD -c .venv/bin/python -I export_psy2.py --nemo <file.nemo> \
  --nemo128 ~/syncthing/models/parakeet-tdt-0.6b-v3-int4-w4a8/nemo128.onnx --wav <16k.wav> --out <out>
nix develop path:$PWD -c .venv/bin/python -I variants_psy2.py --build <out>/raw \
  --nemo128 ~/syncthing/models/parakeet-tdt-0.6b-v3-int4-w4a8/nemo128.onnx --out <outv>
# keeper: <outv>/E-w4a8-pw (165 MB); run it through the normal app path:
TRANSCRUST_MODEL_PATH=<outv>/E-w4a8-pw ../../target/release/transcrust --wav x.wav --mode Parakeet [--dec]
```

| build | folder | encoder | joint |
|---|---|---|---|
| fp32 | 998 MB | 984 MB | |
| int8 (dynamic, MatMul only) | 283 MB | 268 MB | |
| w4a8 (Ultra's keeper recipe) | 274 MB | 259 MB | |
| **w4a8-pw** (pointwise convs → MatMul, then w4a8) | **165 MB** | 157 MB | int8 per-channel, 14.7 MB |

Ultra w4a8 for comparison: 341 MB.

## Footguns hit

1. **Ultra's per-tensor int8 joint garbles this model.** "shepher", "plaed", "bo af af" on the
   household take, at every encoder precision including fp32. The fp32 joint matches NeMo's own greedy
   text word for word. Per-channel int8 (`J1-int8pc`) matches it too, at the same 14.7 MB. Keeping
   only the output projection at fp32 (`J2`) does not help, so the damage is in the LSTM/embedding.
2. **MatMulNBits leaves the Conformer conv modules fp32.** The 48 pointwise convs (kernel 1,
   1280×640 and 640×640, ~118 MB) are `Conv`, not `MatMul`. `variants_psy2.py` rewrites each as
   Transpose → MatMul → Add → Transpose so the int4 quantizer takes them. The same leftover sits in
   Ultra's w4a8.
3. **`parakeet_ort.rs` hardcoded Ultra's shapes** (1024-wide frames, `[2,1,640]` state). It now reads
   both from the graphs. Ultra's raw text is byte-identical to the bench on all 10 files afterwards.
   **mopvox `Parakeet.kt` and voxlin `ParakeetEngine.kt` still hardcode them**, so the phones can't
   load this model yet.
4. **Mel gate:** `nemo128.onnx` against the model's own preprocessor differs only in the final frame
   (end padding); max |d| 0.001 elsewhere.
5. **`onnx-ir`** is a missing dependency of ORT's `matmul_nbits_quantizer`; it's in requirements.

## Measured (nano bench WAVs, 610 reference words, desktop CPU)

| | pooled WER | + `--dec` | names /103, + `--dec` |
|---|---|---|---|
| Ultra w4a8 (341 MB) | 6.72% | 2.46% | 75 → 100 |
| Psy2 fp32 | 7.54% | 3.93% | 67 → 88 |
| Psy2 w4a8 (274 MB) | 8.36% | 3.93% | 63 → 89 |
| **Psy2 w4a8-pw (165 MB)** | 8.85% | **3.44%** | 58 → **90** |

RTF 0.03–0.06 on all builds, about the same as Ultra's 0.04–0.06: the per-frame joint loop dominates.
**Open:** every Psy2 build writes text on 3 s of digital silence ("Um, dois, três, quatro.",
"Dziękuję.", an invented English sentence); Ultra writes nothing. It needs a VAD gate before it goes
anywhere near the son's keyboard.
