# Decision-model cache cleanup

## December 1 Nemotron evidence archived and temporary weights removed

At John's request, the private study write-up, recipes, licenses, source identities,
configs, raw results, word comparisons and audio fixtures were archived under
`~/syncthing/transcrust-work/nemotron-repack-2026-11-30/`. All 391 evidence files
were SHA256-verified at the destination before deleting any payload. The archive
does not contain encoder/decoder weights; the small original frontend filterbank
is retained as an explicit fixture.

Removed **125 temporary model/array payload paths** in the three inventoried
Nemotron trial directories below, including numeric-kernel ONNX/array payloads.
Allocation estimate excluding retained hardlinks: **5,470,912,512 bytes** (5.47 GB).
This is not a measurement of global disk-free change. Metadata, scripts, private
audio/results and compiled binaries remain. Exact before/after lists and hashes
are in archive `MODEL-PAYLOAD-INVENTORY.json`, `CLEANUP-PLAN.json` and
`CLEANUP-RESULT.json`.

Preserved the original installed model, BOTH e5 siblings (keeper choice unanswered),
and the exact final fast FP32/Q4/PW4/Q8 candidate under
`/tmp/transcrust-nemotron-f32-control-20261130/nemotron-original-1120ms-q4-pw4-q8dec-fp32-accuracy4/`.
All original manifest hashes and protected Pact payload hashes still match.
No installed model, Phonon model or decision model was deleted.

John subsequently accepted the RAM tradeoff and requested `Nemotron [pact]` and
`Nemotron` menu choices. Desktop source and Mopvox staging contain partial menu
changes; packaging, builds and deployment remain pending. See the temporary
handoff `/tmp/transcrust-handoff-2026-12-01.md`. Older tables below are historical
pre-cleanup inventories; removed temporary control paths require regeneration.

## December 1 Phonon resident-paging source and probes

No model payload was downloaded, converted or duplicated for this runtime trial.
Keep the frozen source/build and private evidence through the delivered APK's
human review. No files were deleted. The low native RSS is explicitly not a
physical-RAM acceptance claim; OS file-cache residency remains a separate cost.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-phonon-paged-20261130/source/` | 2,686,976 | Copy of the stable combined compact/attention source plus the three-file pager patch. Recreate by copying that source and applying `phonon-mmap-weights.patch`. |
| `/tmp/transcrust-phonon-paged-20261130/build/` | 1,978,368 | Static/shared library and CLIs, no weights. Rebuild with CMake in seconds. |
| `/tmp/transcrust-phonon-paged-20261130/` other files | 602,112 | Small probes, four ARM64 objects and private JSONLs. Preserve speech JSONLs outside the repo for John; regenerate binaries/logs in seconds from checked-in sources. |

The root also retains `guard-tests.log`, the deliberate `invalid-advice` failure
record and a research-only post-replay cache snapshot. Accepted household
evidence belongs under `~/syncthing/transcrust-work/` after review. Report:
[`phonon-mmap-weights-2026-12-01.md`](tools/phone-model-review/phonon-mmap-weights-2026-12-01.md).

## December 1 Mopvox compact phone delivery

Keep these through the human phone comparison; no original model/default was
replaced and no path was deleted. Sizes below are logical bytes, not allocated
filesystem usage. Provenance/checksums travel with the compact model.

| Path | Logical bytes | Disposition and rerun cost |
|---|---:|---|
| `~/syncthing/models/phonon-2.5-english-c-compact/` | 187,386,929 | Separate delivered lossless trial bundle, including weights187,133,380B; preserve alongside live original. Recreate using the durable compact converter plus retained original bundle, then regenerate metadata/checksums. Normal C loader replay passed after copying. |
| `~/syncthing/mopvox/mopvox-asr-compact-2026-12-01.apk` | 95,308,201 | Current compact-read/resident-paging phone trial; rebuild actual Mopvox sources through its Nix shell, preserving the existing Rust JNI artifact. No phone memory pass yet. |
| `~/syncthing/mopvox/mopvox-asr-memory-wavfix-2026-11-30.apk` | 95,302,393 | Retained WAV/smaps fix control, same native binaries as the earlier memory APK. Recreate from the recorded source step if needed. |
| `/tmp/mopvox-phonon-trial/` | 488,432,855 | Staging checkout, Gradle/native outputs and APK. Actual source is persisted in Mopvox; recreation/build takes minutes with existing dependency caches. No model payload lives in this build tree. |
| `/tmp/mopvox-phonon-source/` | 2,453,829 | Private patched pinned upstream source; recreate with the actual Mopvox patch helper. Shared upstream cache is unchanged. |
| `/tmp/mopvox-compact-clean-source/` | 50,233 | Verification-only native source harness; actual CMake differs only in local Git clone transport. Recreate from actual Mopvox native files. |
| `/tmp/mopvox-compact-clean-build/` | 6,220,017 | Fresh pinned checkout, all six patches and complete ARM64/JNI build. Recreate in seconds with the retained verification command/log. |

The compact trial addresses payload and process residency separately. Mapped
weight eviction can retain OS file-cache pages; the delivered APK marks physical
RAM unknown instead of claiming that the low native RSS proves a physical-memory
win. Protocol/build/source hashes:
[phone memory report](tools/phone-model-review/asr-memory-phone.md).

## December 1 attention workspace and combined compact C proof

No model payload lives inside these source/build directories. Keep through the
new phone trial review; recreate from pinned C source plus the checked-in patches.
The private speech outputs stay outside Git. No path was deleted.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-phonon-attention-20261130/` | 4,960,256 | Separate source/build, synthetic parity logs and private 30/49-second JSONL. Rebuild in seconds with CMake; rerun the attention parity helper and original private WAVs. |
| `/tmp/transcrust-phonon-combined-20261130/` | 4,911,104 | Combined compact-weight/attention source/build and private 30-second lifecycle proof. Recreate from packed decoder, subsampler, compact-format and attention patches. Model payload is the separately inventoried compact bundle. |

