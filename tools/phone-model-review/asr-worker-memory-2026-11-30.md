# Desktop ASR worker memory, November 30

This measures the real `TranscriptionService`, using the root executable's
mimalloc allocator, without decisions or desktop delivery. Phonon uses the
original Fermion bundle and its existing six-second segmentation, including
when replaying longer recordings. No weights or capture policy changed.

**John accepted the measured 357.9 MB longer-take peak:** "358 counts" and
"It was an arbitrary load". The original 350,000,000-byte numeric gate remains
visible in the raw probe report; its FAIL at 357.9 MB is not a recognition
failure or a rejection of the result. Working recognition and unload matter.
Android whole-process acceptance remains pending.

## Worker ownership and unload

Phonon and Nemotron now retain the worker's join handle. Explicit shutdown
queues a stop and waits for model release before a different engine can start.
A startup timeout retains that handle and requests shutdown; another model
cannot load while the timed-out worker is still loading. Idle expiry checks
the job queue under the mutex used during enqueue, preserving accepted takes.

After dropping the model, the worker returns unused pages from both allocators:
`malloc_trim(0)` for ORT/system allocations on GNU Linux and `mi_collect(true)`
for the root Rust allocator. These release unused pages, not live model data.
The decision service is unchanged.

## Measured Phonon results

Three cycles in one process, two transcriptions per cycle, explicit shutdown
and another memory observation after 500 ms:

| Real desktop worker case | Peak RSS plus swap | RSS after unload | Outcome |
|---|---:|---:|---|
| Six-second WAV | 312,311,808 B | 28.3 / 28.7 / 28.4 MB | Below numeric 350 MB target |
| Six-second WAV, idle expiry between takes | 314,707,968 B | 31.4 / 28.1 / 28.1 MB | Below numeric 350 MB target |
| Thirty-second WAV, existing six-second windows | 357,900,288 B | 23.7 / 23.9 / 24.0 MB | Accepted by John despite numeric target miss |

All observations had zero swap. All six ordinary six-second transcriptions
matched the installed executable's raw transcript exactly. All six idle/reload
transcriptions also matched. All six longer-take transcriptions matched one
another. The phone C engine's whole-take output is a separate comparison;
this Rust adapter keeps its existing segmentation.

The idle test used a one-second idle setting and waited 2.2 seconds between
takes. Its phase log records three idle unloads, six successful loads and
three explicit unloads. During idle waits RSS fell to 33.6 / 28.1 / 28.1 MB.
Ordinary six-second shutdown took 7–8 ms. Cold calls took 2.27–2.55 seconds
including load; warm calls took 1.75–1.84 seconds. These were measured during
concurrent model research, not a controlled throughput comparison.

Measured executable SHA256:
`3eabdfcb2adb989d1a1ef00b693d9e0e35453a6bcff40e6fb4a7cf975d462cbd`.
The current source labels a waited second take "after wait", instead of
"warm"; that presentation change does not affect these measurements.
Sixty root tests passed, one private paced replay was ignored.

Original installed Nemotron, with its unchanged normal runtime settings, also
completed three clean ten-second cycles: **771,977,216 bytes peak**, zero swap,
all six transcripts identical. Shutdown took 117–140 ms; settled RSS was
47.6 / 48.9 / 52.9 MB. This establishes the same application unload boundary
for Nemotron; it is not a low-memory candidate result. Private report:
`/tmp/transcrust-asr-worker-20261130/nemotron-original-10s/asr-memory.json`.

The earlier standalone Rust probe retained 107–109 MB after drop. The worker
measurement includes the allocator purge and demonstrates lower post-unload
RSS through the application boundary. No Rust decoder rewrite was needed.

A read-only follow-up identified another possible Rust saving: its seven
decoder matrices expand 13,144,622 bytes of mapped INT6 data into 69,813,760
bytes of FP32 tables. Bounded 640-value row reconstruction could precede the
existing dot products in `crates/phonon/src/decoder.rs`, with descriptors from
`weights.rs`. This remains unimplemented and unmeasured; the accepted result
did not require another runtime path.

## Reproduce and inspect

The command runs the actual desktop worker and keeps transcripts outside the repo:

```bash
nix develop -c cargo run --release --bin transcrust -- --asr-memory ~/syncthing/models/phonon-2.5-english-native /tmp/transcrust-phonon-memory-20261129/clip-6s.wav /tmp/transcrust-asr-worker-review 3
```

`--asr-memory MODEL_DIR WAV OUTPUT_DIR [cycles=3]` also supports Nemotron.
`TRANSCRUST_ASR_MEMORY_IDLE_SECS=1 TRANSCRUST_ASR_MEMORY_WAIT_MS=2200` exercises
idle release and reload. These variables affect only this probe; its report
records them.

The sampler reads RSS/PSS from `smaps_rollup`, kernel RSS high water mark and
swap from `/proc/self/status`, every 10 ms. The numeric gate uses the larger
of sampled RSS+swap and maximum RSS/HWM plus maximum swap. Missing metrics
are errors. Final PASS/FAIL is written after joining the sampler; incomplete
reports have no verdict. After John's clarification that this is an approximate
target, exceeding the reference is reported without failing the command.
Recognition or measurement errors still produce a nonzero exit. The historical
357.9 MB run used the earlier strict exit behavior; its raw report is retained.

Private inputs, transcripts and phase logs:
`/tmp/transcrust-asr-worker-20261130/` and
`/tmp/transcrust-phonon-memory-20261129/`. These are trial evidence, not repo
fixtures. Recreating the WAV requires the original private recording.

## Phone gate

The phone uses the C runtime, rather than this Rust adapter. Its lossless
packed-decoder and blocked-subsampler results are in
[the native whole-take report](phonon-subsample-memory-2026-11-30.md).
Its 308.4 MB native 30-second peak excludes Android's JVM/UI overhead.

Delivered APK: `~/syncthing/mopvox/mopvox-asr-memory-2026-11-30.apk`,
95,291,605 bytes, SHA256
`e0d05a71154d06a088e70f197c8f6600a76915848fba9232453c1e760d3abe6d`.
Open Mopvox → **ASR memory cycles**, choose a spoken WAV, select
**RAM · Phonon live packed + read**, then run the cycles. Android whole-process
memory, unload retention and recognition require the person holding the phone.
The harness uses three cycles in one PID and does not count process termination
as unload.
