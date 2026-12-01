# Bark 3.0 Plus CPU and packed native trial — 2026-11-29

**Packed native execution now works.** The existing Phonon C engine runs Bark
Plus from 315,988,504 bytes of converted weights, with 541 MiB peak RSS on the
30-second desktop test. All six transcripts match the published FP32 reference
byte for byte. The original Python route used 3.11 GiB. Details follow below.

Actual successful inference with the requested
[`LoyalAI/Underdog-Bark-3.0-Plus`](https://huggingface.co/LoyalAI/Underdog-Bark-3.0-Plus)
checkpoint, revision `28a7d4234146b0f01c11e0c6b72dfa29028a4758`.
The 179,524,845-byte `model.bark` passed upstream SHA256
`fdd9f1052e4fdead07d71e8cd2138813eb0c209fd6ff8b1b6f47737e1e501857`.
License CC-BY-NC-4.0; original LICENSE, NOTICE, loader and their checksums are
retained in [bark-plus-source.json](bark-plus-source.json).

Four CPU threads, two consecutive runs per clip, Transformers 5.24.1 and CPU
Torch 2.15.0. The upstream loader requires Transformers >=5.19; every checkpoint
key and tensor shape matched the installed implementation. Exact upstream ANS
unpacking feeds FP32 inference. The runner uses meta initialization followed by
`load_state_dict(assign=True)` to avoid allocating a second complete FP32 model
during loading; this is a different loading strategy from stock `load_model`,
with the same weights/config/arithmetic. It regenerates the nonpersistent
positional-frequency buffer using the model's own initializer.

| Input duration | First decode | Second decode |
|---|---:|---:|
| 3 seconds | 0.602 s | 0.518 s |
| 10 seconds | 1.111 s | 1.124 s |
| 30 seconds | 2.926 s | 2.880 s |

Load/unpack/processor initialization: **25.201 seconds**. Parameters occupy
2,508,032,536 bytes. Resident memory after loading: 3,002,328 KiB (2.86 GiB);
peak across the run: 3,257,472 KiB (3.11 GiB). These are laptop measurements,
not phone timings. Each clip's two transcripts were identical. No WER or needed
error rate is claimed without a scored reference.

Audio handling follows the published loader: mean downmix, soxr resampling to
16 kHz, 0.25 seconds of leading silence. Decode timing includes the processor,
generation and text decoding; audio file reading/resampling precede the timer.
The samples are the same 3/10-second bench clips and first 30 seconds of Record-2
used by the Redux/Clean comparison. Speech output stays outside the repository:
`/tmp/transcrust-model-review-2026-11-29/bark-plus-trial/results.json`.

## Phone implications

The 180 MB download is an entropy-coded container, not a 180 MB execution
model. Its header covers 627,057,310 values: 264 level-coded matrices, 33 signed
6-bit matrices, two signed 5-bit matrices and 424 raw small tensors. Of the
level-coded matrices, 260 use five symbols (zero and two signed levels); the four
final encoder-layer FFN matrices use seven symbols (three signed levels).
Architecture: 24 encoder layers, width 1024, 8193-token vocabulary and the same
Parakeet TDT family as the current app.

Mopvox cannot load `.bark` directly. The new converter translates it to the
existing Phonon C container: five-symbol linears stay packed; four seven-symbol
FFN matrices use the engine's existing FP32 weight kind (64 MiB total); 5/6-bit
integer tables widen exactly to int8 with their original scales. Treating the
seven-symbol matrices as five-symbol weights would lose trained values. Bark's
signed 6-bit ANS symbols also subtract **31**, whereas Fermion's packed int6
subtracts **32**. Reusing that unpacker literally would shift every value.

## Packed native result

[`phonon-2-c`](https://github.com/eschmidbauer/phonon-2-c), pinned
`c4b860f6ad745369d6f21599d6e23d381c1fcc7a` (MIT), already implements the matching
encoder/TDT shape, packed five-symbol weights, exact panel expansion, integer
tables and FP32 matrix fallback. No new model architecture or general runtime
was required. The [upstream runtime description](https://raw.githubusercontent.com/eschmidbauer/phonon-2-c/c4b860f6ad745369d6f21599d6e23d381c1fcc7a/README.md)
documents the panel/ARM dot-product routes and x86 exact fallback.

`bark_to_phonon.py` maps the container and converts one matrix at a time, peaking
at **511,468 KiB (499.5 MiB)**. It emits 212 fused five-value matrix records,
nine int8 tables and 358 FP32 records (mostly small norms/convolutions, plus the
four large exceptions). A separate readback verifier compares the actual packed
planes, row levels, integer codes/scales and FP32 exceptions: all 225 converted
matrix records reproduce all 273 source linear/table matrices bit for bit. BatchNorm uses the
same double-precision fold as the existing Phonon converter. Checksums and sizes:
[bark-native-conversion.json](bark-native-conversion.json).

The only engine patch is
[`phonon-mixed-fp32-ffn.patch`](phonon-mixed-fp32-ffn.patch). Its FFN guard selects
the existing FP32 branch when either matrix is FP32; ARM's prequantized-activation
dispatch otherwise aborts on that weight kind. Existing five-value Phonon
matrices take the same fast branch as before. The patch compiled against the
pinned source; actual ARM int8w execution remains a phone acceptance gate.

| Native engine, four threads | 3 s, first / second | 10 s, first / second | 30 s, first / second | Peak RSS |
|---|---:|---:|---:|---:|
| Bark Plus, exact packed execution | 0.340 / 0.333 s | 0.942 / 0.939 s | 2.830 / 2.837 s | 554,012 KiB (541 MiB) |
| Existing Phonon 2.5, same C build | 0.404 / 0.305 s | 0.919 / 0.877 s | 2.778 / 2.759 s | 501,980 KiB (490 MiB) |

The C mode report confirms **exact FP32 panel arithmetic on this x86 host**.
Requesting `int8w` does not activate ARM instructions on x86. Do not report this
desktop baseline as an int8w benchmark. Bark was resampled by soxr with its
published 0.25-second leading silence and no segmentation/redecode, matching the
reference input; Phonon used its existing C resampler and ordinary input policy.
All six Bark transcripts were byte-identical to the FP32 reference. Decoder
tables still expand to about 70 MB of FP32; the encoder stays packed except the
four explicit matrices. Exact mode expands only a small panel while executing,
rather than the complete encoder.

Native C load was 0.048 s for Bark and 0.079 s for Phonon, with warm filesystem
cache and lazy desktop mapping. Those are not Android cold-start measurements.
The delivered model at `~/syncthing/models/bark-plus-3.0-phonon-c` passed the
normal C loader after copying. The phone comparison uses the same Phonon loader,
the guarded engine and 4000 leading zero samples for Bark alone. No installed
default was changed. Private native output remains in the sibling
`bark-plus-native-trial/` and `phonon-native-baseline/` directories under `/tmp`.

This conversion fits Bark because its levels are per output row. Redux's scales
are grouped within each row (128-element groups), so the current C `FiveValueB`
layout cannot express Redux exactly. Its exact packed ONNX route is a separate
experiment; reusing the five-symbol container would not preserve those scales.

## Rerun

From the repository root, using this session's temporary dependency directories:

```bash
PYTHONPATH=/tmp/transcrust-decision-trials-20261129/cached-packages:/tmp/transcrust-bark-plus-packages \
tools/ultra-export/.venv/bin/python tools/phone-model-review/bark_plus_trial.py \
  /tmp/transcrust-model-review-2026-11-29/bark-plus \
  /tmp/transcrust-bark-plus-base-assets \
  /tmp/transcrust-model-review-2026-11-29/bark-plus-trial/results.json \
  "$PWD/tools/bench-clips/chat-03s.wav" "$PWD/tools/bench-clips/chat-10s.wav" \
  "$HOME/syncthing/mopvox/phonon-trial/audio/record-2-first-30s.wav" \
  --threads 4 --repeats 2
```

`--stock-load` selects the original upstream loading strategy and needs room
for the additional full weight copy. Dependencies added for the container/audio
path were `constriction==0.5.0` and `soxr==1.2.0`. The pinned NVIDIA processor,
tokenizer and generation config use revision
`541d1f99c6b0c3cd0b11a95167540bb8edefd82b`; their manifest is
[bark-plus-processor-source.json](bark-plus-processor-source.json).

Native conversion and readback verification (new destination required):

```bash
PYTHONPATH=/tmp/transcrust-bark-plus-packages tools/ultra-export/.venv/bin/python \
  tools/phone-model-review/bark_to_phonon.py \
  /tmp/transcrust-model-review-2026-11-29/bark-plus \
  /tmp/transcrust-bark-plus-base-assets/tokenizer.json /tmp/bark-plus-native-rerun
PYTHONPATH=/tmp/transcrust-bark-plus-packages tools/ultra-export/.venv/bin/python \
  tools/phone-model-review/verify_bark_phonon.py \
  /tmp/transcrust-model-review-2026-11-29/bark-plus /tmp/bark-plus-native-rerun
```

Apply the engine patch to a separate checkout of the pinned C source and build
with CMake. `phonon_native_trial.py` accepts that checkout, its `libphonon2.so`,
the converted model, an output JSON outside the repository and the WAV inputs.
Use `--gemm exact --pad-start 0.25 --no-segment --resampler soxr` for reference
parity. The unmodified upstream ctypes binding drives all native calls.
