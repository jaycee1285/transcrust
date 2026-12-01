# Phonon attention workspace and combined compact-weight trial

The C engine can now compute bounded batches of attention queries while keeping
every key, value and relative-position entry. This changes allocation and
scheduling, not the context seen by an attention row. Whole-row softmax and
the existing GEMM accumulation kernels are unchanged.

[`phonon-blocked-attention.patch`](phonon-blocked-attention.patch) applies to
the pinned C engine after the packed-decoder and blocked-subsampler patches.
`P2_ATTENTION_QUERY_BLOCK=64` bounds query batches. Unset/zero retains the
reference allocation. The setting is captured with workspace sizing, so a
workspace cannot be sized from one value and then used with another.

## Native results

Same original checkpoint, four threads, buffered model read, packed decoder,
16-row subsampler blocking, 30-second speech, three load/decode/decode/close
cycles in one native process. No Python, Android, decisions or UI is included.

| Configuration | Peak process RSS | Swap | Speech output |
|---|---:|---:|---|
| Legacy 255.3 MB C bundle, reference attention | 308,404,224 B | 0 | Reference |
| Same bundle, 64-query batches | 297,193,472 B | 0 | All six outputs exact |
| Lossless 187.1 MB compact bundle, 64-query batches | **229,130,240 B** | 0 | All six outputs exact |

Exact comparisons include text, word/segment timestamps, token IDs, frames and
durations; elapsed timing fields are excluded. The combined case decoded in
2.762–2.802 seconds. Its ordinary post-close RSS was 38.86 / 38.88 / 38.88 MB,
stable across cycles, without a forced allocator purge. A different allocation
pattern can retain more unused pages after close despite reducing active peak;
this is not a claim that Drop returns RSS to its initial baseline.

A paired replay of the actual 49.72-second phone input through the same native
binary gave 301.7 MB with reference query allocation and 294.0 MB with batches.
Both outputs and token sequences matched. Decode times were 4.94/4.87 seconds
and 5.29/4.55 seconds respectively; no reliable speed gain is asserted.

The C engine's existing segmentation and encoder chunk policy are unchanged.
Its default encoder may chunk sequences beyond 500 encoded frames. The trial
does not add cuts or claim full-recording attention where the reference already
uses those chunks. The complete 30-second comparison remains within a single
full-attention window.

## Numeric proof

[`phonon_attention_parity.py`](phonon_attention_parity.py) compares two separately
built shared libraries using deterministic synthetic mel tensors. Fifty-four
complete encoder comparisons were bit-identical for 7–5001 mel frames, with
query batch sizes 1, 31, 32, 64, 128 and the reference path where applicable.
Three additional comparisons explicitly disabled the reference's automatic
encoder chunking: all **626 queries** retained all keys/values, with batch
sizes 31, 64 and 128, again bit-identical. This exercises query tails and global
relative-position indices, rather than relying only on aligned batch sizes.

These are x86 exact-kernel results. Android's NEON int8 execution and whole-app
memory remain separate gates. The compact weight representation has its own
exhaustive code/value and matrix-GEMM parity proof in
[the compact-format report](phonon-compact-weights-2026-11-30.md).

## Reproduction and retained files

Build the C source with CMake after applying the patches. For the combined
case, also apply `phonon-compact-weights.patch` and generate the separate bundle
using `compact_phonon_weights.py`; never overwrite the legacy model.

```sh
P2_PACKED_DECODER=1 P2_SUBSAMPLE_BLOCK=16 P2_ATTENTION_QUERY_BLOCK=64 \
  /tmp/transcrust-phonon-combined-20261130/memory-probe \
  /tmp/transcrust-phonon-compact-20261130/phonon-2.5-english-c-compact \
  ~/syncthing/mopvox/phonon-trial/audio/record-2-first-30s.wav 3 mem
```

Redirect speech output outside the repository when rerunning. Private JSONL
results are in `/tmp/transcrust-phonon-attention-20261130/` and
`/tmp/transcrust-phonon-combined-20261130/`. Synthetic parity logs and source/build
copies are retained there too. Public source and scalar results are in this
directory. No source model or previous trial was deleted.

## Phone status

The earlier phone build still measured approximately 500–560 MB active RSS;
its [returned measurements](phone-asr-memory-2026-11-30.md) are not superseded by
this native result. The WAV-reader repair APK is a diagnostic fix, not this
memory trial. Compact/batched phone integration is now delivered separately:
`~/syncthing/mopvox/mopvox-asr-compact-2026-12-01.apk`, 95,308,201 bytes,
SHA256 `c72605acaac30fb153cd580b2f5fd003858bae29978c31419d73a832b3ff073a`.
Core tests passed; core/app Kotlin and ARM64 C/JNI recompiled. A clean pinned
checkout also compiled the complete six-patch stack, and its second patch-helper
invocation succeeded without changing the source again.

The model is delivered at `~/syncthing/models/phonon-2.5-english-c-compact/`;
all ten delivered-file checksums passed. Its normal C loader replay produced
two nonempty, identical token sequences. Live defaults and the old C bundle
remain unchanged.

Open **Mopvox → ASR memory cycles**, select the same six-second WAV for
**RAM · Phonon compact + read** and **RAM · Phonon mmap resident paging**,
then repeat with the same 30-second WAV. Both use compact weights and query
batches; only the latter drops clean mapped weight pages after use.

The frozen resident-paging patch separately measured 37,007,360 / 65,343,488
bytes native RSS for six/30 seconds, over three cycles each, with zero swap,
zero advice failures and all twelve speech/token outputs exact. Thirty-second
decode time was 4.73–5.29 seconds. Those are **process resident-set figures**:
the OS can retain the source weight pages in its file cache. This does not
establish a corresponding reduction in physical RAM. The phone build marks
physical-cache accounting unknown; its actual Android RSS, PSS, latency and
unload results still require the person holding it. No phone pass is inferred
from the native result.
