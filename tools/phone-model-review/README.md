# Scratchpad and phone model review — 2026-11-29

The work keeps the installed engines and defaults intact. New checkpoints and
conversion payloads live under `/tmp/transcrust-model-review-2026-11-29/`;
household audio and transcripts never enter this directory in Git.
`Models.md` pins each source before download. Phone findings require the person
holding the phone; desktop timings below do not establish a phone speed win.

**December 1 compact trial:** install
`~/syncthing/mopvox/mopvox-asr-compact-2026-12-01.apk` and open
**ASR memory cycles**. Compare **RAM · Phonon compact + read** and
**RAM · Phonon mmap resident paging** on the same six/30-second input.
The separate compact model is already in Syncthing. Native combined peak is
229 MB; the resident-paging case is lower but retains an OS file-cache caveat.
These are not Android acceptance figures.
[Current evidence and exact artifact](phonon-attention-memory-2026-12-01.md).

**November 30 ASR memory follow-up:** the earlier APK is
`~/syncthing/mopvox/mopvox-asr-memory-2026-11-30.apk`, opened through
**Mopvox → ASR memory cycles**. Phonon retained its output with the packed
decoder and bounded CNN workspace. Desktop real-worker peak was 312 MB for
six-second cycles and 358 MB for a longer replay, accepted by John; unload
returned to 24–29 MB. The phone's whole-process result remains a human gate.
Returned phone results are now available: packed/read reached 578.2 MB sampled
RSS+swap on a longer take and returned near baseline after close. The phone
memory goal is unmet. [Measured phone results](phone-asr-memory-2026-11-30.md).
[Worker and unload evidence](asr-worker-memory-2026-11-30.md),
[native whole-take evidence](phonon-subsample-memory-2026-11-30.md).
The November 29 APK and August Nemotron work below are separate historical
trials; current Nemotron work uses the original installed model John prefers.

## Delivered phone trial

Install `~/syncthing/mopvox/mopvox-phone-model-trial-2026-11-29.apk`, then open
**Mopvox → Phonon comparison**. The first delivered build contains Phonon 2.5
at 2/3/4 threads, 4 threads with the expanded-code cache, and the August Nemotron
with its original and compact encoder graph. Close each measurement process
before running the next condition and compare the same WAV on a cool phone.
Reports return through `mopvox/phonon-trial/results/`.

[Phone implementation, build verification and protocol](phonon-phone-trial.md).
The staged patch is also persisted in Mopvox; its unrelated pending changes were
preserved. No new app runtime dependency was added.

## Nemotron: remove unused positions, retain the acoustic weights

The 42.16 MB encoder graph contains a 40.96 MB sinusoidal position table for
9999 frames. The 1120 ms streaming path needs 167 centered rows. The compact
graph is **1.89 MB**, retaining the exact FP32 rows and all original external
weight bytes. The bundle loses **40.27 MB**. It rejects calls exceeding the
retained streaming range instead of silently clipping.

Twenty-three recurrent encoder/cache cases matched bit for bit; oversized input
was rejected under normal ORT optimization. Both temporary and synced bundles
loaded through the existing Transcrust loader and decoded the bench clip.
Paired desktop timings did not establish an inference speed improvement.
[Conversion, verification and exact bounds](../nemotron-export/README.md).

## Actual CPU trials

Four CPU threads, two calls per clip after one load, sequential model processes.
These are exploratory latency measurements on the same laptop during this
session, not a controlled hardware benchmark. The final clip is the same first
30 seconds of Record-2; its text remains outside the repository.

| Checkpoint / runtime | 3 s clip | 10 s clip | 30 s clip | Process peak RSS |
|---|---:|---:|---:|---:|
| Redux / direct Kestrel packed CPU runtime | .212 / .187 s | .510 / .521 s | 1.741 / 1.679 s | 1.01 GiB |
| Bark Clean int8 / sherpa-onnx 2.0.3 | .219 / .222 s, empty output | .710 / .696 s | 2.232 / 2.285 s | 1.51 GiB |
| Bark Plus / upstream decoded FP32 + Transformers | .602 / .518 s | 1.111 / 1.124 s | 2.926 / 2.880 s | 3.11 GiB |
| Bark Plus / mixed packed Phonon C, exact x86 | .340 / .333 s | .942 / .939 s | 2.830 / 2.837 s | 541 MiB |
| Phonon 2.5 / same C engine, exact x86 | .404 / .305 s | .919 / .877 s | 2.778 / 2.759 s | See native report |

The Redux SDK's asynchronous engine startup stalled before loading weights.
The successful trial calls `ParakeetTdtRuntime` directly, with the same packed
CPU kernels, four threads, FP32 public tensors/config, and no engine telemetry or
multi-model scheduler. Load was 3.907 s. The process includes Python/PyTorch;
its RSS is not the packed encoder's size. The reusable runner is
[`asr_trial.py`](asr_trial.py).

