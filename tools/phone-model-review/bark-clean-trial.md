# Bark Clean actual trial, 2026-11-29

Tested `velddev/Underdog-Bark-3.0-Clean-sherpa-onnx` revision
`bdcbdca05592e01e075a7a0179fe57ef0ccb50d5`, the separate Clean checkpoint/export,
using sherpa-onnx 2.0.3's `nemo_transducer` loader and the INT8 encoder, decoder
and joiner. The underlying weights/card identify ConwayResearch's Clean release;
this is separate from LoyalAI's Plus trial. No live engine/default was changed.

The three ONNX files passed their upstream LFS SHA256 checks and the tokens file
matched the model card's SHA256. [Pinned manifest](bark-clean-source.json) records
all local file hashes. Weights live only at
`/tmp/transcrust-model-review-2026-11-29/bark`.

## Initial desktop result — short-clip failure

Standalone Python/native process, four CPU threads, two repeats per clip. Other
model trials held their heavy inference while these six calls ran. Load took
2.4848 s. Peak process RSS was 1,585,952 KiB (1.513 GiB); this includes Python,
sherpa and its native runtime, and does not establish Android RAM usage.

| Audio | First decode | Second decode |
|---|---:|---:|
| Public 3 s clip | 0.2192 s | 0.2217 s |
| Public 10 s clip | 0.7102 s | 0.6963 s |
| Private 30 s phone take | 2.2319 s | 2.2845 s |

**The 3-second clip returned empty text on both passes despite containing
speech. Its timings are failed recognition, not a valid useful-decode speed
comparison.** The 10-second clip returned 62 characters and the 30-second clip
returned 285; the 10-second output also omits the speech in the 3-second prefix.
Bounded controls now reproduce the failure under both sherpa-onnx 2.0.3 and
the card's pinned 1.13.8. Both return empty text from the original 48 kHz clip
and the same clip pre-resampled to 16 kHz with soxr. Adding 300 ms silence at
both ends gives only “some fan” in both versions, still omitting the main phrase.
This rules out the runtime-version and input-resampling-route hypotheses for
this failure. It does not establish checkpoint-versus-export parity; no FP32
weight download or wider search was undertaken. The frozen INT8 Clean export
fails this short-utterance gate and is not promoted to the phone trial.

The public clips are 48 kHz, so sherpa's 16 kHz resampling is included. The phone
take is already 16 kHz. Each pair returned identical raw text, including the failed empty 3-second
result. Repeat agreement alone does not establish usable recognition. This is
not a word-error score or phone acceptance. Public and
household raw outputs remain at `/tmp/transcrust-model-review-2026-11-29/bark-results.json`;
stderr/timings are in `bark-trial.log` beside it. No household transcript is stored
in the repository.

## Rerun

```sh
PYTHONPATH=/tmp/transcrust-review-packages tools/ultra-export/.venv/bin/python tools/phone-model-review/asr_trial.py bark /tmp/transcrust-model-review-2026-11-29/bark /tmp/transcrust-model-review-2026-11-29/bark-results.json tools/bench-clips/chat-03s.wav tools/bench-clips/chat-10s.wav "$HOME/syncthing/mopvox/phonon-trial/audio/record-2-first-30s.wav" --threads 4 --repeats 2
```

## Retained trial files

- Verified model/card/license payload: 684,651,860 bytes, plus `SOURCE.json`.
- Redundant transport ranges/tails/original prefix: 684,624,270 bytes in that
  same named temporary directory. They reconstruct the already-verified files;
  no installed loader depends on them. They have not been removed.
- Research packages remain under `/tmp/transcrust-review-packages`, shared by
  the other ASR trials; no dependency was added to the application.

Source: [export and model card](https://huggingface.co/velddev/Underdog-Bark-3.0-Clean-sherpa-onnx).

## Short-clip control rerun

`clean_short_probe.py` uses the same pinned Clean graphs and compares original
48 kHz, soxr 16 kHz, and 16 kHz with 300 ms silence at both ends. Private result
files (only public audio in these controls) are
`/tmp/transcrust-model-review-2026-11-29/clean-short-2.0.3.json` and
`clean-short-1.13.8.json`. The reference runtime lives separately under
`/tmp/transcrust-sherpa-reference`; the app's dependencies were not changed.

```sh
PYTHONPATH=/tmp/transcrust-sherpa-reference:/tmp/transcrust-review-packages:/tmp/transcrust-bark-plus-packages tools/ultra-export/.venv/bin/python tools/phone-model-review/clean_short_probe.py /tmp/transcrust-model-review-2026-11-29/clean-short-1.13.8.json
```
