# Original Nemotron: packed weights and process memory

**No tested Nemotron variant meets the roughly 350 MB process goal with unchanged
hearing.** Lowering the original Q4 acoustic matrices to Q2 or Q3 produced blank
speech. The working Q4 control reduced the original worker's roughly 772 MB peak
to 436 MB in a native probe, but was slow without prepacking. A separate FP32/
prepacked Q4 candidate reaches roughly 468 MB at the original model's speed;
its complete-recording output differs by six word edits. It remains an
experiment, with no installed-model replacement or default change.

## Installed identity and byte accounting

The trusted source is
`~/syncthing/models/nemotron-speech-en-0.6b-onnx-1120ms-int4`, **not** the newer
`ebe59e5a` Aug checkpoint/export. Its exact local identity is recorded in
[`original-source-2026-11-30.json`](original-source-2026-11-30.json).
The published INT4 revision remains a provenance gap; an upstream pin is not
inferred from the installed directory name. The bundle retains NVIDIA's license
and notice. No weights were downloaded or trained for these experiments.

| Original component | Bytes |
|---|---:|
| Encoder graph | 1,181,479 |
| Encoder external data | 450,112,512 |
| Decoder graph + external data | 17,895,335 |
| Complete installed bundle | 469,348,202 |

The original graph is already small. Its FP16 relative-position table occupies
20,477,952 bytes in the external payload. The **42 MB graph** discussed in the
earlier export review belongs to the newer Aug FP32 export; those are distinct
installed identities. Exact centered streaming cropping removes unused rows
without changing retained values. This trial retains 112 new mel frames per
chunk, the original 1120 ms context recipe, and the explicit positional overflow
guard; a cropped variant is not a whole-recording encoder graph.

The source encoder has 217 Q4 MatMulNBits operators representing 532,938,752
weights, plus 77 convolutions representing 75,856,640 weights. Of those,
48 pointwise convolutions retain 75,497,472 FP16 weights. Together these contain
608,795,392 logical weights: even an ideal two-bit representation needs
152.2 MB before scales, zero points, other tensors, decoder and graph overhead.
The literal 160 MB bundle aspiration therefore requires aggressive precision
loss across most acoustic weights. The tested reductions did not preserve
recognition.

## What was changed

[`repack_original.py`](repack_original.py) keeps source Q4 linears byte-for-byte
when `--matmul-bits 4`; pointwise convolutions are rewritten to packed matrices.
Q2/Q3 linear experiments dequantize the installed Q4 matrices and requantize:
they are **cascaded Q4-to-lower-bit trials**, not quantization from a recovered
FP16 checkpoint. Pointwise weights come directly from the retained FP16 tensors.
The original files are read-only and untouched.

The working control uses original Q4 linears, Q4 pointwise matrices, cropped
streaming positions and a dynamic Q8 decoder. The decoder recipe is preserved in
[`quantize_original_decoder.py`](quantize_original_decoder.py): exact FP16-to-FP32
promotion, then per-channel QInt8 LSTM/MatMul/Gather. Its graph/data total falls
from 17,895,335 to 9,060,983 bytes. That is another quantization change, rather
than an exact whole-model transform.

Q3 storage uses standard ONNX byte operations to expand one Q3 operand into
MatMulNBits Q4 codes at execution. The helper preserves asymmetric zero points
and includes an activation-dependent scheduling barrier. An ungated full-model
profile found **49 expanded operands ready together**, explaining why a smaller
file need not reduce runtime memory. The gated FFN trial still returned blank
speech; full-model gated scheduling was not accepted as a production memory
proof. [Primitive and dependency evidence](q3-runtime-2026-11-30.md).

The core cache change copies returned channel/time caches into owned arrays
instead of allocating replacements each chunk. It validates lengths and avoids
copying an identity output onto itself. Exact short-take transcript parity was
preserved; measured peak savings were about 5.8 MB. Parent worker changes reclaim
system/mimalloc caches after model destruction, separately from model precision.

## Native results

The probe uses the actual core ASR path and root's mimalloc allocator. Its linked
static runtime explicitly reports **ORT 1.24.2**, build branch `rel-1.24.2`,
commit `058787c`; Python research uses ORT 1.24.3. All rows below used actual
10-second PCM-prefix WAVs, four inference threads and zero observed swap.
Each native probe row is a cold load followed by two complete decodes.

`lowmem` disables prepacking, CPU arena and memory pattern, enables device
initializers, and uses four threads. Tests also set
`MALLOC_MMAP_THRESHOLD_=131072 MALLOC_TRIM_THRESHOLD_=131072` to bound retained
glibc scratch. These are diagnostic process settings, not a promise about Android.

| Acoustic weights / decoder | Peak RSS, bytes | Hearing on two 10 s takes |
|---|---:|---|
| Original, actual normal desktop worker, 3 cycles | 771,977,216 | All six original outputs identical |
| FFN Q2 RTN; attention/stem Q4; PW4; original decoder | 363,302,912 | Both blank |
| FFN Q2 HQQ with fractional-zero correction; PW4 | 380,600,320 | Both blank |
| All linears Q3, PW4, Q8 decoder, ungated | 482,160,640 | Both blank |
| FFN Q3, attention/stem Q4, PW4, Q8 decoder, gated | 418,955,264 | Both blank |
| Original Q4 linears, PW4, Q8 decoder | 441,774,080 | Both match original exactly |
| Same Q4 control after cache reuse | 435,953,664 | Both match original exactly |

