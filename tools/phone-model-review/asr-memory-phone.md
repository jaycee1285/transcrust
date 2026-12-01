# Phone ASR memory lifecycle, 2026-11-30

The raw reference line is **350,000,000 bytes** for the isolated ASR process through
load, inference and graceful close. UltraBERT and the decision workflow are out
of scope and unchanged. Empty-process baseline and added ASR RSS are reported
separately; the baseline is never subtracted to manufacture a whole-process pass.

## Phonon candidate

The real Phonon 2.5 IME loader now defaults to the verified packed decoder and
`P2_SUBSAMPLE_BLOCK=16`. It retains the existing buffered shared-storage read for
cold-load speed; mmap is an explicit experiment. Model weights/files are unchanged.

- Packed decoder: retain the seven existing INT8 decoder tables and scales,
  dequantize one exact row, and keep the original FP32 dot-product order. This
  avoids 69,813,760 bytes of eager decoder expansion.
- Subsampler: keep the full normalized mel tensor, process CNN scratch in aligned
  blocks with halos, then retain the whole encoder sequence and full attention.
  This is allocation blocking, not cutting audio, normalization or attention.
- The original upstream C revision stays pinned at
  `c4b860f6ad745369d6f21599d6e23d381c1fcc7a`. Tiny tracked patches are applied by
  an idempotent build helper. The original shared cache was not edited.

The C reference trial's complete 30-second take peaked at **308,404,224 bytes**,
with zero swap, over three cycles. The six-second case peaked at **268,009,472
bytes**. Six texts and token/frame/duration sequences were exact; 205 subsampler
boundary comparisons, three full encoder comparisons and 364,736 synthetic
decoder/state/logit outputs were FP32 bit-identical. Those are desktop native
measurements; Android's own baseline still has to be measured by this harness.

## Phone flow

Open **Mopvox → ASR memory cycles**, choose a spoken WAV, select a RAM case and
open it. **Run cycles** performs three rounds in the same PID:

1. Empty process, then input-ready baseline.
2. Model load, cold decode and warm decode of the full WAV.
3. Native `close()` returns; memory is recorded immediately.
4. Java GC/finalization is requested and memory is recorded after 500 ms.
5. The same model is loaded again in the same process.

Each case has a separate Activity process so a high legacy baseline does not
poison another case's lifetime peak. **Close finishes the screen without killing
that process.** Reopening an already used case can retain its old kernel high-water
mark; the harness labels an earlier over-limit peak as unproven instead of claiming
a fresh pass. The existing old model-comparison screen's forced process exit is
not used to prove unload.

Cases:

| Case | Storage | Decoder | CNN scratch |
|---|---|---|---|
| Phonon live candidate | Buffered read, unchanged | Packed | Blocked, whole context |
| Phonon mmap experiment | Direct mmap, potentially slower cold FUSE reads | Packed | Blocked, whole context |
| Phonon legacy baseline | Buffered read | Expanded FP32 tables | Original full allocation |
| Original Nemotron baseline | Existing original checkpoint and Kotlin loader | Existing | Existing |

Original Nemotron here is `models/nemotron-speech-en-0.6b-onnx-1120ms-int4`,
not the August checkpoint. Its optimization/quality trial remains separate; the
phone harness labels the original as a baseline and makes no under-limit claim.

## Measurements and result location

On-screen stages and JSON include PID, RSS, PSS, lifetime VmHWM, RssAnon/RssFile,
VmSwap, native allocated heap, used Java heap, thermal status, timing and raw text.
RSS is sampled every 25 ms through the complete load/decode/close interval. The
kernel peak catches brief RSS spikes. The conservative gate also considers swap
and refuses to treat blank transcription or an incomplete run as a pass.

Files return under `mopvox/asr-memory/results/` in Syncthing. Household WAVs and
transcripts stay outside the Git tree. No adb or logcat is needed.

The selectable legacy comparison arms for Phonon thread/cache settings, compact
Nemotron Aug, Redux exact 2-bit/W2A8 and native Bark Plus remain available under
**Phonon comparison**. They are separate from this ASR lifecycle gate.

## Delivered build

`~/syncthing/mopvox/mopvox-asr-memory-2026-11-30.apk`, 95,291,605 bytes;
SHA256 `e0d05a71154d06a088e70f197c8f6600a76915848fba9232453c1e760d3abe6d`.
Core and app Kotlin compiled successfully. Native ARM64 guard/packed/CNN patches
compiled in `/tmp/mopvox-asr-memory-final-build.log` (46 s); final runtime-report
build `/tmp/mopvox-asr-memory-runtime-build.log` passed in 42 s. Source was
persisted in Mopvox, including its reproducible pinned-source patch helper.