Reviewed phone reports were copied, with source files retained, to
`~/syncthing/transcrust-work/asr-memory-2026-11-30/`; eight raw JSONs total
76,254 bytes. Their manifest and private README accompany them. New model
experiments not yet reviewed by John remain under `/tmp/`.

[Attention proof and rerun](tools/phone-model-review/phonon-attention-memory-2026-12-01.md).

## November 30 original Nemotron FP32 activation/control trial

No source bundle or installed model was modified. Fast FP32 execution matches
the earlier Q4/PW4/Q8 control on the complete 143-second recording, but both
differ from the original installed output by six words. Restoring the original
FP16 decoder reduces the distance to three words and raises peak to 496.4 MB.
Keep through review; no Syncthing delivery or default promotion was performed.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-nemotron-f32-control-20261130/nemotron-original-1120ms-q4-pw4-q8dec-fp32-accuracy0/` | 339,750,912 | Exact FP16-value promotion with unchanged Q4 code/zero payloads; recreate in seconds with `fp32_control.py` from the retained working control. |
| `/tmp/transcrust-nemotron-f32-control-20261130/nemotron-original-1120ms-q4-pw4-q8dec-fp32-accuracy4/` | 339,750,912 | Same promoted values, runtime accuracy level 4; same recreation cost. Held from delivery after the full-take comparison. |
| `/tmp/transcrust-nemotron-f32-control-20261130/nemotron-original-1120ms-q4-pw4-fp32-original-decoder-accuracy4/` | 17,903,616 unique, encoder hardlinks counted above | Final existing-weight arm; recreate by linking the encoder and copying the original decoder files. Original output still differs. |
| `/tmp/transcrust-nemotron-f32-control-20261130/kernels/` | 38,088,704 | Actual FFN matrix and native/Python parity probes; regenerate with `verify_fp32_kernel.py`. |
| `/tmp/transcrust-nemotron-f32-control-20261130/kernels-prepack/` | 38,055,936 | Python prepacking comparison; regenerate in seconds. |
| `/tmp/transcrust-nemotron-f32-control-20261130/fp32-kernel-native` | 24,989,696 | Native kernel probe against the desktop's existing ORT; source `fp32_kernel_probe.rs`. Relink in seconds from existing rlibs. |
| `/tmp/transcrust-nemotron-f32-control-20261130/native-prepacklowmem` | 26,263,552 | Temporary core memory probe adding prepack/device-initializer combination; source retained beside it. Main probe now supports this preset. |
| `/tmp/transcrust-nemotron-f32-control-20261130/native-quality-once` | 26,263,552 | Same probe with one decode for final isolation replays; source retained beside it. |

The root also retains private native JSON/logs, four private comparison folders,
`source-integrity.json`, a few failed-link object files, and the zero-byte
`incomplete-hardlink-guard/` destination. Preserve speech evidence outside the
repo; after John's review, accepted household results belong under
`~/syncthing/transcrust-work/`. No files were deleted. Public report and rerun:
`tools/nemotron-export/fp32-control-2026-11-30.md`.

## November 30 desktop ASR lifecycle evidence

No model payloads live in these build directories. Keep the measured executable
and private reports through the phone/desktop review; no deletion was performed.
Sizes are allocated bytes observed during the final build, so the shared Cargo
tree can grow as that build finishes.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-asr-worker-20261130/` | 45,056 | Private raw ASR reports and phase logs for Phonon 6/30 seconds, idle reload, and original Nemotron 10 seconds. Keep for John; after review, accepted evidence belongs under `~/syncthing/transcrust-work/`. Rerun with `--asr-memory` and the original private WAVs. |
| `/tmp/transcrust-asr-dev-shell/` | 16,384 | Exact copies of root `flake.nix`/`flake.lock`, used to avoid copying a changing Cargo target tree during Nix path import. Recreate by copying those two files; builds still use this repo via `--manifest-path`. |
| `target/` | 2,660,085,760 | Shared release executable, ASR probe and dependency outputs. Keep through review; rebuilding the release app takes about four minutes once dependencies exist. Model payloads are external to this tree. |

