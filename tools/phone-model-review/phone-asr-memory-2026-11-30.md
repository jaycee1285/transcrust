# Returned Android ASR memory measurements, November 30

**Phonon does not meet the approximate 350 MB whole-process goal on the phone.**
John reported active usage around 500–560 MB. The synced reports confirm active
snapshots in that range and larger transient peaks. Unload works: repeated
close/settle observations return near the input-ready baseline rather than
retaining the loaded model.

These are actual phone measurements from the delivered APK
`e0d05a71154d06a088e70f197c8f6600a76915848fba9232453c1e760d3abe6d`.
The native desktop result of 308 MB did not include Android's baseline and did
not establish a phone pass.

## Completed runs

| Condition | Audio duration | Input-ready RSS | Sampled peak RSS + swap | Settled RSS after three closes | Decode times |
|---|---:|---:|---:|---:|---|
| Packed decoder + blocked CNN, buffered read | 49.72 s | 270.3 MB | 578.2 MB | 249.0 / 257.0 / 259.1 MB | 5.88–7.09 s |
| Packed decoder + blocked CNN, mmap | 69.08 s | 252.0 MB | 605.4 MB | 250.8 / 251.8 / 258.3 MB | 9.52–10.52 s |
| Legacy expanded decoder + full CNN, buffered read | 93.32 s | 263.2 MB | 737.9 MB | 256.2 / 258.8 / 259.6 MB | 12.57–13.63 s |

**These used different recordings.** They do not establish a paired speed or
RAM improvement. All six transcriptions within each completed run matched its
first decode. That demonstrates repeatability, not accuracy against a human
transcript or equivalence between configurations.

All cases observed about 12 MB of process swap, including the empty process.
The legacy case's kernel lifetime RSS high water mark was 735.3 MB, above its
726.1 MB sampled RSS peak. Including maximum observed swap gives a conservative
747.3 MB bound for that fresh process. The later buffered packed case reused
an earlier PID: its 576.9 MB lifetime high water mark is contaminated by a
previous run. Its sampled 578.2 MB RSS+swap already proves it is above the
reference; the exact new-run peak is not established by that old high water mark.

An earlier 78.92-second packed/read run was cancelled after one cycle. It
observed 588.6 MB sampled RSS+swap and returned to 252.4 MB after close, but it
is not a completed three-cycle result. The original Nemotron phone report is
incomplete at the start of the first decode; it is not an inference/unload result.

## Reader defect

Three selected WAVs failed before loading the model. The reader treated the
16-bit `0xfffe` WAVE_FORMAT_EXTENSIBLE tag as signed `-2` and rejected it.
The inspected file has a valid extensible IEEE float subtype, 32-bit samples,
16 kHz mono. Supporting the subtype GUID and valid sample widths is a harness
fix; these failures are not ASR output failures.

## Remaining model storage overhead

The converted C bundle's `weights.bin` is about 255 MB. Its 216 five-value
matrices have 603,979,776 logical parameters, stored as two sign bits plus
one magnitude-selection bit per parameter. The original 177 MB Fermion
container packs five ternary signs per byte and stores magnitude flags only
for nonzero entries. The C conversion therefore increases representation size
without adding model information. Its seven decoder tables also use widened
integer storage, although the new runtime no longer expands them to FP32.

A lossless compact C-format trial is being prepared to retain compact signs
and sparse flags until the existing GEMM panel packing step. It must preserve
integer weight codes, scales and accumulation order, avoid a full expanded
weight cache, and pass exact parity checks before phone use. No RAM or speed
gain is claimed for that pending trial.

The empty activity itself observed roughly 226–253 MB RSS, mostly file-backed
pages plus Android/runtime/UI allocations. A mapping breakdown is needed to
identify the contributors. RSS, PSS and model-added memory should all remain
visible; subtracting the baseline must not be presented as a whole-process pass.

Raw recordings, recognized text and phone phase reports remain outside Git in
`~/syncthing/mopvox/asr-memory/results/`. The eight reports John reviewed were
also archived with checksums under
`~/syncthing/transcrust-work/asr-memory-2026-11-30/phone-results/`, preserving
failed/cancelled/incomplete cases as well as complete ones. Private header analysis is staged at
`/tmp/mopvox-phone-wav-headers.json`. No household transcript was copied here.