Normal IME take reports now include `phonon_runtime` with code profile
`p2-c4b860f6-packed-decoder-blocked-cnn-v1` plus the instance's actual thread,
cache, storage, decoder and subsampler settings. The EngineHost change is only
this diagnostic object; a pre-copy hash check preserved the pending worker and
handover edits. No decision loading or lifecycle was changed.

The first returned phone runs did not meet the approximate memory goal: the
packed/read case sampled 566.5 MB RSS plus 11.7 MB swap; its empty baseline was
270 MB and settled RSS was 249–259 MB. Mmap sampled 593.6 MB plus about 12 MB
swap. The cases used different audio, so these are not a controlled speed or
recognition comparison. Unload returned close to baseline, while active RSS
remained too high. Android overhead and ARM kernel differences still need matched
six- and 30-second runs for new candidates. Native desktop
308.4 MB leaves about 41.6 MB beneath the numerical limit; it does not predict a
phone pass. The harness reports the complete ASR process and the ASR delta
separately so that distinction remains visible.

## Source and clean-build proof

All 16 owned Mopvox source/assets match the compiled staging tree byte for byte.
Removing only the added `phonon_runtime` diagnostic object restores EngineHost
SHA256 `f1f66190c2b8e9aea102fe1df85474d2fa653e388f83c396e647f81ebbb66519`,
the exact pre-existing source including the pending handover work. Handover source
and test files are unchanged. `git diff --check` and reverse application checking
of the diagnostic-only patch pass.

A fresh FetchContent checkout of pinned `c4b860f6...` automatically applied all
three actual Mopvox native patches, compiled all ARM64 C objects/JNI library, and
passed a second idempotent patch invocation. Its encoder, decoder, weights and
header files match the compiled candidate. Verification used the unchanged local
Git cache only as clone transport; the actual CMake file retains the upstream
URL and requires no staged prepatched source override. Evidence:
`/tmp/mopvox-phonon-cmake-clean-verify.log`.

## Allocator purge seam, inspection only

The installed Android NDK 27.2 `malloc.h` exposes `mallopt(M_PURGE, 0)` to return
unused allocator pages, available from API 28 (Mopvox minimum is API 30).
`malloc_trim` is not the Android API in that header. A future measured experiment
could call `mallopt(M_PURGE, 0)` at the end of
`Java_mopvox_Phonon_nativeClose`, after `p2_engine_close`, `free(h->bin)` and
`free(h)`, then check its return value and unload/next-load timing. This is a
process-wide allocator purge, not a way to free live model allocations or reset
VmHWM. It cannot reduce an earlier active-inference peak. No purge call was added
to the delivered APK; Android's observed retention must justify any such change.
`M_PURGE_ALL` is a separate API-34 operation and is not needed for this seam.

John's goal is approximately 350 MB; he accepted a desktop result around 358 MB.
The phone harness deliberately retains the raw 350 MB reference and records the
actual numbers. An OVER result is informational, not a model-disable rule or an
automatic rejection of his human acceptance. Android overhead remains unknown.


## WAV parser and mapped-object diagnostics, 2026-12-01

The corrected APK is `~/syncthing/mopvox/mopvox-asr-memory-wavfix-2026-11-30.apk`
(95,302,393 bytes), SHA256
`48f9fe5cc49849b1cacb6773b8fd9e23d420eacf4755c8806814440acef8b342`.
Core tests and app Kotlin compilation executed; build passed in 54 seconds
(`/tmp/mopvox-wav-smaps-fix-build.log`). Its Phonon and ORT shared libraries are
byte-identical to the prior APK; this fixes loading and observation, not active
model RAM.

WAVE_FORMAT_EXTENSIBLE is parsed as unsigned 65534 with the full PCM/IEEE-float
subtype GUID validated. PCM 8/16/24/32 and float32 are supported. The actual
previously failing extensible-float input decoded to 573,440 samples exactly
matching libsndfile, including every FP32 bit. Unknown GUIDs and partial frames
are rejected. Input name, hash and header are saved before decoding errors.

At empty, loaded, first warm decode, settled close and final close phases,
`mapped_objects` records smaps totals and the top 24 mapped objects by RSS,
including PSS/private/shared/swap metrics. It never subtracts mappings from the
whole-process measurement. Reused-case process indices label stale lifetime HWM
as prior-run scope; the current sampled RSS remains usable. ABOVE 350 MB is a
reference result, not a recognition failure or keyboard-disable policy.

