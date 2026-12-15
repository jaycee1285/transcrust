# Model registry

## December 1 keepers: Parakeet w4a8, Nemotron [pact], Phonon (native / C compact)

John, 12-01: "Keeps: parakeet w4a8, phonon, nemotron pact." Phonon = `-native` (desktop)
plus `-c-compact` (phone). Deleted from `~/syncthing/models/`: the original Nemotron export,
Aug `ebe59e5a` and its compact crop, Bark Plus. Desktop links w4a8 and Pact only;
`DEFAULT_PARAKEET_DIR` is the w4a8 folder. mopvox has three modes (Parakeet → w4a8,
Nemotron [pact], Phonon → C compact); retired saved modes map to their replacement.
bloey's diarizer reads Pact's `filterbank.bin` (byte-identical to the original's).
**Still on disk:** `parakeet-tdt-0.6b-v3-int4` and `phonon-2.5-english-c`, because dayshade
and voxlin load them by name; delete after those apps are repointed.

### Pact packaging

John accepted the fast original-checkpoint derivative's approximately 468 MB
native peak versus the original's 752 MB, with the documented six word edits
relative to original ASR, and requested `Nemotron [pact]` beside `Nemotron` in
both apps. This supersedes the earlier experimental hold from promotion.

**Installed:** `~/syncthing/models/nemotron-speech-en-0.6b-1120ms-int4-pact/`
(340 MB, copied to new inodes from the protected `/tmp/transcrust-nemotron-f32-control-20261130/`
candidate; payload hashes match; `SHA256SUMS`, honest `README.md`, `SOURCE-MANIFEST.json`).
`config.json` carries `runtime.memory_profile=low`, `runtime.prepacking=true` and
`encoder.chunk_mel_frames=112`. Desktop symlink in `~/.local/share/transcrust/models/`.
Normal loader (`transcrust --asr-memory`, 143 s take): peak 526 MB, cold 20.0 s,
warm 18.3 s; both texts byte-identical to the archived candidate. The installed
original is unchanged. Desktop `--doctor` lists `Nemotron [pact]` and `Nemotron`;
mopvox APK `~/syncthing/mopvox/mopvox-nemotron-pact-2026-12-01.apk`. Human smoke pending.

Private write-up and 391 verified evidence files are at
`~/syncthing/transcrust-work/nemotron-repack-2026-11-30/`. At John's request,
125 failed/redundant temporary payloads were removed after archival; metadata,
recipes and the final Pact source remain. Both e5 siblings are retained while
the keeper choice is unanswered. The e5 compact graph is a lossless positional
crop and is distinct from Pact's six-edit result.

## Phonon 2.5 same-checkpoint memory (2026-11-29)

Phonon 2.5's separate same-checkpoint memory trial is documented in
[the ASR memory report](tools/phone-model-review/phonon-memory-2026-11-29.md).
No Phonon weights were replaced: desktop native Rust/mimalloc passed the
six-second active and repeated-drop 350 MB gates; the optional C packed-decoder
patch removes 69.8 MB of startup expansion. A November 30 lossless subsampler
allocation patch then reduced the native process to 268.0 MB for six seconds
and 308.4 MB for a complete 30-second take, over three load/decode/unload cycles.
It preserves whole-take normalization and full attention; 205 subsampler and
three complete encoder comparisons were FP32 bit-identical, and speech token
ID/frame/duration sequences matched. Phone whole-process acceptance remains
open. No capture cuts or model values were changed.
[Whole-take follow-up](tools/phone-model-review/phonon-subsample-memory-2026-11-30.md).

The rebuilt desktop worker subsequently measured 312.3 MB over three
six-second load/decode/unload cycles, returning to 28–29 MB after release.
A 30-second replay through its existing six-second windows peaked at
357.9 MB and returned to 24 MB. John accepted that RAM result on November 30:
the 350 MB target was approximate. Speech output remained stable, with zero
swap. Idle unload/reload also preserved the output.
[Application worker evidence](tools/phone-model-review/asr-worker-memory-2026-11-30.md).

Returned phone measurements do **not** meet the approximate whole-process goal:
packed/read reached 578.2 MB sampled RSS+swap on a 49.72-second take, settling
to 249–259 MB after close. Different recordings prevent a paired comparison
with the legacy and mmap cases. The C bundle also retains representation
overhead: about 255 MB versus the original 177 MB container. A lossless compact
C-storage trial is pending; no recognition or memory gain is claimed for it.
[Phone evidence and WAV-reader defect](tools/phone-model-review/phone-asr-memory-2026-11-30.md).

The combined lossless compact C format and 64-query attention workspace then
measured 229.1 MB native peak over three whole-30-second cycles, with all six
speech/token/timing-alignment outputs matching the prior C reference. Fifty-seven
synthetic encoder comparisons were bit-identical. This is not an Android result.
[Attention and combined evidence](tools/phone-model-review/phonon-attention-memory-2026-12-01.md).

## Nemotron compact streaming (2026-11-29)

Local format-only variant of `nvidia/nemotron-speech-streaming-en-0.6b` revision
`ebe59e5a`, using the November 25 pointwise-INT4 Aug export at
`~/syncthing/models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4`.
Delivered separately to
`~/syncthing/models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4-compact`.
The 42,159,833-byte encoder graph embeds a 40,955,904-byte FP32 positional table;
retaining its exact 167 streaming rows reduces the graph to 1,888,700 bytes.
Graph SHA256 `b014ed903c401400479203383e94bee5fb006936061f5c243e13cab8a5a44824`.
Other source payloads are SHA256-identical. Total bundle 348,360,158 bytes.

This variant supports at most 14 current encoder frames plus the fixed 70-frame
cache (the app's 1120 ms chunks, 121 mel frames including frontend context).
A separate dynamic Gather bounds check rejects oversized calls. No precision,
acoustic weights, tokenizer, attention recipe or license was changed. Twenty-three
recurrent zero/random encoder cases and next-cache tensors were bit-identical,
including 1120/560-shaped inputs and short tails; an oversized call was rejected.
The installed desktop loader completed a 3-second WAV through the normal streaming
path. Desktop inference showed no speed gain; phone load/RAM/dictation remain a
human gate. No installed default or source model was replaced.
Reproducer and measured results: [tools/nemotron-export/README.md](tools/nemotron-export/README.md).

Maintained 2026-11-29. Read this before model selection, downloads, update
checks, quantization or cleanup. `AGENTS.md` includes it in the agent read order.
`TASKBOARD.md` owns scheduling and acceptance. The linked experiment reports
contain measurements. Update this registry whenever a model is introduced,
tested, promoted, rejected, relocated or removed.

**Zed migration, 2026-11-13:** installed Q4 and Parakeet hashes verified unchanged;
Parakeet/Nemotron/Granite, UltraBERT and D1 ran on the AMD laptop. The optional
UltraBERT FP32 reference cache listed below is absent on Zed; recreate only for
research/requantization. No weights were fetched or changed in this migration.
See [device verification and smoke](migration-2026-11-13.md).

This inventory covers model repositories explicitly referenced in this repo,
the supplied model cards and our model discussions. Related base models and
format variants are retained below with their limited status. Dataset, Space,
organization and documentation URLs are separate resources.

## Update watchlist

Check these during a model-review session or the model sweep before closeout.
Use Git metadata and small README/config/source blobs first. Compare actual
weight pointers, tokenizer, trained head and prompt code with the last reviewed
or tested revision. Record the check date, old/new revisions and what changed.
A documentation or SDK change can leave the checkpoint identical. Changed
checkpoints need the same frozen correction/ASR comparisons before promotion.

| Repository | Last upstream check | Review baseline and next check |
|---|---|---|
| [fastino/GLiDE-0.4B](https://huggingface.co/fastino/GLiDE-0.4B) | 2026-11-29, HEAD `16fb9d63cc34d1b4b5a1fb7cbf2d9d4a3dd5ad71` | Compared recursive Git/LFS blob IDs against November 19 `6bda7ab91aeb36dcad6d27828a8871e548c7fc71`: README only; checkpoint, readout, tokenizers, configs and source unchanged. Research inference remains open. [Review](decision-model-review-2026-11-10-glide.md). |
| [convaiinnovations/laya](https://huggingface.co/convaiinnovations/laya) | 2026-11-29, HEAD `ad9acb9735027bc4eabc1dfb2a15d58bfec0c772` | Compared recursive Git/LFS blob IDs against November 19 `fd4f9dbcf4fde222fd43174bdd4c3b08b789e4e1`: README only; English, multilingual and typed-decisions checkpoints, tokenizers, configs and source unchanged. Classic English research trial below. New SDK default Vega is distinct from these classic checkpoints. |
| [moondream/parakeet-ultra](https://huggingface.co/moondream/parakeet-ultra) | 2026-11-19, HEAD `73175eb7aeb0d82f1e2a6b53b3aabc10a90bcd0b` | Same upstream HEAD. Source of the installed local INT4 export. The old exporter recorded no exact source revision. |

For a quick upstream check, run `git ls-remote <repository URL> HEAD`. A changed
HEAD is a prompt to inspect changes. Keep the installed/tested revision separate
from today's upstream HEAD. Regular review here is an agent workflow, with
dates recorded in this file.

## Installed model identities and locations

November14 local pipeline replay: nine saved WAVs ran through both current
Parakeet and Nemotron with primary UltraBERT Q4. Weights/revisions unchanged;
candidate policy now excludes ordinary function-word swaps and lowercase-only
case edits. Proper-name repair retained. [Results and limits](pipeline-2026-11-14.md).
The November 19 inventory and cleanup candidates are in [the cleanup ledger](decision-model-cleanup.md).

November 19 same-WAV phone study used installed Nemotron INT4, Parakeet Ultra
INT4, retained community Parakeet v3 INT4 and UltraBERT Q4. Whole/6/12 s and
repeated-opening arms preserve those identities. Weights are unchanged.
[Results and exact-input evidence](~/syncthing/transcrust-work/window-study/README.md).

### Parakeet Ultra is installed under the legacy v3 directory name

**Lineage (John, 2026-11-24):** Ultra is a post-train of Parakeet TDT 0.6B v3, NVIDIA's
multilingual release, not the English-only v2. That is deliberate. Community post-training
(Ultra, FluidVoice's Fluid Speech Pro, itself a post-train of Ultra) happens on v3; nobody does it
on the English-only line, so v3 is where improvements land. John has a separate plan for other
languages. Don't re-raise "use an English-only base".

The active Parakeet directory is
`~/.local/share/transcrust/models/parakeet-tdt-0.6b-v3-int4`, a symlink to
`~/syncthing/models/parakeet-tdt-0.6b-v3-int4`. Its encoder is our local
**moondream/parakeet-ultra INT4 export**, built September 25. On November 11,
embedded ONNX stack traces identify `tools/ultra-export/export_ultra.py` and
`kestrel.models.parakeet_tdt`. That exporter sets
`SOURCE_MODEL = "moondream/parakeet-ultra"`. Mopvox's September 25 notes also
identify Ultra in this directory. [Exporter and measurements](tools/ultra-export/README.md).

The app's directory name and `src/model.rs` download URL still describe the
earlier NVIDIA v3/community export. Treat the installed payload and downloader
source as distinct identities. Preserve this distinction when reinstalling or
rebuilding. The preprocessor and vocabulary were reused from the v3 layout.

Installed artifact SHA256 values, checked 2026-11-11:

| Artifact | SHA256 |
|---|---|
| `encoder-model.int4.onnx` | `b4d10153243c706b4a760d7dda404309c7c602fe40daa09a7758748f92c76860` |
| `decoder_joint-model.int8.onnx` | `50ec6c71febb25f723db5cdd58fdbdf33f1ca6dc709e3d923361df7357dbcc93` |
| `nemo128.onnx` | `a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f` |

### Other installed assets

| Asset | Actual role and location | Provenance / outstanding detail |
|---|---|---|
| UltraBERT curation Q4 | Primary `--dec`, installed at `~/.local/share/transcrust/models/ultrabert-380m-curation-q4`. A verified copy under `~/syncthing/models/ultrabert-380m-curation-q4` serves the Mopvox JNI test. | Source revision `c6a1fa055d36aeb3349b9a54537a5bc3f585d77d`. Packed SHA256 `75ffd6cdf6c147ecaceab1878e388701d4feadcf69bfc8bd88a59cbd69ab8869`. Research callers use the installed path or `TRANSCRUST_DEC_MODEL`. |
| UltraBERT FP32 reference | Expected at `~/.cache/transcrust/model-references/ultrabert-380m-curation/c6a1fa055d36aeb3349b9a54537a5bc3f585d77d`. Absent on Zed, rechecked November 19. | Source SHA256 `67ac518c172934138f5d0bb06aa34523c9d9dfb6261f5dac3c860ab3f3542e91`. Recreate for comparisons with `nix develop -c bash tools/schema-probe/run.sh ultra`, or requantize with `nix develop -c bash tools/schema-probe/int4.sh`. `TRANSCRUST_ULTRA_REFERENCE` overrides the cache path. |
| D1 text Q8 | Selectable `--dec-backend d1`, installed at `~/.local/share/transcrust/models/d1-omni-600M-q8`. | Local manifest pins LiquidAI `02b55d7076f15129e59ab3f94783f32c4b088674` and ONNX community export `4ebc1b97bf1477485371c79d1cf8d5e4e8eebfa0`, with file hashes. |
| Nemotron INT4, 1120ms | Shared desktop/phone asset at `~/syncthing/models/nemotron-speech-en-0.6b-onnx-1120ms-int4`, symlinked into desktop models. | Installed README identifies the NVIDIA base and shameez FP16 export. Exact published INT4 repository/revision remains a provenance gap. Keep this separate from the retired local 560ms quantization. |
| Granite TurboCTC INT8 | Installed at `~/.local/share/transcrust/models/granite-speech-5.0-470m-turboctc`. | Original export project was removed. Local config has vocab16384, but exact source revision is unrecorded. Preserve graph/tokenizer together. Current upstream and old local measurements need separate identities. |
| Phonon 2.5 original packed | `~/syncthing/models/phonon-2.5-english-native`, with desktop symlink. | `SOURCE.json` pins revision `da200358d638886bc96c758c672ad5568828b119`, archive/container/config hashes. Desktop evaluation retired. Preserve for mobile/Apple work. |
| Phonon 2.5 converted C layout | Android asset at `~/syncthing/models/phonon-2.5-english-c`. | Same pinned original checkpoint, Rust conversion and converted-weight hashes in `SOURCE.json`. Phone C runtime is distinct from the native Rust implementation. |
| Whistle | Historical phone trial assets under `~/syncthing/models/whistle`. | Replaced by Phonon 2.5 in the live IME. Shared files may still support research. |
| s1-mini | Optional text normalization model under `~/.local/share/transcrust/models/s1-mini-gguf`. | Used by `--normalise` and live long-form polish. [Actual GGUF source](https://huggingface.co/superwhisper/s1-mini-GGUF). |
| Parakeet community v3 rollback | **Deleted 2026-11-23** (was `~/syncthing/models/paraback/parakeet-tdt-0.6b-v3-int4`). To restore, download the efederici export below and check its SHA256 against this note. | Encoder and decoder SHA256 match the [efederici community export](https://huggingface.co/efederici/parakeet-tdt-0.6b-v3-onnx-int4). The `nemo128.onnx` hash matches active Parakeet Ultra. No current loader path found. |

## ASR sources, exports and historical candidates

| Hugging Face repository | Relationship / disposition |
|---|---|
| [nvidia/parakeet-tdt-0.6b-v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) | Original Parakeet architecture/base lineage and historical v3 comparison. Ultra is post-trained from this family. |
| [istupakov/parakeet-tdt-0.6b-v3-onnx](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx) | Historical graph export and shared `nemo128.onnx` source. |
| [efederici/parakeet-tdt-0.6b-v3-onnx-int4](https://huggingface.co/efederici/parakeet-tdt-0.6b-v3-onnx-int4) | Current downloader's community v3 INT4 source. Installed encoder has since been replaced by the local Ultra export. |
| [moondream/parakeet-redux](https://huggingface.co/moondream/parakeet-redux) | Ternary sibling of Ultra. Related reference, separate weights/runtime route. |
| [mldecode/parakeet-ultra-onnx-int8](https://huggingface.co/mldecode/parakeet-ultra-onnx-int8) | Exporter notes describe incompatible sherpa split layout for our existing loader. |
| [eschmidbauer/parakeet-redux-onnx](https://huggingface.co/eschmidbauer/parakeet-redux-onnx) | Tracing-wrapper reference used for the local Ultra export. |
| [nvidia/nemotron-speech-streaming-en-0.6b](https://huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b) | Base of the installed streaming model. |
| [shameez/nemotron-speech-streaming-en-0.6b-onnx-1120ms](https://huggingface.co/shameez/nemotron-speech-streaming-en-0.6b-onnx-1120ms) | FP16 export cited by the installed INT4 asset's README. |
| [danielbodart/nemotron-speech-600m-onnx](https://huggingface.co/danielbodart/nemotron-speech-600m-onnx) | FP32 source for the retired local 560ms quantization in mopvox's tools. |
| [ibm-granite/granite-speech-5.0-470m-turboctc](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc) | Upstream model family of installed Granite. November11 card advertises an October21 multilingual/punctuation update. Exact installed revision still needs recovery. |
| [ibm-granite/granite-speech-5.0-470m-turboctc-nc](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc-nc) | Related separately licensed checkpoint. Keep separate from the installed variant. |
| [FermionResearch/Phonon-2](https://huggingface.co/FermionResearch/Phonon-2) | Earlier mobile experiment and format-conversion reference. |
| [FermionResearch/Phonon-2.5-English](https://huggingface.co/FermionResearch/Phonon-2.5-English) | Actual 2.5 checkpoint used by native Rust and current mopvox C assets. |
| [eschmidbauer/phonon-2-c](https://huggingface.co/eschmidbauer/phonon-2-c) | Converted-weight alternative discussed before building the local pinned conversion. Engine reference code is on GitHub. |
| [Cactus-Compute/whistle](https://huggingface.co/Cactus-Compute/whistle) | Retired live IME mode, historical mobile comparison. Scored on the nano bench 12-13 through mopvox `:core:parity`: 22.30% pooled WER, 18.85% with `--dec`, 44 → 69 of 103 names. |
| [qvac/TranscribePsy2-250M-EU-sub](https://huggingface.co/qvac/TranscribePsy2-250M-EU-sub) | Trial 12-13, not installed. Parakeet-TDT cut to 640 wide and 254M parameters. The 165 MB w4a8-pw build scores 8.85% → 3.44% with `--dec`, 58 → 90 of 103 names (Ultra w4a8: 6.72% → 2.46%, 75 → 100). It writes text on silence. [Export, footguns, results](tools/psy2-export/README.md). Its GGUF sibling `qvac/TranscribePsy2-250M-EU-sub-ggufs` needs `qvac-fabric-speech.cpp`. |
| [KTrox/VoxNexus-ASR-en-24M-v1-mnn](https://huggingface.co/KTrox/VoxNexus-ASR-en-24M-v1-mnn) | Mirror of the gated [voxnexusai/VoxNexus-ASR-en-24M-v1](https://huggingface.co/voxnexusai/VoxNexus-ASR-en-24M-v1), streaming Zipformer2, Community License 1.0. Upstream also has ONNX but needs a license click-through and an HF token. 12-13: John pulled `offline-int8/` (ONNX, all hashes OK) to `~/repos/dz/VoxNexus-ASR-en-24M-v1`. It is a standard k2 offline zipformer2 transducer (80-bin fbank, context 2, 756 tokens). Run with sherpa-onnx 2.0.4 (`tools/psy2-export/voxnexus_bench.py`, modified beam 4) on the nano bench: 12.46% pooled WER, 8.52% with `--dec`, 60 → 82 of 103 names. RTF 0.024 at 4 threads, load 1.9 s, empty on silence. MNN not run: it has the same weights, and ORT is already in every app. Hotwords (`voxnexus_probe.py`) take it to 6.07% with `--dec` and 93/103 names. Load 1.5 s, or 0.54 s from a pre-optimised encoder. |
| [FermionResearch/Phonon-Nano](https://huggingface.co/FermionResearch/Phonon-Nano) | 8.4 MB, own architecture, `.fmn` format, Fermion Community License. 12-13: no Linux runtime. `fermion-research` 0.2.20 ships the Nano engine only as a macOS-arm64 dylib plus Metal library; the other routes are the paid SDK or the browser WASM demo. Not run. Checked against how Fermion packs its other models (12-13): Phonon-2 and 2.5 ship an open container (8-byte length, JSON tensor index, five-value rows; our `crates/phonon` reads it) and a readable Python CPU engine. Nano breaks that pattern. The `.fmn` is magic `FMNZ`, a 3197 length, then 8.39 MB that no standard codec decodes, that gzip can't shrink, and that holds no strings. Python only passes its path to `pm_load` in the closed dylib, so there is no layout to port without their engine. |
| [microsoft/VibeVoice-ASR-Streaming-1.5B](https://huggingface.co/microsoft/VibeVoice-ASR-Streaming-1.5B) | Evaluated and removed. Export research remains in `tools/vibevoice-export/`. Previously cited external postmortem directory was absent at November11 inventory. |
| [superwhisper/s1-mini](https://huggingface.co/superwhisper/s1-mini) | Optional readability/normalization route, separate from acoustic transcription. |

The formerly unlinked Nemotron checkpoint was identified and tested in the
November 24–25 quant study: NVIDIA revision `ebe59e5a` (August 5), exported locally
with 1120/560 ms contexts. The phone comparison uses the 1120 ms pointwise-INT4
bundle at `~/syncthing/models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4/`.
See the compact streaming variant recorded below; the older shameez-derived
installed bundle remains a separate model identity.

## Decision models and correction experiments

GLiDE and Pocket explore D1's bounded-decision role with different architectures.
Keep model-specific rendering, tokenization, heads and calibration tied to the
checkpoint. Frozen repair/preservation cases are shared across comparisons.

| Hugging Face repository | Status and evidence |
|---|---|
| [davanstrien/ultrabert-380m-curation](https://huggingface.co/davanstrien/ultrabert-380m-curation) | Current primary, native Q4. [Quantization results](tools/pair-router-probe/ultra-int4-2026-11-01/README.md). |
| [LiquidAI/d1-omni-600M](https://huggingface.co/LiquidAI/d1-omni-600M) | Accepted desktop Q8 baseline, text-only inference. [Results index](decision-model-results.md). |
| [onnx-community/d1-omni-600M-ONNX](https://huggingface.co/onnx-community/d1-omni-600M-ONNX) | Actual Q8/Q4 graph source for D1 trials. Installed Q8 manifest above pins the export. |
| [taobao-mnn/MNN-Pocket-0.3B-Dec](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B-Dec) | Tested November 18 and parked. Native F32 produced fewer repairs and more unwanted edits than UltraBERT. Pinned weights at `~/.cache/transcrust/pocket-dec`. [Runner, revision and results](tools/pocket-probe/README.md). |
| [hindsight-ai/hs-decide-1-flash](https://huggingface.co/hindsight-ai/hs-decide-1-flash) | Queued after GLiDE. Hybrid Qwen3.5 typed model. Card/source review only. |
| [baselabs/joey-1](https://huggingface.co/baselabs/joey-1) | Later larger baseline. Card/source review only. |
| [Mincofficial/Minico-M1-1105](https://huggingface.co/Mincofficial/Minico-M1-1105) | Queued separate bounded-scoring research formulation. Generative LFM2 model. |
| [doofz/THX-01](https://huggingface.co/doofz/THX-01) | Native provisional test failed to improve household results. Reference parity remains open. Weights removed. [Probe](tools/thx-probe/README.md). |
| [cross-encoder/nli-deberta-v3-small](https://huggingface.co/cross-encoder/nli-deberta-v3-small) | Paired NLI formulation tested, preservation failed. Weights removed. [Comparison](tools/pair-router-probe/cross-encoder-q8/README.md). |
| [BAAI/bge-reranker-base](https://huggingface.co/BAAI/bge-reranker-base) | Original reranker family. Tested ranking formulation failed preservation. |
| [Xenova/bge-reranker-base](https://huggingface.co/Xenova/bge-reranker-base) | Actual Q8 ONNX export used by the reranker runner. Weights removed. |
| [mrm8488/embeddinggemma-2-ft-typed-decision](https://huggingface.co/mrm8488/embeddinggemma-2-ft-typed-decision) | Preservation failed. November8 revision comparison found identical weights/code and only an added evaluation YAML. [Native results](tools/pair-router-probe/schema-native-2026-10-31/README.md). |
| [Jacqkues/embeddinggemma-2-typed-decision-decisionjs](https://huggingface.co/Jacqkues/embeddinggemma-2-typed-decision-decisionjs) | Actual packed Q8 bundle used in that experiment. Weights removed. |
| [vllm-sr/d3-lite](https://huggingface.co/vllm-sr/d3-lite) | Native decision probe failed ordinary-word preservation. |
| [Jacqkues/d3-lite-decisionjs](https://huggingface.co/Jacqkues/d3-lite-decisionjs) | Actual packed Q8 bundle used by the d3 runner. Weights removed. [Probe](tools/d3-probe/README.md). |
| [vllm-sr/vela3-fast](https://huggingface.co/vllm-sr/vela3-fast) | Tested, mixed repair/preservation tradeoff and larger RAM. Parked. |
| [altertable/vela3-fast-onnx-int8](https://huggingface.co/altertable/vela3-fast-onnx-int8) | Actual ONNX export for Vela's native ORT comparison. Weights removed. [Results](tools/pair-router-probe/vela3-onnx-2026-11-01/README.md). |
| [FluidInference/clef-text-0.6b](https://huggingface.co/FluidInference/clef-text-0.6b) | Card reviewed, local typed-head/Apple evaluation still open. |
| [Cactus-Compute/needle2](https://huggingface.co/Cactus-Compute/needle2) | Earlier proposal. Actual saved tests used Needle3, with a separate GitHub/local bundle source. Preserve version distinction. |
| [convaiinnovations/laya-multilingual](https://huggingface.co/convaiinnovations/laya-multilingual) | Related current Laya checkpoint. Card reviewed as family metadata on November11. No local correction score. |
| [convaiinnovations/laya-typed-decisions](https://huggingface.co/convaiinnovations/laya-typed-decisions) | Related Laya checkpoint fine-tuned on typed workflows. Distinct from the default English root. No local correction score. |

GLiDE and Laya root links and current watch revisions are at the top of this
file. Private offline single-family use is John's confirmed scope. The prior
license discussion is settled for the GLiDE trial. Preserve each model's license
and provenance with its artifacts.

## Related bases, formats and card-linked references

These links appeared in supplied cards or local references. Their presence
records lineage and alternatives. Actual experiments are identified above.

| Hugging Face repository | Relationship |
|---|---|
| [dmis-lab/UltraBERT-380M](https://huggingface.co/dmis-lab/UltraBERT-380M) | Backbone named by the UltraBERT curation card. |
| [knowledgator/gliclass-v4-edge](https://huggingface.co/knowledgator/gliclass-v4-edge) | Related comparator in that card. |
| [LiquidAI/d1-2B](https://huggingface.co/LiquidAI/d1-2B) | Related comparator in the UltraBERT card. |
| [google/embeddinggemma-2](https://huggingface.co/google/embeddinggemma-2) | Base named by the tested EmbeddingGemma typed-decision card. |
| [Qwen/Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B) | Joey base. |
| [Qwen/Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) | Hindsight base. |
| [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) | Comparator in the saved UltraBERT card. |
| [baselabs/elephant-1](https://huggingface.co/baselabs/elephant-1) | Larger Joey sibling mentioned in its card. |
| [baselabs/mammoth-1](https://huggingface.co/baselabs/mammoth-1) | Larger Joey sibling mentioned in its card. |
| [taobao-mnn/MNN-Pocket-0.3B](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B) | Pocket decision model's bundled base. |
| [taobao-mnn/MNN-Pocket-0.3B-MNN](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B-MNN) | QAT INT4 base format linked in Pocket's card. The decision adapter/head still need to be retained. |
| [taobao-mnn/MNN-Pocket-0.3B-GGUF](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B-GGUF) | Base-model GGUF variant. |
| [taobao-mnn/MNN-Pocket-0.3B-DFlash2](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B-DFlash2) | Speculative-decoding draft model. |
| [taobao-mnn/MNN-Pocket-0.3B-Base](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B-Base) | Pretraining checkpoint. |
| [taobao-mnn/MNN-Pocket-0.3B-SFT](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B-SFT) | SFT checkpoint. |
| [LiquidAI/LFM2.5-350M](https://huggingface.co/LiquidAI/LFM2.5-350M) | Minico base. |
| [LiquidAI/LFM2.5-1.2B-Thinking](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Thinking) | Teacher named in Minico's training description. |
| [LiquidAI/LFM2.5-1.2B-Instruct](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct) | Teacher named in Minico's training description. |
| [Mincofficial/Minico-M1-Preview](https://huggingface.co/Mincofficial/Minico-M1-Preview) | Previous Minico release. |
| [Mincofficial/Minico-M1-1105-GGUF](https://huggingface.co/Mincofficial/Minico-M1-1105-GGUF) | Linked quantized format. |
| [Mincofficial/Minico-M1-1105-MLX](https://huggingface.co/Mincofficial/Minico-M1-1105-MLX) | Linked Apple format. |
| [Mincofficial/Minico-M1-1105-ONNX](https://huggingface.co/Mincofficial/Minico-M1-1105-ONNX) | Linked ONNX format. |

## References without a recorded Hugging Face checkpoint URL

Needle3 used a GitHub/local runtime bundle. OpenJev/Verdict used the local
`~/repos/dz/jev-options/rlcd-151m` bundle. API-only reference runs used
`typesafe/jev-1.13` and `cloudflare/clef-flash` on OpenRouter. Exact Hugging Face
checkpoint URLs are unrecorded for those references. Keep these gaps explicit.

## Model sweep and future additions

**Candidates recorded 2026-11-21:**
- [KittenML/kitten-tts-2-pico](https://huggingface.co/KittenML/kitten-tts-2-pico):
  - repo sha `a5632deac7`, Apache-2.0;
  - TTS, 7.2M parameters per language, English int4 ONNX 4.0 MB;
  - roles: dayshade "replay heard and corrected" (next step there), swiftype talkback,
    transcrust command-test synthesis;
  - not fetched.
- [maxmelichov/polyg2p](https://github.com/maxmelichov/polyg2p):
  - commit `692edd1`, Apache-2.0, pure-Rust G2P with eSpeak-style IPA;
  - English data built locally from CMUdict (BSD) into `~/repos/dz/polyg2p/data-out/`;
    `en.g2p` (out-of-vocabulary model, 1.8 MB, sha `5f3d3778…`) trained locally with
    the repo's `train_g2p.py` (CPU torch, throwaway venv), 64.6% held-out exact-word;
  - role: the IPA-similars proposer for names;
  - installed at `~/.local/share/transcrust/models/polyg2p-en/` and `~/syncthing/models/polyg2p-en/`
    (`en.lex`, `en.g2p`, `SOURCE.txt`); IPA is on by default when the files are present.
    On 45 bloey misses, IPA ≤1 caught 21 versus the skeleton's 17.

For every new model, add its exact repository URL and role here before fetching
weights. Record source revision, artifact precision/format, license, local home,
trial result and next action. Give trial weights a named temporary/cache home
and installed weights the directory the app discovers. The former UltraBERT
assets under `target/schema-probe/` were relocated November 11. The working
executable and launchers live under `~/.local/libexec/transcrust/`, independently
of Cargo's disposable build artifacts.

Before a sweep, inspect runtime and research callers. Keep results, fixtures,
checksums and rerun commands. Record proposed keep/move/delete paths and sizes
in `decision-model-cleanup.md`, agree dispositions with John, then verify moved
live assets and run the human smoke. Use this registry to avoid repeating a
rejected checkpoint unless weights, implementation, formulation or test scope
changed. [Existing cleanup record](decision-model-cleanup.md).

Coverage was checked against all literal Hugging Face model URLs in the repo,
including scripts, JSON metadata and saved cards, with build outputs, runtime
logs and Git internals excluded. Named repository IDs from downloader scripts,
installed manifests and the discussion were added separately. Related-only
entries retain their limited status rather than borrowing another model's test.

## 2026-11-29 decision trials

Scratchpad review; research only. Trial payloads and logs are staged under
`/tmp/transcrust-decision-trials-20261129/`, outside Cargo and the household repo tree.

- [labqoat/qev-0.8b](https://huggingface.co/labqoat/qev-0.8b), pinned
  `9a095f35fe0e27a888cfed9eb1517718dc9dc59e`: Apache-2.0, Qwen3.5 0.8B
  typed decision checkpoint; native upstream PyTorch CPU trial completed on all 132 frozen rows.
  Home: `qev/` below the trial directory.
- [convaiinnovations/laya](https://huggingface.co/convaiinnovations/laya), current
  `ad9acb9735027bc4eabc1dfb2a15d58bfec0c772`: Apache-2.0, classic English
  root plus bundled multilingual and typed-decisions checkpoints. Compare actual
  blobs against `fd4f9dbcf4fde222fd43174bdd4c3b08b789e4e1` before inference.
  Trial homes: `laya/`, `laya-typed/`, `laya-multilingual/` below the trial directory.
- [taobao-mnn/MNN-Pocket-0.3B](https://huggingface.co/taobao-mnn/MNN-Pocket-0.3B),
  `48fae9c0be6ec505e80f36f69b8ba21097f9f822`: general generative base; distinct
  from the already tested Dec checkpoint. Current Dec HEAD
  `7d5b512f3fe579418c45a77b178da39273b2a114`; compare with tested
  `dfbe0aed3abd4caed175b883a4b462ed35184fad` before rerunning.
- [fastino/GLiDE-0.4B](https://huggingface.co/fastino/GLiDE-0.4B), current
  `16fb9d63cc34d1b4b5a1fb7cbf2d9d4a3dd5ad71`: compare actual blobs and source
  against `6bda7ab91aeb36dcad6d27828a8871e548c7fc71`. Trial home: `glide/`
  below the trial directory; preserve LICENSE/NOTICE beside fetched artifacts.

## 2026-11-29 audio and phone trials

New scratchpad candidates registered before payload download. Trial assets live
outside the repo under `/tmp/transcrust-model-review-2026-11-29/`; originals and
installed defaults remain intact. Results: `tools/phone-model-review/README.md`.

| Source | Pinned revision | Role / trial home |
|---|---|---|
| [moondream/parakeet-redux](https://huggingface.co/moondream/parakeet-redux) | `2bf128600aac4b16946f7ed8372e56117fe5e23b` | Packed ternary ASR, CC-BY-4.0; `redux/`. Photon/Kestrel runtime inspection and paired replay. |
| [nvidia/NVIDIA-NemotronLabs-RE-USE](https://huggingface.co/nvidia/NVIDIA-NemotronLabs-RE-USE) | Port identifies upstream `31f82f2efad1095034492f236e8dac9239ba713b` | Speech enhancement, OpenMDW-1.1; test through unchanged-weight CPU ONNX port below. |
| [AnWoj/recogecko-reuse-web](https://huggingface.co/AnWoj/recogecko-reuse-web) | `6ef06feb6f7b7e2bcc5ef1db64fb5385673f0454` | RE-USE CPU ONNX plus reference spectral frontend; `reuse/`. |
| [velddev/Underdog-Bark-3.0-Clean-sherpa-onnx](https://huggingface.co/velddev/Underdog-Bark-3.0-Clean-sherpa-onnx) | `bdcbdca05592e01e075a7a0179fe57ef0ccb50d5` | Int8 TDT ASR, CC-BY-4.0; `bark/`. Separate sherpa graph interface. |
| [FluidVoice-Labs/fluid-speech-pro-onnx](https://huggingface.co/FluidVoice-Labs/fluid-speech-pro-onnx) | `fa588e9f87f1b9ad0ca2e2d8f7eaf84dc3803581` | Already tested 11-24, not an untested checkpoint. See private quant-study README; `fluid/` if rerun needed. |

### Bark 3.0 Plus (added by John 2026-11-29)

[LoyalAI/Underdog-Bark-3.0-Plus](https://huggingface.co/LoyalAI/Underdog-Bark-3.0-Plus),
revision `28a7d4234146b0f01c11e0c6b72dfa29028a4758`, CC-BY-NC-4.0.
Trial home `/tmp/transcrust-model-review-2026-11-29/bark-plus/`. Original packed
`model.bark` and published Python CPU loader; preserve attribution and distinguish
its 180 MB download from expanded FP32 runtime memory. Source card names
ConwayResearch as origin; requested LoyalAI repository is the download identity.

Successful CPU trial (4 threads, exact upstream unpacking to FP32): warm decode
3 s / 10 s / 30 s audio in 0.518 / 1.124 / 2.880 s, two identical transcripts per
clip. Load 25.201 s using meta+assign to avoid a duplicate weight copy; peak
3.11 GiB, parameters 2,508,032,536 bytes. The 179,524,845-byte container passed
SHA256 `fdd9f1052e4fdead07d71e8cd2138813eb0c209fd6ff8b1b6f47737e1e501857`.
The native adapter now works on Linux: 315,988,504 bytes of converted C weights,
212 fused packed five-value matrix records, nine exact int8 tables and four
seven-symbol FFN matrices retained as FP32 (64 MiB total). A small pinned C
guard routes those four through the existing FP32 branch instead of ARM's
prequantized-activation dispatch. Readback verified 273 source linear/table matrices'
values; all six native exact-mode transcripts matched the FP32 reference byte
for byte. Native warm 3/10/30 s decode: 0.333/0.939/2.837 s, peak 541 MiB.
Delivered separately at `~/syncthing/models/bark-plus-3.0-phonon-c` and verified
through the normal C loader. Phone int8w timing/quality remains a human gate;
this x86 build reports its exact FP32 panel fallback. No live default changed.
[Measured trial, provenance and rerun](tools/phone-model-review/bark-plus-trial.md).

Pocket general-base trial home: `/tmp/transcrust-decision-trials-20261129/pocket-base/`.
The distinct generative formulation uses its upstream chat template, disables
thinking, and reads constrained A/B/C next-token logits for the same fixed
keep/name/abstain descriptions. This does not borrow the Dec model's test result.

### Redux ONNX phone route (2026-11-29)

[eschmidbauer/parakeet-redux-onnx](https://huggingface.co/eschmidbauer/parakeet-redux-onnx)
exporter revision `1c285ba78d6f1880803f65355133a5ad3559a407` supports an exact
2-bit repack (default 4-bit) of the pinned Redux source above. Local trial export
home `/tmp/transcrust-model-review-2026-11-29/redux-onnx-2bit/`; source and outputs
CC-BY-4.0. No extra acoustic model download: export from the original packed
checkpoint. ORT 1.24.3 tiny-operator checks pass bits 2 and 4, accuracy levels 0
and 4, on this x86 host; ARM execution/performance remains a phone gate.
Photon's proprietary `kestrel-kernels==0.7.4` offers Python wheels for Linux ARM,
macOS ARM, Linux x86 and Windows x86, with no published Android wheel/NDK runtime.
The ONNX route avoids making that runtime an app dependency.


### Decision trial outcome, November 29

[Runner, exact formulation, results and limitations](tools/decision-scratchpad-probe/README.md).
All three new trials ran all 132 frozen rows; outputs and household replays stay in
`/tmp/transcrust-decision-trials-20261129/`. No runtime or default changed.

| Checkpoint | 92 synthetic rows: repairs / 28; unwanted / 64 | Current-sentence arm | FP32 CPU peak RSS | Payload SHA256 |
|---|---|---|---|---|
| Laya English root | 19; 16 | 6/8 repairs, 12/38 unwanted | 2.781 GiB | `891102d372688fc2a094dac56a384bc537b87c63f21f9f3dac0be2b7cbc8d86c` |
| Pocket general base, constrained A/B/C next-token prompt | 1; 0 | 0/8 repairs, 0/38 unwanted | 2.428 GiB | `24e182cebe433e9354dc35567d66c655888e7577ca7f6f71cea196a5b7da6276` |
| qev | 26; 9 | **7/8 repairs, 0/38 unwanted**, 30 abstentions / 46 | 4.592 GiB | `d33a719c0eedc34a530879e3840ddf0a0769b5060a987aed24e84e1170b8beb5` |

The frozen Ultra baseline is 28 repairs, 12 unwanted edits (single sentence:
8/8 and 4/38). qev trades one missed single-sentence repair for clean preservation;
neighbor context regresses to nine unwanted edits. Retain that finding for a
current-production-pipeline check before native or mobile/quantized work. Laya
lost repairs and preservation overall. Pocket base mostly kept everything; its
root trial is separate from the rejected Dec pointer-head trial. Phone word errors
(single / neighbor) are Laya P2/3, Ph4/4; Pocket P3/3, Ph5/5; qev P2/2, Ph4/4, on
one old 79-word read-aloud. This is not fresh phone acceptance.

GLiDE, all three Laya checkpoints, and Pocket-Dec source/config/tokenizer/weight
blob rechecks found only README changes against their previous reviewed/tested
revisions. [Exact Git/LFS comparison evidence](tools/decision-scratchpad-probe/upstream-2026-11-29.json).
The multilingual and typed-decisions Laya checkpoints were rechecked, not inferred.

### Original Nemotron ASR memory trial (2026-11-29)

**November 30 FP32 activation control (registered before export):** separate
`/tmp/transcrust-nemotron-f32-control-20261130/` trial starts from the working
original-Q4/PW4/Q8-decoder control in
`/tmp/transcrust-original-nemotron-quant/nemotron-original-1120ms-q4-pw4-b128-q8dec`.
Promote encoder FP16 values exactly to FP32, retaining every Q4 code/zero point,
1120 ms chunk, frontend and Q8 decoder. Compare default and `accuracy_level=4`
MatMulNBits CPU routes through the actual native runtime; no download, training,
installed-file replacement or further weight quantization. Recognition, speed
and process-memory results determine whether this is useful; no promotion yet.

**Result:** FP32 + prepacking/accuracy 4 substantially beats the slow
non-prepacked memory-control route, but the full 143-second take runs at roughly
the original installed model's speed. Native peak fell from 752.3 MB original to
468.1 MB candidate, with zero swap; this remains above roughly 350 MB. The
candidate differs from the original by three substitutions and three deletions
over 198 words, identically on both replays. Ten/30-second outputs matched the
working control; a full 143-second FP16 control replay also matches the fast
candidate's entire output exactly. All six differences already existed in that
control. Restoring the original FP16 decoder reduces the difference to two
substitutions and one deletion, at 496.4 MB peak. Neither variant passes the
original-output delivery gate; no model was copied or promoted. Public results and rerun:
[`fp32-control-2026-11-30.md`](tools/nemotron-export/fp32-control-2026-11-30.md).

One final existing-weight isolation arm replaces the Q8 decoder with the
original installed FP16 decoder, keeping the fast FP32/PW4 encoder unchanged.
Its completed full-143-second raw replay reduced but did not eliminate output
differences. No new quantization or source-file mutation was involved; no
delivery followed.

The practical target is roughly 350 MB ASR-only total process during load/decode
and after unload, on desktop and phone; John later accepted 358 MB for Phonon.
Decisions are outside this trial. The trusted **original** installed bundle is
`~/syncthing/models/nemotron-speech-en-0.6b-onnx-1120ms-int4`, not the Aug checkpoint.
Its total is **469,348,202 bytes**; exact local file hashes are in the
[original manifest](tools/nemotron-export/original-source-2026-11-30.json).
Published INT4 revision remains unresolved; this is a checked installed identity,
not a newly inferred upstream pin. Source files were preserved; no download or
training was performed. The original graph is 1.18 MB, with a 20.48 MB FP16
position table in external data; the earlier 42 MB graph is the newer Aug export.

**Completed original-checkpoint trials:** cascaded Q4-to-Q2 linears (RTN and HQQ,
including FFN-only scope), and Q3 stored/runtime-unpacked linears (all and gated
FFN-only) returned blank speech. Actual native kernel checks excluded tested
packing/asymmetric-zero/runtime mapping errors; Q3 introduced 20–29% weight RMS
error against original Q4. These variants are rejected, not promoted. A working
original-Q4/PW4/Q8-decoder control is 329,885,080 bytes on disk and peaks at
435,953,664 bytes in the native low-memory probe, with exact 10-second transcript
parity. It misses the process target and is slow with prepacking disabled.
The real original worker peaks at 771,977,216 bytes on that clean 10-second input,
then returns to 47.6–52.9 MB after unload. Unload success is distinct from active
RAM. [Methods, scopes, exact runtime, results and rerun](tools/nemotron-export/original-memory-2026-11-30.md).

All trial payloads and private speech outputs remain under
`/tmp/transcrust-original-nemotron-quant/` and the separate FP32 trial home above.
No lower-bit Nemotron model replaced the original or entered app defaults.

### Phonon 2.5 lossless compact C payload (2026-11-30, registered before conversion)

Named trial home `/tmp/transcrust-phonon-compact-20261130/`. Convert the existing
Phonon 2.5 C `weights.bin`/`weights.json` locally, without downloading or changing
the installed bundle. Store five-value signs as five base-three trits per byte
and magnitude flags only for nonzero signs, in 16-column ×256-input blocks with
uint32 block offsets. Preserve all represented weights, lo/hi values, float and
int8 tensors; decode only bounded blocks into the existing packing kernels.
This addresses the legacy C format's three bits per acoustic weight versus the
original Fermion encoding. No runtime promotion until all-matrix value/code,
speech-token, memory and ARM64 compile checks pass.

**Completed compact-format proof:** weights.bin is 187,133,380 bytes versus
255,253,016 bytes, saving 68,119,636 bytes. All 216 matrices/603,979,776 values,
int8 weight codes and actual x86 GEMM outputs passed exact parity. All 12
complete 6/30-second take token sequences matched the original C+CNN path.
Read-buffer ASR process peaks were 199,933,952 / 240,308,224 bytes, swap 0; after
close and explicit allocator trim 4.6 / 6.1 MB. These are native desktop probes,
not whole Android acceptance. ARM64 API 30 shared-library compile/link passed;
phone parity/RAM remain separate gates. No installed file/default changed.
[Format, proof, limits and rerun](tools/phone-model-review/phonon-compact-weights-2026-11-30.md).

**December 1 resident-paging trial:** an opt-in owned-read-only-mmap path discards
encoder weight pages after validation and completed GEMMs. Same compact weights
and observed 6/30-second tokens; native three-cycle RSS peaks 37.0/65.3 MB, zero
swap. This does **not** establish roughly 350 MB physical RAM: OS file cache is
not reclaimed or fully budgeted. The separate delivered phone trial marks
physical memory unknown; no live default changed. Frozen patch, guards, ARM64
proof and cache caveat:
[`phonon-mmap-weights-2026-12-01.md`](tools/phone-model-review/phonon-mmap-weights-2026-12-01.md).