Bark Clean's load was 2.485 s. **The 3-second clip returned no text**, and the
10-second clip omitted that opening speech. Repeat agreement does not excuse
those recognition failures. Its published
sherpa interface uses Kaldi-derived features, a separate frontend from the
Photon/NeMo reference. [Pinned source hashes](bark-clean-source.json).

Bark Plus loaded in 25.201 s. Its 179.5 MB entropy-coded file expands to
2,508,032,536 parameter bytes in this published FP32 execution route.
The trial avoids a duplicate full model allocation through meta + assign while
retaining every decoded FP32 value. All repeat transcripts matched.
[Loader, format and results](bark-plus-trial.md).

### Packed Bark Plus: reuse the C engine

The working mixed conversion keeps five-value matrices in the Phonon engine's
bit planes, widens the decoder's signed 5/6-bit values exactly to int8 tables,
and retains the four seven-value FFN matrices as FP32 (64 MiB). Runtime weights
total **315,988,504 bytes**. Conversion used one matrix at a time, with a peak
below 0.5 GiB. Independent readback checked all 225 output matrix records
against the 273 source matrices; merged Q/K/V account for the record difference.

The only C-engine patch guards its prequantized-activation FFN dispatch when
those four weights use the existing FP32 type. All other matrices take the
existing implementation. No new architecture or runtime dependency is needed.
The `.bark` reference's 0.25 s leading silence is preserved for Bark only.
**All six native exact-mode transcripts matched the upstream FP32 loader.**

Mapped native load took 0.048 s, versus 25.201 s for ANS decoding and FP32
materialization; mmap defers encoder page touches until use, so compare the
whole first request too. Peak native RSS was 554,012 KiB. Warm inference was
about the same as the Phonon 2.5 C baseline and the original Torch Bark route.
This is a demonstrated memory/startup improvement, not a demonstrated phone
decode-speed improvement.

On x86 this pinned C engine uses exact FP32 arithmetic over small unpacked
panels, including when `int8w` is requested. Its faster int8-activation/weight
route requires ARM NEON dot products. The runner records the actual mode;
Linux exact-mode results must not be relabelled as Android int8w results.

The native bundle is synced at `~/syncthing/models/bark-plus-3.0-phonon-c/`.
[`bark_to_phonon.py`](bark_to_phonon.py) and the narrow
[`FFN guard`](phonon-mixed-fp32-ffn.patch) reproduce the conversion/engine seam.

Bark Plus resamples before its decode timer; the Clean and Redux public-clip
timings include their frontend ingress. The 30-second take is already 16 kHz.

These are timing trials, not word-error scores against independent references.
Repeat agreement establishes stability, not accuracy. Replays and future phone
reports must keep the model, frontend and arithmetic mode explicit.

## RE-USE enhancement

Tested the pinned unchanged-weight CPU ONNX port from
[`AnWoj/recogecko-reuse-web`](https://huggingface.co/AnWoj/recogecko-reuse-web),
using its mono 16 kHz / 640-point periodic-Hann / 80-sample-hop / reflect-centered
STFT contract, log1p magnitude and published reconstruction blanking rule.
The downloaded graph matches the publisher's SHA256. Frontend identity
reconstruction error was at most `5.96e-8` on the trial inputs.

Three seconds of the bench clip, both clean and with reproducible 10 dB white
noise, took **25.98–27.24 s** of model inference at four CPU threads. Load was
7.24 s and process peak RSS 1.63 GiB. Every output was finite and repeatable.
Existing w4a8 Parakeet ASR dropped opening words after enhancement in both
conditions: relative to the unenhanced clean transcript, unenhanced noisy audio
changed one word; enhanced clean/noisy audio changed five/six words. This is
one short clip, not a general quality verdict on RE-USE. It rejects this CPU
export as a live preprocessing improvement on the evidence tested here.

[`reuse_trial.py`](reuse_trial.py) reproduces the inference and saves audio under
an external output directory. Private results and listening WAVs remain at
`/tmp/transcrust-model-review-2026-11-29/reuse-trial/`.

## Already tested and rechecked

Fluid Speech Pro was already dissected and run on John's voice on November 24.
That trial found mostly casing and writing-style changes, rather than better
recognition; it is not a newly untested scratchpad checkpoint. Its exact prior
study remains `~/syncthing/transcrust-work/quant-study-11-24/README.md`.

Pocket-Dec, Laya and GLiDE upstream revisions changed documentation only versus
their recorded review/test pins. Actual weight, tokenizer and inference-code
blob comparisons are in the [decision recheck](../decision-scratchpad-probe/README.md).
The generative Pocket root remains distinct from Pocket-Dec's adapter/head.

## Reruns and storage

[`fetch.py`](fetch.py) records pinned downloads and checksums;
[`range_download.py`](range_download.py) resumes interrupted transport pieces and
only publishes a model after verifying its upstream LFS SHA256. Download pieces
are retained for now, separately from usable payloads. No model weights belong
in Cargo's build tree. The final storage/disposition ledger is
[`decision-model-cleanup.md`](../../decision-model-cleanup.md).