The already authorized Nemotron config seam is opt-in: only
`runtime.memory_profile=low` disables arenas and memory patterns, uses device
initializer allocation and four threads. Within low, `runtime.prepacking=true`
can retain prepacking; otherwise it is disabled. Original unmarked bundles keep
existing options. The optional separate trial arm remains disabled without its
complete payload/config; its evaluated candidate did not preserve the original
full-take hearing, so no replacement or under-350 claim is made.

The ten WAVfix source/test/report files match the compiled staging tree byte for
byte in actual Mopvox. The pending Handover and Parity sources/tests are unchanged.


## Compact payload and resident-paging phone trial, 2026-12-01

Install `~/syncthing/mopvox/mopvox-asr-compact-2026-12-01.apk`, 95,308,201 bytes,
SHA256 `c72605acaac30fb153cd580b2f5fd003858bae29978c31419d73a832b3ff073a`.
The core test task, core/app Kotlin compile tasks and ARM64 CMake/JNI tasks all
executed; build passed in 1 minute 45 seconds. Log:
`/tmp/mopvox-asr-compact-2026-12-01-build.log`.

The separate synced model directory is
`~/syncthing/models/phonon-2.5-english-c-compact`. Its weights.bin is 187,133,380
bytes, SHA256 `4745eab352b8f4c24ee84fabb5d6a86bed07ec7b113c47b633220064e6d98045`.
SOURCE.json and SHA256SUMS were regenerated by the durable converter, checked
after copying, and a destination replay through the normal C loader returned two
nonempty identical texts/token sequences. Original lineage is preserved in
SOURCE-LEGACY.json. This is lossless storage conversion of the same checkpoint.
The live model directory and IME defaults remain unchanged.

New cases use the compact payload, packed decoder, CNN block 16 and attention
query block 64, with every key/value and the full utterance context retained:

- **RAM · Phonon compact + read:** buffered storage reads; the compact payload
  remains in private process memory. Native full-30-second reference: 229,130,240
  bytes peak RSS, three load/decode/close cycles and six exact reference outputs.
- **RAM · Phonon mmap resident paging:** owned file mmap, code cache off, and
  `P2_EVICT_WEIGHTS=1`. Inward page-aligned weight spans are advised away after
  validation/GEMM; decoder/scales/index data remain. Paging is rejected for
  heap-buffer loading or expanded-code caching. The harness records requested,
  effective, page size, advice calls/bytes, failures and last errno. A paging run
  requires effective=true, calls>0 and failures=0.

Resident paging native peaks were 37,007,360 bytes for six seconds and
65,343,488 bytes for 30 seconds, zero swap. Both had three same-process lifecycle
cycles; all six token and non-timing result sequences matched the prior compact
reference exactly. **These are process resident-set measurements.** MADV_DONTNEED
drops mapped residency but can leave the file pages in OS cache. The APK reports
model file-cache residency as unknown, keeps physical-RAM acceptance unproven, and
does not claim that paging compressed the model or freed equivalent total
physical memory. Android's process result is still pending the human run.

Use **Mopvox → ASR memory cycles**, choose **record-2-first-6s.wav**, select the
compact-read case, then **Run ASR memory cycles → Run cycles**. Finish all three
cycles and Close; repeat the exact file with resident paging. Do both again with
**record-2-first-30s.wav**. The native six-second fixture and phone six-second WAV
decode to the same 96,000 FP32 samples at 16 kHz. Compare the input SHA, repeated
text, elapsed time, RSS/PSS/swap, mapping objects and settled close memory.

Twenty owned source/test files match the compiled staging tree byte for byte;
the hash list is `mopvox-compact-source-2026-12-01.sha256`. Removing only the ASR
runtime JSON diagnostics restores EngineHost's original f1f661... hash, including
the pending worker/handover code. Handover and Parity sources/tests are unchanged.
No decision lifecycle was changed.

The pinned build applies six patches reproducibly. Because later patches alter
earlier hunk context, the helper compares exact source trees against clean pinned
patch-stack prefixes rather than reversing individual hunks. A fresh checkout
automatically applied the full stack and compiled all ARM64 targets/JNI; a
second invocation was idempotent. A three-patch legacy prefix upgraded cleanly;
an unrelated source edit was refused without mutation. Logs:
`/tmp/mopvox-compact-clean-build.log` and `/tmp/mopvox-prefix-proof.txt`. The actual
CMake file keeps the upstream URL/pin; the clean proof only substituted the
unchanged local Git cache as clone transport.
