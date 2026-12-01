# Phonon: opt-in mapped-weight residency trial

The frozen paging patch preserves all observed 6/30-second tokens and reduces
the standalone ASR process's peak **RSS** to **37,007,360 / 65,343,488 bytes**.
This is a resident-set result, **not a claim of roughly 350 MB total physical
RAM**. Discarding mapped pages can leave their data in the OS file cache. The
phone APK labels physical memory unknown; its whole-process human gate remains
open. See [the delivered phone trial](asr-memory-phone.md).

## Frozen implementation

[`phonon-mmap-weights.patch`](phonon-mmap-weights.patch), SHA256
`8eadfd68874d7179055421617edad7db3820467a92454ceddbba0365372f6476`,
applies after the packed-decoder, blocked-subsampler, compact-weight and blocked-
attention patches to MIT `eschmidbauer/phonon-2-c` revision
`c4b860f6ad745369d6f21599d6e23d381c1fcc7a`. It changes only `phonon2.h`,
`weights.c` and `tensor_ops.c`. No weights, floating-point operations, capture
boundaries, normalization or attention context are changed.

`P2_EVICT_WEIGHTS=1` enables the trial. It requires the loader's **own read-only
file mapping**, with `P2_CACHE_CODES=0`. Heap/read-buffer loading and whole-model
code-cache combinations are rejected before validation/allocation. The normal
unset/zero path is unchanged. No retained file descriptor, prewarming,
`MADV_PAGEOUT`, physical-cache reclamation mode or cache-query phone API was
added to this frozen version.

The loader records at most two validated mapped ranges per encoder matrix:
legacy sign/flag planes, compact block payload, or a dense/int8 matrix. It keeps
partial boundary pages, scales, compact indexes and decoder tables hot. Ranges
are aligned inward using the actual system page size, including 16 KB pages.

Eviction happens after each matrix's compact-format validation during load,
and after both matrix-dispatch functions return from GEMM. The pool's acquire
join has completed before those returns. Thus no current kernel is still
reading the operand, and the mapping remains valid for later reads. Load-time
eviction matters: compact validation otherwise touches the entire file before
the first encoder operation.

The seven-field snapshot API is unchanged from the delivered build:
`p2_model_paging_stats(p2_engine_model(engine), &stats)`, returning `requested`,
`effective`, `page_size`, `advice_calls`, `advised_bytes`, `failures`, and
`last_errno`. Counters use atomic accesses; callers query a live engine before
close. A failed advice syscall is observable and invalidates the probe verdict.

Linux documents page alignment and the resident-set effects of
[`MADV_DONTNEED`](https://man7.org/linux/man-pages/man2/madvise.2.html). Applying it
to private anonymous heap pages can zero their contents; the owned-file guard
is therefore a correctness requirement, not just a performance preference.

## Measured native proof

Same original Phonon 2.5 compact payload, four threads, packed decoder enabled,
16-row subsampler blocks, 64-query attention blocks, code cache off. Each input
completed **three load/decode/decode/close cycles**, with no forced allocator
purge. The native probe samples RSS/PSS/HWM/swap every 10 ms and records faults,
I/O and effective paging state at each phase.

| Input | Peak RSS | Observed decode seconds | RSS after close +500 ms |
|---|---:|---:|---:|
| 6 seconds | **37,007,360 B** | 0.999–1.163 | 12,263,424–12,271,616 B |
| 30 seconds | **65,343,488 B** | 4.726–5.293 | 38,768,640–38,772,736 B |

All swap observations were zero. All twelve takes matched reference token
IDs, emission frames, durations and every result field except elapsed seconds.
Six-second reference: compact LUT replay; 30-second reference: combined compact
and blocked-attention replay. The latter read-buffer arm previously peaked at
229,130,240 bytes and decoded in 2.762–2.802 seconds. That comparison changes
both loading policy and residency policy; it does not isolate the cost of one
syscall. Paging is a memory/latency trade-off, not a demonstrated speed win.

Every load reported effective paging, 218 initial advice calls and zero advice
failures. Each six-second decode added 222 calls; each 30-second decode added
241, including the repeated subsampler projection blocks. The first six-second
decode added **8,089 minor /0 major faults and 0 read bytes**. The first
30-second decode added **20,953 minor /17 major faults and 22,462,464 read
bytes**. These runs were neither an entirely cold-storage test nor an entirely
warm-file-cache test. Do not infer cold FUSE performance from them.

Checks also passed:

- inward-span boundaries at 4 KB and 16 KB, partial/full pages and invalid
  outside/overflow ranges;
- heap bytes unchanged after rejecting read-buffer paging; cache conflict
  rejected before any advice;
- deliberately invalid advice produces one recorded failure/`EINVAL`, null
  verdict and nonzero probe exit;
- ARM64 Android API 30 compilation of weights, tensor dispatch, encoder and
  NEON dot-product BLAS, matching the app's minimum SDK. The phone build
  separately compiles/links its actual JNI library.

A separate read-only ownership/concurrency review found no blocker. The frozen
patch was not changed after the phone team copied its recorded hash.

## Physical-memory limitation

The low RSS numbers omit clean model pages no longer mapped into this process's
page tables but still resident in the file cache. No simultaneous cache/RSS
physical-peak proxy was established, so **physical peak remains unproven**.
Raw early probe records use `pass` for their resident-set verdict; the current
probe labels it `resident_set_pass` and leaves `physical_budget_pass` null.

A bounded research-only [`file_cache_probe.c`](file_cache_probe.c) was already
ready at closeout. It creates a `PROT_NONE` observation mapping and calls
[`mincore`](https://man7.org/linux/man-pages/man2/mincore.2.html) without reading
model data. A later post-replay snapshot found **143,941,632 bytes** cached out
of the 187,133,380-byte file. This is a changing post-replay snapshot, not the
ASR process's cache usage at peak, and must not be added to a differently timed
RSS sample as an exact total. It confirms why RSS alone is insufficient.

The observer conservatively reports cache residency unknown for files not
owned by its effective UID, because permission-limited residency reporting may
be masked. No observer/cache API or physical-reclaim option was integrated into
the delivered phone build. No global cache flush was performed.

## Reproduce and retained evidence

Source/build, raw private JSONLs, diagnostics and ARM64 objects remain under
`/tmp/transcrust-phonon-paged-20261130/`. No model payload is duplicated there.
Private `paged-6s.jsonl`/`paged-30s.jsonl` include speech and remain outside Git.
The generic native probe is
[`phonon_mmap_memory_probe.c`](phonon_mmap_memory_probe.c); safety tests are
[`phonon_mmap_guards.c`](phonon_mmap_guards.c).

After applying the frozen patch to the combined source and building its static
library, compile the probe against that header/archive. One replay command:

```sh
P2_EVICT_WEIGHTS=1 P2_PACKED_DECODER=1 P2_SUBSAMPLE_BLOCK=16 \
P2_ATTENTION_QUERY_BLOCK=64 P2_CACHE_CODES=0 P2_THREADS=4 \
  /tmp/transcrust-phonon-paged-20261130/memory-probe \
  ~/syncthing/models/phonon-2.5-english-c-compact \
  ~/syncthing/mopvox/phonon-trial/audio/record-2-first-30s.wav 3 mmap \
  > /tmp/phonon-paged-replay.jsonl
```

The public patch and diagnostics do not install or select a model. The delivered
APK exposes a separate resident-paging trial; the live default stays unchanged.
