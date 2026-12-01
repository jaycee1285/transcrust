# Phonon 2.5: lossless whole-take subsampler blocking

The original model now runs a complete 30-second take below the native
350,000,000-byte ASR process ceiling: **308,404,224 bytes peak RSS**, with zero
swap, over three load/decode/decode/close cycles. Text and token IDs, emission
frames and durations match the previous whole-take reference exactly.

This removes an allocation peak. It does not cut the audio or change attention,
model weights, normalization, quantization, VAD or the decoder's hearing.

## The allocation seam

The first CNN stage originally materialized
`[256, ceil(mel_frames/2), 64]` FP32 values: about 98 MB for a 30-second take.
Its following depthwise stage overlaps another roughly 25 MB before that first
buffer can be freed. Those temporaries dominated the failed 30-second peak.

The three stride-two 3×3 convolutions have a combined stride of eight mel
frames and a 15-frame receptive field. The patch reuses the original complete
subsampler on bounded input slices, retaining 16 projected output rows at a
time. Each slice starts on the global eight-frame stride grid and includes an
eight-mel-frame halo on each available side. Only the corresponding interior
rows are copied into the full `[ceil(mel_frames/8),1024]` output.

The input is a view into the **already normalized whole-take mel tensor**. It
never runs the audio frontend or per-feature normalization on a slice. The
complete reconstructed sequence then goes through the same full conformer
attention and final projection as before. A short final block and true recording
boundaries use the original convolution padding behavior.

Patch: [`phonon-blocked-subsample.patch`](phonon-blocked-subsample.patch), against
`eschmidbauer/phonon-2-c` revision
`c4b860f6ad745369d6f21599d6e23d381c1fcc7a` (MIT). It is independent of the
packed-decoder and optional Bark mixed-FFN patches. `P2_SUBSAMPLE_BLOCK=16`
enables the measured candidate; zero/unset selects the original allocation.

## Verification

The test-only [`phonon_subsample_parity.c`](phonon_subsample_parity.c) accesses
the pinned source's original static subsampler without adding an application
API. It compares the original and blocked implementations using deterministic
synthetic mel values:

- 41 input lengths from 1 through 3501 mel frames, including every short padding
  boundary, nonmultiples of eight and both sides of block boundaries;
- block sizes 1, 4, 8, 16 and 31: **205 subsampler comparisons bit-identical**;
- complete full-attention encoder outputs at 129, 265 and 3001 mel frames:
  **all FP32 values bit-identical**.

Actual speech replay used the original Phonon 2.5 C bundle and compared six
decodes per duration (two per loaded model, three cycles) with the previous
unblocked reference. Every text and token ID/frame/duration sequence matched.
The earlier packed-decoder change separately passed 32 synthetic decoder steps
covering 364,736 FP32 outputs/states/logits bit for bit.

## Native process memory

Four inference threads, original read-buffer model-loading policy, encoder-code
cache off, packed decoder enabled, no forced allocator purge. RSS/PSS sampling
runs inside the standalone C ASR process every 10 ms; kernel HWM and VmSwap are
also recorded. This includes all native runtime, model data, input samples,
thread scratch and activation buffers. It excludes Python, a GUI and decisions.

| Whole input | Decoder-only patch, peak | Decoder + blocked CNN, peak | RSS after close |
|---|---:|---:|---:|
| 6 seconds | 290.2 MB | **268.0 MB** | about 12.8 MB, stable |
| 30 seconds | 387.2 MB | **308.4 MB** | about 16.3 MB, stable |

All observed swap values were zero. The six-second candidate's exact maximum
was 261,728 KiB; the 30-second maximum was 301,176 KiB. The recording stays whole
in both cases. The normal desktop Rust six-second path remains unchanged and
previously passed the active CLI and repeated-drop mimalloc checks separately.

Thirty-second decode remained approximately 2.78–2.84 seconds. Six-second decode
was 0.53–0.56 seconds versus roughly 0.51 seconds before blocking; the repeated
halo/projection work has a small short-take cost. These are x86 exact-mode
measurements. Android uses its existing int8w encoder path and still requires
its own whole-process RSS/PSS, close and parity observations. The code's row-wise
activation quantization remains unchanged, but desktop success alone is not an
Android acceptance claim.

## Reproduce and retained evidence

The separate patched source/build, parity log and private speech phase logs
remain in `/tmp/transcrust-phonon-subsample-20261130/`:

- `source/`, `build/`, `encoder-before.c`;
- `parity.log` (synthetic, no speech);
- `blocked-6s.jsonl`, `blocked-30s.jsonl` (private speech output).

Apply the patch alongside `phonon-packed-decoder.patch`, build with CMake, then
link `phonon_memory_probe.c` to the resulting native library. Run with
`P2_PACKED_DECODER=1 P2_SUBSAMPLE_BLOCK=16 P2_THREADS=4 P2_CACHE_CODES=0`; its
arguments are `MODEL_DIR WAV 3 mem`. The original reference uses the same model
and decoder setting with `P2_SUBSAMPLE_BLOCK=0`.

For static-function parity, compile `phonon_subsample_parity.c` with the pinned
source's `csrc/` include directory and link its static archive. The test includes
`encoder.c` in its own translation unit; the archive's encoder object is not
pulled in. Compile with the engine's `-O3 -ffast-math -march=native
-funroll-loops` flags and supply the original C model directory.

No model weights were downloaded, converted or replaced for this follow-up.
The phone candidate uses the same original model directory and normal read
loading; only the allocation path changes. Phone whole-process acceptance is
still open.