[Measurements and rerun command](tools/phone-model-review/asr-worker-memory-2026-11-30.md).

## November 30 original Nemotron precision and memory trials

Keep the trusted installed original
`~/syncthing/models/nemotron-speech-en-0.6b-onnx-1120ms-int4` (469,348,202 logical
bytes). It was never mutated. Q2/Q3 candidates returned blank speech; the Q4
control works but misses the roughly 350 MB process target. The FP32 control
reduces RAM but differs by six word edits on the full take. No candidate replaced
the original, no new model was downloaded, and no deletion was performed.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-original-nemotron-quant/` | 4,319,756,288 | Rejected/untested precision exports, working Q4 control, decoder Q8, private WAVs/reports and actual-weight numeric probes. Keep through review. Export recipes recreate payloads from the original in seconds/minutes; frozen private speech requires its external WAV. `du` counts local hardlinks once; sums of apparent bundle sizes would overcount shared data. |
| `/tmp/transcrust-nemotron-f32-control-20261130/` | 833,540,096 | Two FP32 graph variants, source-integrity manifests, actual native kernel proof, complete-recording private comparisons. Keep through quality review; reproduce with `fp32_control.py` and the original working Q4 control. No Syncthing delivery occurred. |

These are allocated-directory snapshots, not model file sizes or runtime RAM.
Private results remain in `/tmp` until reviewed, then accepted household evidence
belongs under `~/syncthing/transcrust-work/`. Durable source hashes, license
identity, recipes and scalar conclusions are in the
[original precision report](tools/nemotron-export/original-memory-2026-11-30.md)
and [FP32 report](tools/nemotron-export/fp32-control-2026-11-30.md).
Shared Cargo output is recorded once in the desktop lifecycle section above;
model payloads are outside it. Unused export-only variants may be removed after
John chooses what to retain; they were not mislabeled as speech-tested failures.

## November 30 Phonon compact C representation

No weights were downloaded and the original C bundle is unchanged. Keep the
compact candidate through desktop/phone proof; no deletion or default switch
was performed. The distinct format needs the patched loader.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-phonon-compact-20261130/` | 193,863,680 | Lossless 187,133,380-byte model, pinned source plus patch, native libraries/probes, ARM64 shared library, exhaustive matrix/code/GEMM proof, private 6/30-second speech traces. Recreate conversion from original `phonon-2.5-english-c` in tens of seconds, rebuild C in seconds. Keep private WAVs/reports outside the repo; after review accepted household evidence belongs in `~/syncthing/transcrust-work/`. |

[Source, exact payload hash, format contract and rerun](tools/phone-model-review/phonon-compact-weights-2026-11-30.md).
This allocated-directory snapshot includes build/source outputs; it is not model
file size or process memory. Parent's separate attention/source trial is not
included. The original Fermion and legacy C bundles remain available unchanged.

