# Phonon 2.5 ASR memory — 350,000,000-byte gate

**November 30 follow-up:** lossless CNN allocation blocking now removes the
whole-30-second failure below: native peak 308.4 MB with identical whole-take
encoder outputs and tokens. See the
[whole-take subsampler report](phonon-subsample-memory-2026-11-30.md).

The opt-in C decoder now keeps its seven integer weight tables packed instead
of allocating **69,813,760 bytes of FP32 copies at model load**. A worker
reconstructs one 640-element FP32 row, then calls the original dot product.
The encoder, model files, quantization and capture window are unchanged.

Initial native desktop result, four CPU threads, cache off, six seconds of
16 kHz audio, three load/decode/decode/close cycles in one process:

| C runtime configuration | Loaded RSS, first cycle | Peak process RSS | 350 MB gate |
|---|---:|---:|---|
| Existing expanded decoder, normal read buffer | 328.7 MB | 360.0 MB | Fail |
| Packed decoder, normal read buffer | 259.0 MB | **290.2 MB** | **Pass for this six-second path** |

The monitor samples `/proc/self/smaps_rollup` every 10 ms and also records kernel
HWM and VmSwap. It runs in the native ASR process; no Python interpreter, decision
model or GUI is included. All VmSwap observations were zero. Peak RSS plus swap
was 290,185,216 bytes for the candidate, versus 360,001,536 bytes for the baseline.
The process includes the read buffer, native runtime, four inference threads,
sampling thread, activations and decoder row scratch.

All six candidate outputs matched the expanded-table reference **exactly**:
text and every token's ID, frame and duration. Warm decode stayed around
0.51 seconds versus 0.52 seconds in the baseline; this small difference is not
a claimed speed win. Packed model loading took 0.173–0.186 seconds in these
warm-filesystem-cache runs, versus 0.201–0.327 seconds for the reference.

Close frees the model buffer. The system allocator retains roughly 31 MB of
free workspace pages: candidate process RSS after close was 34.9 MB, stable
through all three cycles, against a 2.9 MB initial baseline. That is measured
allocator retention, not a claim that RSS returns to its initial value.

The actual installed desktop CLI also passed the six-second active gate:
`--wav` selected the native Rust Phonon mode through the normal loader, with
root mimalloc, and peaked at **299,798,528 bytes RSS**, zero VmSwap, exit 0.
The binary SHA256 is
`f14e3a110e8afb41cacc3cb767af069e1a80f234ab4853aa66f0be79246a4ae2`.
`process_memory.py` sampled only that child process; its Python monitor is
outside the count. This was the installed November 14 executable, so it does
not establish the new persistent-worker shutdown behavior.

A direct 30-second C call with only packed decoding exceeded the gate:
sampled RSS 385.2 MB, kernel HWM **387.2 MB**, zero VmSwap. The removed decoder
copies do not bound the full-window subsampling and attention workspaces. This
is why the six-second pass must remain tied to the existing bounded live path.
No segmentation or window-size change was made to obtain the pass.

The optional glibc purge experiment reduced closed RSS to 4.6 MB in about
2–3 ms beyond ordinary close. The default application/harness behavior remains
unpurged; Android's allocator needs its own observation.

The unchanged Rust engine was then measured through three complete
load/decode/decode/drop cycles, including 500 ms after each drop:

| Rust allocator | Peak process RSS | Closed RSS after 500 ms | Observation |
|---|---:|---:|---|
| Root app's mimalloc | **317.1 MB** | 107–109 MB | Pass; third-cycle peak remained below the second; allocator keeps free pages |
| System allocator | 348.8 MB | 45 → 75 → 105 MB | Three-cycle pass with little margin; growing retained heap makes this a poor proxy for the app |

Both allocators used the current unmodified native engine, the original packed
177 MB Fermion container and the same input. Every token ID/frame/duration
matched between allocators. All VmSwap samples were zero. This test is why a
single standalone run is insufficient for an unload claim. The Rust model's
owned map/tables are dropped; physical RSS does not return to the initial
baseline. No Rust engine rewrite was needed for the measured six-second gate.
The root app's new persistent-worker shutdown/join path is a separate caller
integration check; the probe explicitly drops the engine itself.

`rustc 1.99.1`, Candle 0.9.2, mimalloc 0.1.48 / libmimalloc-sys 0.1.44,
release build, four inference threads. Research build directory:
`/tmp/transcrust-phonon-rust-memory/target/`; source is the checked-in
`phonon_rust_memory.rs` with a temporary Cargo wrapper using the current lockfile.

The C decoder also passed 32 deterministic synthetic decoder steps: **364,736
FP32 decoder outputs, LSTM states and joint logits matched bit for bit** against
the original expanded-table route. `phonon_decoder_parity.c` is the reproducer;
it uses no speech data.

Android's JVM/Bionic baseline and Android close behavior remain separate
measurements. Phone verdicts
must use whole-process memory; subtracting the UI baseline is only a secondary
diagnostic. The normal desktop engine already uses bounded six-second windows;
this work does not change those cuts.

## Reproduce

Apply [`phonon-packed-decoder.patch`](phonon-packed-decoder.patch) to
`eschmidbauer/phonon-2-c` revision
`c4b860f6ad745369d6f21599d6e23d381c1fcc7a` and build with CMake. The patch is
independent of the optional Bark mixed-FFN patch. Set `P2_PACKED_DECODER=1`
before opening a model; unset/zero retains the original expanded-table path.
No model conversion or download is needed: use the existing
`phonon-2.5-english-c` bundle.

`phonon_memory_probe.c` links against that native library and emits private
JSONL results. Its arguments are `MODEL_DIR WAV CYCLES mmap|mem`. Use `mem`
for the normal phone read-buffer policy. It records baseline, loaded, first
decode, warm decode and closed phases for every cycle. `PHONON_PROBE_TRIM=1`
adds a separate optional glibc purge observation; it is not enabled in the
numbers above or made an application default.

Private phase logs and the six-second input remain under
`/tmp/transcrust-phonon-memory-20261129/`. Their baseline/candidate files are
`baseline-read-6s.jsonl` and `packed-read-6s.jsonl`.

The Rust comparison source `phonon_rust_memory.rs` supports both system allocation
and the root app's `mimalloc::MiMalloc`; it does not change the Rust ASR engine.
