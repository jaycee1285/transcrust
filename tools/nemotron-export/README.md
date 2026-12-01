# nemotron-export

NVIDIA's `nemotron-speech-streaming-en-0.6b` (`.nemo`, pinned `ebe59e5a`) → the ONNX layout transcrust
and mopvox load, by NeMo's own exporter. One checkpoint gives every chunk: right context 6 is 560 ms,
13 is 1120 ms (left context 70 in both).

1. `export_nemotron.py --nemo <.nemo> --right 13 --out build/r13`: fp32, I/O identical to the installed asset.
2. `pointwise_rewrite.py`: the 48 pointwise (1×1) Conv1d layers become Transpose→MatMul→Add→Transpose
   (fp32 max diff 3e-7, `pointwise_verify.py`). NeMo exports them as Conv, which the int4 quantizer skips:
   303 MB at fp32.
3. `pointwise_quant.py` / `quantize_nemotron.py`: MatMulNBits int4, block 128, asymmetric (the installed
   asset's recipe). Decoder fp16 with fp32 I/O.

Result (11-25): 371 MB vs 448 MB installed, words identical on a 68 s take but for one soft "of",
stream 6% faster. Study: `~/syncthing/transcrust-work/quant-study-11-24/`.

### Compact the streaming positional table (2026-11-29)

The newer Aug export's **42,159,833-byte graph** contains a single 40,955,904-byte
FP32 relative-position constant, `[1,9999,1024]`. It precomputes positions for
5000 encoder frames in either direction. A 1120 ms streaming chunk uses 14
current frames plus the fixed 70-frame channel cache: only 167 centered rows.
`compact_positions.py` retains those exact FP32 rows and changes the two center
constants. It leaves all acoustic/decoder weights and their external-data
offsets byte-identical. The graph becomes **1,888,700 bytes**, saving 40,271,133
bytes from the bundle before the small provenance sidecar. This removes unused
rows rather than changing their precision or moving them into the weights file.

The output is deliberately a **streaming-only variant**, with a maximum of 14
post-subsampling current frames. Rust and Kotlin both send at most 121 mel
frames (112 new + 9 frontend context); the 560 ms shape and shorter final chunks
also fit. Do not use the variant for whole-recording encoder calls. A dynamic
bounds-check Gather rejects any request needing more positions. A plain shorter
Slice is unsafe because it clips; even Range followed by Gather is unsafe here
because ORT optimizes that pair back into Slice. The explicit independent guard
has been exercised with default ORT optimization enabled.

From this directory, with the existing export venv:

```bash
.venv/bin/python compact_positions.py \
  --src ~/syncthing/models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4 \
  --dst /tmp/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4-compact
.venv/bin/python verify_compact_positions.py \
  --src ~/syncthing/models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4 \
  --candidate /tmp/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4-compact
```

The tools refuse an existing destination or an unrecognized table/layout. The
14-frame default is for the 1120 ms graph; `--max-encoded-frames 7` can specialize
a separately exported 560 ms graph. Changing the crop does not change the
checkpoint's attention-context recipe or convert a 1120 ms export into 560 ms.

Validation: ONNX checker; 23 deterministic zero/random recurrent chunks, with
independent 1120/560-shape cache sequences reaching the full 70 frames and final
tails down to 10 mel frames. Every encoder output, encoded length and next-cache
tensor was **bit-identical**. An oversized 128-mel-frame request was rejected by
the guard. Unchanged payload files passed SHA256 equality. See
[`compact-positions-2026-11-29.json`](compact-positions-2026-11-29.json).
The paired desktop run showed no inference speed improvement (2.131 vs 2.144 s
over those chunks); this is a storage reduction, with phone load/RAM and live
dictation still requiring the normal phone smoke.

### Original installed checkpoint memory trials (2026-11-30)

These are separate from the newer Aug export above.
[Original identity, lower-bit failures, working Q4 control and rerun](original-memory-2026-11-30.md).
[FP32 activation/prepacked Q4 follow-up](fp32-control-2026-11-30.md).
The original remains installed; no tested candidate reached roughly 350 MB with
unchanged full-take hearing. Private speech and model payloads stay outside the repo.