## November 30 synthetic Q3 runtime-unpack primitive

No installed model or speech was loaded or modified. These directories contain
deterministic synthetic optimized ONNX graphs, profiles and scalar JSON reports.
Keep through the full Nemotron Q3 trial review; regenerate each in under a second
using `tools/nemotron-export/verify_q3_runtime.py`. No payload was deleted.

| Path | Allocated bytes | Variant |
|---|---:|---|
| `/tmp/transcrust-q3-primitive/` | 16,384 | Tiny FP32 UINT32-unpack proof |
| `/tmp/transcrust-q3-primitive-half/` | 45,056 | Tiny FP16 UINT32-unpack proof |
| `/tmp/transcrust-q3-primitive-large/` | 15,265,792 | Eight 1024×4096 matrices, UINT32 unpack |
| `/tmp/transcrust-q3-primitive-u8/` | 15,527,936 | Eight 1024×4096 matrices, preferred UINT8 unpack |
| `/tmp/transcrust-q3-primitive-u8-half/` | 3,837,952 | One 1024×4096 FP16 matrix, UINT8 unpack |
| `/tmp/transcrust-q3-primitive-asymmetric-gated-half/` | 438,272 | Odd-three-block asymmetric zeros and activation-gated FP16 operator |
| `/tmp/transcrust-q3-activation-dependency/` | 9,216,000 | Chained scheduling regression: eight early-expanded Q4 tensors ungated versus one gated, FP32/FP16, plus byte-zero invariants |

Public interpretation and rerun command:
`tools/nemotron-export/q3-runtime-2026-11-30.md`. These Python-process measurements
are not full-model or native ASR memory acceptance.

## November 30 lossless Phonon subsampler workspace trial