The working Q4/PW4/Q8 control is **329,885,080 bytes on disk**. All-linears Q3
is 264,846,694 bytes; gated FFN-only Q3 is 280,581,370 bytes. Disk sizes are
separate from process RSS, including runtime scratch and loaded frontend/decoder.
Export-only variants, including the additional pointwise-Q2 arm, were not speech
tested and are not evidence of either quality or failure.

The Q4 control decoded the 10-second take in 17.82/17.13 seconds after cache reuse;
gated FFN-Q3 took 28.28/27.60 seconds while producing nothing. These observed
timings include session build contention and are not isolated speed benchmarks.
After model drop and both allocator reclamation calls, control RSS was 37.1 MB,
gated Q3 37.8 MB. Working unload does not imply a small active model.

Earlier diagnostics read the **entire 143-second file** into a vector and then
truncated its length to 10 seconds. The retained capacity inflated short-take
memory. Those old peaks (original 779.2 MB, Q4/PW4 512.0 MB) are retained privately
as diagnostics and are excluded from the clean-prefix comparison above. An old
drop measurement of 517.1 MB fell to 29.1 MB after allocator reclamation; this
motivated the lifecycle fix, not a quantization success.

The actual normal desktop worker's original bundle returned to 47.6–52.9 MB
after three unloads, in 117–140 ms. Its separate report is the normal-app
lifecycle acceptance evidence, while candidate probes remain experiments.
[Worker evidence and rerun](../phone-model-review/asr-worker-memory-2026-11-30.md).

## Packing and numeric checks before rejecting Q3

Eight actual stem, FFN, attention and relative-position matrices were compared
to the dequantized original Q4 values. Q3 weight relative RMS error was
20.3–28.9%, with magnitude ratios 0.935–0.978 and cosine similarities
0.957–0.979. Source asymmetric zero points were exercised, rather than assuming
all original zero points equal eight. All 4,163,584 original scale blocks were
nonzero and above 3e-5, excluding the proposed FP16 small-scale clamp explanation.

Four actual source matrix kernels then ran through the **native linked runtime**:
dynamic Q3 unpack and static Q4 representations of those same Q3 values were
bit-identical. They matched the dense quantized-weight reference exactly for
FP32 and within relative RMS 0.000197–0.000210 for FP16. Their output error versus
the original Q4 operators was 23.6–26.1%. Thus the tested blank trials are not
explained by a code/sign/transpose/zero-point mapping error or the Python/native
runtime difference. This does not prove every possible lower-bit recipe fails.
The HQQ fractional-zero correction separately matched its dense weight reference
within RMS 3.48e-7; its full speech output was still blank.

## Faster working control and remaining limitation

The separate [FP32/prepacked Q4 trial](fp32-control-2026-11-30.md) preserves Q4
codes and promotes FP16 values exactly to FP32, but changes activation arithmetic
and inherits the PW4/Q8 changes. Prepacking plus accuracy level four restores
fast CPU execution. Ten/30-second outputs matched the working control, but the
complete 143-second take differed from the original by three substitutions and
three deletions over 198 original words, consistently on both repetitions.
That measures agreement with the original ASR output, not ground-truth accuracy.
A final full-take FP16 Q4/PW4/Q8 control produced exactly the same 195 words,
so no additional word differences arose from the FP32/prepacked route on this
take. Replacing Q8 with the original FP16 decoder reduced the original-relative
distance from six to three word edits, but raised peak to 496.4 MB and still
failed exact hearing parity. These remain separate inherited quantization gates.

Its full-take peak was 468,119,552 bytes versus the original's 752,300,032 bytes;
decode times were 28.58/29.04 versus 31.38/29.38 seconds. It returned to 35.6 MB
after reclamation. **It neither meets roughly 350 MB nor establishes unchanged
hearing.** No candidate was copied over the original or selected as a new default.
The literal 160 MB target is not worth promoting a model that returns blank text.

## Reproduction and retained evidence

All private speech, WAVs and raw reports remain under
`/tmp/transcrust-original-nemotron-quant/` or the separate FP32 trial directory.
After John's review, accepted household evidence belongs under
`~/syncthing/transcrust-work/`. Numeric kernels contain model data and likewise
stay outside the repo. This report and the source manifest contain no transcript.

Build the standalone probe using the existing project environment, then replay
the actual short prefix rather than truncating a long allocation:

```sh
nix develop -c cargo build --release --bin nemotron-memory
MALLOC_MMAP_THRESHOLD_=131072 MALLOC_TRIM_THRESHOLD_=131072 \
  target/release/nemotron-memory \
  /tmp/transcrust-original-nemotron-quant/nemotron-original-1120ms-q4-pw4-b128-q8dec \
  /tmp/transcrust-original-nemotron-quant/audio/record2-10s.wav \
  /tmp/nemotron-control-replay.json lowmem 0 1
```

The probe refuses a clipped long input, reports the resolved 112-mel-frame chunk
and runtime/tuning, requires memory fields to exist, and marks only completed
runs complete. Original source hashes are in the linked manifest; candidate
`QUANTIZATION.json`/`VARIANT.json` files retain exact payload hashes and sizes.
The model/export recipes and licenses remain available; no temporary payload,
original model or build output was deleted. See the
[cleanup ledger](../../decision-model-cleanup.md) before removing trial paths.
