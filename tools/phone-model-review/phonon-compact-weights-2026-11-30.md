# Phonon 2.5: lossless compact C weights

The converted C payload falls from **255,253,016 to 187,133,380 bytes**, saving
**68,119,636 bytes**, with unchanged represented weights. All 216 acoustic
matrices, their int8 weight codes and actual x86 GEMM outputs passed exact parity.
All twelve 6/30-second speech token sequences matched the existing C model.
Native ASR-only peaks were **199.9 MB /240.3 MB**, including the complete read
buffer; these are desktop probe results, **not Android process acceptance**.

## Source and storage contract

Source is the existing installed `~/syncthing/models/phonon-2.5-english-c` bundle,
with original Fermion container SHA256
`c57119c0f04756932acc1d60d90506346e3708d69f00e654084acc7fe507fe27` recorded in
its manifest. The original bundle remains unchanged. No download or model
quantization occurred. Existing license, tokens and auxiliary files are copied.

The old C representation uses two sign bits and one high-magnitude flag bit for
each of 603,979,776 five-value weights. The new representation keeps the same
five values, storing five base-three signs per byte and flags only for nonzero
signs. It retains float lo/hi values, float tensors and int8 tables byte-for-byte.
It is larger than the original Fermion container because it retains the C
model's tensor layouts, block indexes and auxiliary tables.

[`compact_phonon_weights.py`](compact_phonon_weights.py) writes the distinct
`phonon-2-c-compact-v1` format. An older loader rejects this metadata instead of
mistaking compact bytes for legacy planes. Each five-value tensor has:

- `dtype: five_value_compact`, original `[K,N]`, and unchanged lo/hi arrays.
- A panel-major sequence of blocks: 16 output columns, then consecutive 256-input
  blocks. All actual tensors have K divisible by 256 and N divisible by 16;
  other shapes are rejected by this version.
- Each record starts with 820 bytes containing 4096 base-three sign codes,
  least-significant trit first, in `[k,16]` order. Codes0/1/2 mean negative/zero/
  positive. The final byte has one real trit and four zero padding trits.
- Immediately following are LSB-first high-magnitude flag bits for `sign!=zero`,
  in the same order. Flags are selected by sign code, including when lo is zero;
  they are never selected by dequantized value or rounded int8 code.
- An aligned little-endian uint32 offset index, relative to the tensor's compact
  data, with a final sentinel. Across all matrices this takes 590,688 bytes.

The loader validates shape, ranges, alignment, monotonic offsets, sentinel,
valid trit bytes and exact flag length before use. It decodes one bounded block
into 1024 legacy sign bytes and 512 flag bytes on the worker's stack. The existing
SIMD packer then runs on that local block with shifted lo/hi vectors. Float GEMM
accumulation and ARM integer-dot-product kernels remain unchanged. KC1024 int8
packing simply consumes four blocks, preserving its existing quad/column layout.
A tiny model-independent lookup table removes per-element division and bit
packing; the loader reuses it for validation.

The optional whole-model int8 code cache still uses that block packer. It is
disabled for memory tests because it can allocate roughly 604 MB; this work does
not disguise that expansion. ARM64 compile covers the code-cache path, while
actual device int8/code-cache parity remains a separate phone gate. The
allocation-failure scalar fallback decodes only the requested bounded block.

## Validation and native memory

The Python converter exhaustively checks every sign and nonzero flag. The
native [`phonon_compact_parity.c`](phonon_compact_parity.c) independently compares
all 603,979,776 signs/nonzero flags, lo/hi values and derived int8 codes against
the original, then compares the real exact-mode GEMM output for all 216 matrices.
All passed before and after the lookup-table optimization.

The staged engine includes the existing packed decoder and blocked CNN
subsampler. It does not include the parallel attention-workspace experiment.
Three cold load/decode/decode/drop cycles per complete input used four threads,
`P2_CACHE_CODES=0`, `P2_PACKED_DECODER=1`, `P2_SUBSAMPLE_BLOCK=16`, and read-buffer
model loading. Thus the complete 187 MB input allocation is included; the result
does not rely on discarding mapped weight pages.

| Whole input | Peak process RSS | After close | After explicit glibc trim | Token parity |
|---|---:|---:|---:|---|
| 6 s | 199,933,952 B | 12.6–12.8 MB | 4.6 MB | All 6 exact |
| 30 s | 240,308,224 B | 16.4 MB | 6.1 MB | All 6 exact |

All observed swap counters were zero. Load was 0.20–0.22 seconds. Observed decode
times were 0.80–1.05 seconds for 6 seconds and 2.88–3.84 seconds for 30 seconds.
Another attention trial overlapped part of this run; those times are diagnostic,
not a clean speed ratio. The same original-weight CNN engine previously peaked
at 268.0 MB / 308.4 MB, consistent with the 68.1 MB payload reduction. The ARM64 API 30
NEON shared library compiled and linked successfully; execution on Android is
still required. [Public scalar data](phonon-compact-memory-2026-11-30.json).

## Rerun and retained files

Apply [`phonon-compact-weights.patch`](phonon-compact-weights.patch) to the pinned
C source after the existing packed-decoder and blocked-subsampler patches. It
changes only `blas.c`, `blas.h`, `phonon2.h`, `tensor_ops.c` and `weights.c`.
No `encoder.c` edit or full-model float/sign-plane expansion is introduced.

```sh
tools/ultra-export/.venv/bin/python tools/phone-model-review/compact_phonon_weights.py \
  --src ~/syncthing/models/phonon-2.5-english-c \
  --dst /tmp/phonon-2.5-english-c-compact-replay
```

The converter refuses an existing or in-repo destination. `COMPACT-WEIGHTS.json`
contains source/output hashes and every matrix's dimensions, block count,
nonzero count and exhaustive equality result. The proven output SHA256 is
`4745eab352b8f4c24ee84fabb5d6a86bed07ec7b113c47b633220064e6d98045`.

Stage/build/probes live under `/tmp/transcrust-phonon-compact-20261130/`:
`source/`, `build/`, `phonon-2.5-english-c-compact/`, `compact-parity`,
`memory-probe`, `libphonon2-compact-arm64.so`. Link the two checked-in C probes
against the staged archive. The memory probe accepts `MODEL WAV 3 mem`; keep
its raw JSONL outside the repo because it includes speech. Public parity results
are in `parity-lut.json`, public scalars in the linked JSON; private speech
results remain in `compact-lut-6s.jsonl` and `compact-lut-30s.jsonl` under `/tmp`.
After human review, accepted household evidence belongs under
`~/syncthing/transcrust-work/`. No original/installed payload was changed or
deleted, and no phone default was switched.