No model payload was downloaded or converted. The original Phonon 2.5 C bundle
is unchanged. Whole-take normalized mel input and full attention are preserved;
the new patch only bounds the CNN/projection temporaries. Native 6/30-second
three-cycle tests passed the 350 MB gate with identical speech token sequences.
The Android whole-process check remains pending.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-phonon-subsample-20261130/source/` | 2,674,688 | Separate pinned source plus allocation patches. Keep through phone review. Restore from `c4b860f6ad745369d6f21599d6e23d381c1fcc7a` and the checked-in patches. |
| `/tmp/transcrust-phonon-subsample-20261130/build/` | 1,945,600 | Static/shared libraries and CLI; recreate with CMake in seconds. |

The same directory retains `encoder-before.c`, synthetic `parity.log`, the
native probes and private `blocked-6s.jsonl` / `blocked-30s.jsonl`. Keep speech
results outside the repo; after John's review, accepted household evidence
belongs under `~/syncthing/transcrust-work/`. Public source, model identity,
rerun instructions and scalar results are in
`tools/phone-model-review/phonon-subsample-memory-2026-11-30.md`. No old trial
bundle, original source, model or build output was deleted.

## November 29 Phonon ASR memory probes

No new model weights were fetched or converted for this trial. The original
Fermion and C-format 2.5 bundles remain in their existing Syncthing locations.
The optional decoder patch only changes when the existing integer tables are
expanded. Keep the candidate code and phone build through human acceptance.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `/tmp/transcrust-phonon-rust-memory/target/` | 340,680,704 | Standalone system/mimalloc probes and their dependency cache. Recreate from the checked-in `phonon_rust_memory.rs`, current repository Cargo.lock and a temporary Cargo wrapper. First release compile took 4m01s, mimalloc relink 5.5s; no model payloads are stored here. |
| `/tmp/transcrust-model-review-2026-11-29/phonon-lowmem-source/` | 2,670,592 | Pinned C source plus packed-decoder and prior mixed-FFN patches. Recreate from `c4b860f6ad745369d6f21599d6e23d381c1fcc7a` with the checked-in patches. |
| `/tmp/transcrust-model-review-2026-11-29/phonon-lowmem-build/` | 1,941,504 | C static/shared libraries and CLI; rebuild with CMake in seconds. |

Native C/Rust phase traces and the six-second speech input are private under
`/tmp/transcrust-phonon-memory-20261129/`. Preserve them for John's review; move
accepted household evidence to `~/syncthing/transcrust-work/` afterwards. The
public report records scalar memory/timing results and exact source identities.
No model, source bundle, temporary failure or build directory was deleted.

## November 29 Bark Plus packed execution

The original `.bark` trial and mixed packed C conversion are reproducible from
`tools/phone-model-review/`. The converted Syncthing bundle passed the normal C
loader after copying; all six native desktop transcripts matched the FP32
reference. Phone int8w acceptance is pending. No files were deleted.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `~/syncthing/models/bark-plus-3.0-phonon-c/` | 316,190,720 | Keep for the optional phone trial. Packed five-value linears plus four FP32 exception matrices; source license/NOTICE/checksums included. Recreate with `bark_to_phonon.py`, using the pinned source below and original NVIDIA tokenizer. |
| `/tmp/transcrust-model-review-2026-11-29/bark-plus/` | 384,335,872 | Source container, loader/license, retained partial prefix and ranged-download recovery parts. Keep through review; the complete source itself is 179,524,845 bytes. Restore by pinned download and SHA256 verification. |
| `/tmp/transcrust-model-review-2026-11-29/bark-plus-native/` | 316,190,720 | Exact duplicate of the delivered bundle. Proposed removal after phone acceptance; recreate from source in about 25 seconds with under 0.5 GiB peak memory on this host. |
| `/tmp/transcrust-model-review-2026-11-29/bark-plus-native-incomplete-shape-check/` | 13,189,120 | Incomplete first conversion, retained for review. The corrected converter flattens pointwise `[out,in,1]` shapes. Recreating the failure has no value for normal reruns. |
| `/tmp/transcrust-model-review-2026-11-29/phonon-c-mixed-source/` | 2,670,592 | Separate pinned C source checkout with the four-matrix FP32 FFN guard. Keep until the phone APK includes the durable patch; restore by pinned clone and `phonon-mixed-fp32-ffn.patch`. |
| `/tmp/transcrust-model-review-2026-11-29/phonon-c-mixed-build/` | 1,925,120 | Linux static/shared libraries and CLI. Rebuild with CMake in seconds; no model weights live here. |

Private results remain in `/tmp/transcrust-model-review-2026-11-29/` under
`bark-plus-trial/`, `bark-plus-native-trial/` and `phonon-native-baseline/`.
Keep these outside the repository; after John reviews them, household evidence
belongs under `~/syncthing/transcrust-work/`, not in the code tree.

## November 29 compact Nemotron trial

Originals were retained. Sizes below are allocated bytes; no Cargo build was
needed. The normal installed Transcrust loader transcribed a three-second WAV
with both the `/tmp` candidate and its delivered Syncthing path. All speech
outputs and runtime logs remain under `/tmp/transcrust-nemotron-compact-20261129/`.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `~/syncthing/models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4/` | 388,648,960 | Keep original Aug export while compact phone smoke is pending. Recreating requires the pinned NeMo export and pointwise rewrite/INT4 conversion. |
| `~/syncthing/models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4-compact/` | 348,385,280 | Keep for the phone comparison. Exact centered positional crop, decoder/acoustic payloads unchanged. Recreate in under a second with `tools/nemotron-export/compact_positions.py` from the original; verify with its sibling parity runner. |
| `/tmp/transcrust-nemotron-compact-20261129/` | 740,859,904 | Temporary duplicate candidates, rejected Range/Gather-fusion experiment, diagnostics and private loader smoke outputs. Proposed removal after John accepts the delivered trial; final model already copied to Syncthing and loaded through the normal desktop path. Recreate the accepted variant with the checked-in tool. |

Source graph SHA256, retained-row contract, result tensors/timings and the
oversized-input rejection are recorded in `Models.md` and
`tools/nemotron-export/compact-positions-2026-11-29.json`. No model directory or
temporary file was deleted during this trial.

## November 19 model and build inventory on Zed

Proposed dispositions below. Sizes are allocated bytes from `du -B1`. The live
loaders, local launchers, shared model paths and research callers were checked.

| Path | Allocated bytes | Disposition and rerun cost |
|---|---:|---|
| `~/.cache/transcrust/pocket-dec/` | 758,554,624 (723.4 MiB) | **Remove when approved.** Pocket F32 was tested November 18 and parked. The [probe](tools/pocket-probe/README.md) can fetch the [pinned Apache-2.0 checkpoint](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B-Dec/tree/dfbe0aed3abd4caed175b883a4b462ed35184fad) again with `bash tools/pocket-probe/run.sh` and verify [checksums](tools/pocket-probe/SHA256SUMS). Keep the runner, report and ignored `tools/pocket-probe/results/` (2.4 MiB, contains local evidence). |
| `~/.cache/transcrust/pocket-target/` | 366,616,576 (349.6 MiB) | **Remove when approved.** Dedicated standalone probe build tree. Cargo recompiles it on the next Pocket run. The saved five-arm probe took about four minutes after its build. |
| `~/syncthing/models/paraback/` | 409,370,624 (390.4 MiB) | **Remove if the v3 rollback is no longer wanted.** No current loader or config reference found. Syncthing propagates removal. Restoring it costs the [community v3 download](https://huggingface.co/efederici/parakeet-tdt-0.6b-v3-onnx-int4) and copying the shared preprocessor. |
| `~/syncthing/models/whistle/` | 16,924,672 (16.1 MiB) | **Low priority.** Phonon 2.5 replaced it in the IME. The Mopvox parity/command research still points here. Removing it would require restoring [Whistle's `whistle.cact` and config](https://huggingface.co/Cactus-Compute/whistle/tree/main) before those reruns. |
| `~/.local/share/transcrust/models/s1-mini-gguf/` | 484,220,928 (461.8 MiB) | **Keep while long-form polish is wanted.** Live long-form mode and `--normalise` load it. Restore the [Q4_K_M GGUF](https://huggingface.co/superwhisper/s1-mini-GGUF/tree/main) if retired and later needed. |
| `target/debug/` | 4,039,004,160 (3.76 GiB) | **Rebuildable.** Clear separately if disk is the priority. The next debug build or test pays recompilation. |
| `target/release/` | 3,348,119,552 (3.12 GiB) | **Keep the accepted executable through any cleanup.** The November 19 checkout smoke uses this build. The installed launcher points to an older executable under `~/.local/libexec/transcrust/`. A fresh release build and test suite cost several minutes each. |
| `~/syncthing/mopvox/mopvox-phonon25-ime.apk` | 106,508,288 (101.6 MiB) | **Optional duplicate.** SHA256 matches `mopvox.apk` byte for byte. Keep the standard filename. The two comparison APKs have separate hashes and remain available for their trials. |

Pocket weights plus build cache total **1.05 GiB**. Adding `paraback` brings
that to **1.43 GiB**, or **1.44 GiB** including Whistle. Cargo and APK savings
are outside those totals.

Retain installed UltraBERT Q4, the selectable D1 Q8 reference, Parakeet Ultra,
Nemotron and Granite. Keep both Phonon 2.5 formats. Mopvox uses the converted C
bundle today and mobile/Apple work still needs the original packed bundle.
GLiDE remains queued and Laya remains a watch item. No local weights for
either were found in the surveyed model/cache paths. UltraBERT FP32 and the
previously removed rejected-model caches were absent.

`paraback/parakeet-tdt-0.6b-v3-int4/` carries encoder SHA256
`df4f1e5ff7a3af4e9d4b7078055164b11005e5d8a4c100e67f583c23975f7a31`
and decoder SHA256
`eea7483ee3d1a30375daedc8ed83e3960c91b098812127a0d99d1c8977667a70`.
Both match upstream large-file metadata. The backup `nemo128.onnx` is
`a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f`,
identical to the active preprocessor.

## November14 pipeline build artifacts

No model payload downloaded or relocated. Audio replays read original corpus
WAVs; outputs and frozen glossary are under ignored `logs/pipeline-20261114`
(about0.4MiB). Temporary config/observer logs: `/tmp/transcrust-pipeline-20261114`.
`target/release` snapshot:3,095,691,264 allocated bytes after app and regression
builds, including standalone ORT feature variants. Recreating it costs the
documented Cargo test/build commands; it holds no live installed model bundle.
No debug tree created. Do not clear the build tree as part of a feature handoff
without agreeing that rebuild cost.

Rollback copy `~/.local/libexec/transcrust/transcrust-before-pipeline-20261114`
is35,159,968 bytes. Retain until human acceptance of the new pipeline; this is
the preceding working executable, not another weight cache. Installed current
binary/source/evidence are recorded in `pipeline-2026-11-14.md`.

## November 11 sweep

John approved relocation, preserving the executable, clearing build outputs,
an app-only rebuild and verification. All five machine steps are complete;
live microphone/editor acceptance remains John's check.

The Q4 bundle is installed at
`~/.local/share/transcrust/models/ultrabert-380m-curation-q4` and the FP32
reference at
`~/.cache/transcrust/model-references/ultrabert-380m-curation/c6a1fa055d36aeb3349b9a54537a5bc3f585d77d`.
Both hashes match their manifests/source constants. Existing research scripts
and the Vela baseline now resolve those paths. The application no longer uses
the build-tree Ultra fallback.

Preserved executable SHA256 is
`90bcb78fbc33445827ee7ac0fdbd96b2cad626d8d0c84f840f32631aae9baaa3`,
at `~/.local/libexec/transcrust/transcrust-before-cleanup-20261111`.
The active executable path is `~/.local/libexec/transcrust/transcrust` and
`launch-smoke` / `launch-before-cleanup` in the same directory capture the Nix
environment, working directory and flags. No active daemon existed at the
start of this sweep. The preserved app loaded installed Q4 with default
resolution, repaired Gamble→Gambol and ran the Parakeet WAV seam successfully.

Removed Cargo output before the fresh build:

| Directory | Allocated bytes |
|---|---:|
| `target/debug` | 7,263,883,264 |
| `target/release` | 5,027,307,520 |
| emptied `target/schema-probe` | 700,416 |

Total removed 12,291,891,200 bytes, approximately 11.45 GiB. Repo size immediately
after removal was 48,717,824 bytes, with model payloads now outside the repo.
`release.sh` uses `cargo build --release --offline -p transcrust --bin transcrust`.

The fresh app-only release build passed. Its executable and installed copy both
hash to `2ae7008cb62b03decdeb8def1d0f1bede3bc99989971935c78fe598e4a14aedc`.
Normal CLI checks match the preserved executable exactly: Gamble→Gambol through
`--fix --dec`, and the transcript body from `chat-05s.wav --mode parakeet`.
Evidence is in ignored `logs/cleanup-20261111/`; the reproducible audio fixture
remains `tools/bench-clips/chat-05s.wav`.

After rebuilding, the repository occupies 1,411,751,936 allocated bytes
(1.31 GiB), down from 14,108,475,392 bytes (13.14 GiB). Fresh `target/release`
occupies 1,362,989,056 bytes (1.27 GiB). No debug/schema build tree remains.
This is a repository reduction of 12,696,723,456 bytes (11.82 GiB), not all
freed disk: Q4 (235,134,976 bytes) and FP32 (1,532,755,968 bytes) were relocated
and retained. The FP32 cache can be reconstructed from the pinned revision
using `tools/schema-probe/run.sh ultra`; Q4 can be regenerated with
`tools/schema-probe/int4.sh`. Removing either requires a deliberate decision.

The stable launcher runs as `transcrust-cleanup-smoke.service`, with
`--dec --smoke` and default Parakeet. Startup, installed Ultra loading, audio
banking and StatusNotifierWatcher registration were verified. After stopping
that unit, it can be started with
`~/.local/libexec/transcrust/launch-smoke`. Hold Print, speak into an editor,
release, then use correct-last from the tray. Human acceptance is pending.
The requested temporary `11-11.md` is removed after durable records are updated.

### Original proposal, now executed above

Pocket and GLiDE are card reviews and queued trials. Their weights have yet
to be fetched. Assign each trial a named cache directory before its first run.

| Path | Size | Disposition to review |
|---|---:|---|
| `target/schema-probe/ultra-q4/` | 225 MiB | Install in `~/.local/share/transcrust/models/ultrabert-380m-curation-q4`, verify normal `--dec` loading, then retire the build-tree copy. The schema and Vela comparison runners also refer to the old location and need to resolve the installed bundle for their reruns. |
| `target/schema-probe/ultra/` | 1.5 GiB | Decide whether to keep the FP32 reference in a model cache or fetch it on demand. `tools/schema-probe/run.sh ultra` pins the source revision, and `tools/schema-probe/int4.sh` uses the reference for quantization and FP32 comparisons. |
| `target/debug/` | 6.8 GiB | Rebuildable Cargo output. Clearing it costs a fresh debug/test build. |
| `target/release/` | 4.7 GiB | Rebuildable Cargo output, including the executable used by the test daemon. Retain a working executable through any cleanup and verify the replacement before retiring its old path. |

Keep the installed D1 bundle, the Syncthing model sources used by desktop or
phone, and the saved fixtures and results. The proposal above was approved and
executed; its old paths describe the starting inventory only.

## Historical November 2 sweep

The following retention paths and source layout describe November 2, before
crate extraction and the November 11 moves above. They are not current loader
instructions; the latest sweep and Models.md own current paths.

Inventory checked 2026-11-02. **Approved and applied 2026-11-02.** John explicitly
approved deleting the five listed caches. This pass removed downloaded data
for rejected or parked decision-model trials: **3.10 GiB** of allocated files.
Saved results, model comparisons, fixtures and research runners remain available.

## Removed

| Directory | Allocated disk space | Original purpose | Effect of removal |
|---|---:|---|---|
| `target/thx-01/` | 646.8 MiB | THX weights/config/tokenizer for the provisional trial | THX reruns download the pinned bundle again |
| `target/pair-probe/` | 1,005.4 MiB | DeBERTa Q8, its FP32 reference, and BGE Q8 | NLI/reranker reruns download their artifacts again |
| `target/d3-lite/` | 780.4 MiB | Packed Q8 d3 weights and public reference fixtures | d3 reruns download the pinned bundle again |
| `target/schema-probe/eg2/` | 310.1 MiB | EmbeddingGemma Q8 weights/tokenizer/reference outputs | EG2 reruns download the pinned bundle again |
| `target/vela3-fast/` | 435.5 MiB | ONNX Vela comparison, tokenizer and generated scoring executable | Vela remains a parked research option; reruns download the graph again and rebuild the scorer |

Total: **3,254,476 KiB = 3.10 GiB**, measured by `du`, not theoretical weight
sizes. None of these directories is referenced by the live application paths.
All five removals leave current dictation and the D1 backend usable.

## Retained

- **`target/schema-probe/ultra-q4/` — live primary weights.** The current
  development build resolves this directory if no installed Ultra bundle is
  present. Removing it would disable the primary decision backend.
- **`target/schema-probe/ultra/` — FP32 source/reference.** The quantization
  and paired FP32/INT4 runner requires it, even when the packed bundle exists.
- **D1's installed bundle and fallback caches.** D1 remains selectable and its
  installed path resolves outside the removed caches.
- **`tools/pair-router-probe/` — about 13 MiB of recorded evidence and fixtures.**
  Current model tests and the new model write-up depend on these files.
- **Research runners, model cards, licences and notices.** These preserve the
  tested implementations and allow rejected checkpoints to be revisited without
  reconstructing the experiment. Standalone THX/NLI/d3 runners total only about
  132 KiB; deleting them would break the reports' reproduction commands.
- **`src/ultra.rs`, `src/decision_tensor.rs`, `src/d1.rs` and their dependencies.**
  These implement the live models and are shared with the research tools.
- **Shared Needle/OpenJev bundles under other repositories.** They are not
  transcrust-owned disposable caches and may serve other apps.
- **General `target/debug/` and `target/release/` trees.** They contain the live
  binary and shared build artifacts, not exclusively rejected-model leftovers.

Do **not** run a blanket `cargo clean` or remove `target/schema-probe/`: the live
INT4 bundle is in that tree. This cleanup removed only the five listed caches.

## Verification

All five directories are absent. The live Q4 artifact and installed D1 manifest
remain present. The release UltraBERT text probe loads successfully and repairs
Gamble → Gambol (.46 s decision time). The explicit D1 backend also loads and
preserves the ordinary gambling verb (.79 s). No model rebuild/download was
needed for either retained backend. Live microphone/injection smoke remains
the human handoff below; the daemon was not restarted by these text checks.

After exiting the current tray daemon, the usual live smoke command is:

```sh
nix develop -c cargo run --release -- --dec --smoke
```

Approval order comes from
[ponytail-clean](/home/john/.agents/skills/ponytail-clean/SKILL.md):
“Propose. Do not apply.” John approved the exact proposed caches before removal.
No source/runtime changes or daemon restart were made in this cleanup.
