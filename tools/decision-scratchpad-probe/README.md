# Scratchpad decision recheck — 2026-11-29

`run.py` invokes the actual upstream classic Laya or qev PyTorch inference code,
on the same frozen state/question rows used by the Pocket/Vela probes. No prompt
rewrite, training or app backend. Questions use the fixed keep/name/abstain order.
It warms once, runs each candidate separately on four CPU threads, and saves
per-row choices, probabilities, wall time and process peak RSS. Research output
must be outside the repository because frozen inputs include household speech.

The trial home is `/tmp/transcrust-decision-trials-20261129/`; the model registry
pins source revisions before downloads. Run with a Python environment containing
PyTorch, Transformers, tokenizers, safetensors, numpy and qev's `decider-ai==1.9.0`.
Laya's source is the pinned `rl_agent_api.py` and `rl_common.py` distributed beside
its checkpoint. The current Laya SDK defaults to a different Vega runtime; this
probe deliberately measures the classic weights named in the scratchpad.

```sh
PYTHONPATH=/tmp/transcrust-decision-trials-20261129/cached-packages:/tmp/transcrust-decision-trials-20261129/packages:/tmp/transcrust-decision-trials-20261129/decider-package tools/ultra-export/.venv/bin/python tools/decision-scratchpad-probe/run.py laya /tmp/transcrust-decision-trials-20261129/laya tools/pair-router-probe/vela3-onnx-2026-11-01/fast/expanded.json /tmp/transcrust-decision-trials-20261129/laya-results.json
```

Use `qev` and the `qev` model/output paths for the second trial. `--limit N`
selects the first N frozen rows for an initial compatibility probe; it is not a
complete repair/preservation score. The original question descriptions, including
abstain, remain unchanged.

Exact Git/LFS blob comparisons against the previous registry revisions found:

| Model | Latest revision | Actual changes |
|---|---|---|
| Pocket-Dec | `7d5b512f3fe579418c45a77b178da39273b2a114` | README and Chinese README only; weights, LoRA, decision head, temperature, tokenizer and inference code identical to tested `dfbe0aed3abd4caed175b883a4b462ed35184fad` |
| Laya root + bundled multilingual/typed | `ad9acb9735027bc4eabc1dfb2a15d58bfec0c772` | README only versus `fd4f9dbcf4fde222fd43174bdd4c3b08b789e4e1`; all three checkpoints and runtime source identical |
| GLiDE | `16fb9d63cc34d1b4b5a1fb7cbf2d9d4a3dd5ad71` | README only versus `6bda7ab91aeb36dcad6d27828a8871e548c7fc71`; checkpoint/readout, tokenizer, prompt and encoder code identical |

The generative `taobao-mnn/MNN-Pocket-0.3B` is a separate checkpoint from Dec.
Its current revision is `48fae9c0be6ec505e80f36f69b8ba21097f9f822`; its 723,137,248
byte weight SHA256 `24e182cebe433e9354dc35567d66c655888e7577ca7f6f71cea196a5b7da6276`
is identical to Dec's bundled base, but this trial omits the Dec adapter and head.
Use backend `pocket-base` with the `pocket-base/` model directory. Its distinct
generative formulation presents the same state/question/descriptions in the
published Qwen3 chat template (`enable_thinking=False`) and reads next-token
logits for A/B/C as keep/name/abstain. It saves the unrestricted next token and
probability mass assigned to those three tokens, so forced choices remain
visible. This is a bounded-choice prompt experiment, separate from the already
completed, rejected typed-head comparison in `tools/pocket-probe/README.md`.

`summarize.py RESULT.json ...` emits aggregate repairs, unwanted edits and
abstentions by context arm, without printing any household sentence. Its frozen
Ultra baseline check reproduces 8/8 repairs and 4/38 unwanted edits on single
sentences, 20/20 and 8/26 with neighboring context. These are the old comparison
surface, not today's full production grammar pipeline.

## Actual inference results

All three checkpoints completed all 132 frozen rows on November 29: 92 labelled
ordinary synthetic rows, eight separately scored diagnostics, and 32 unlabelled
phone candidate questions. No live model or app defaults changed. The two context
arms use the same frozen state and question descriptions as Pocket/Vela/Ultra;
quality comparisons are exact-input comparisons, not fresh audio or a production
pipeline evaluation.

| Model / formulation | Single sentence repairs; unwanted edits | Neighbor context repairs; unwanted edits | Both repairs; unwanted edits | Abstain / 92 |
|---|---|---|---|---|
| Ultra INT4, frozen baseline | 8/8; 4/38 | 20/20; 8/26 | 28/28; 12/64 | 2 |
| Pocket Dec, November 18 frozen result | 6/8; 10/38 | 13/20; 11/26 | 19/28; 21/64 | 32 |
| **Laya English, pinned upstream classic runtime** | 6/8; 12/38 | 13/20; 4/26 | 19/28; 16/64 | 6 |
| **Pocket base, constrained next token** | 0/8; 0/38 | 1/20; 0/26 | 1/28; 0/64 | 3 |
| **qev, pinned upstream runtime** | **7/8; 0/38** | 19/20; 9/26 | 26/28; 9/64 | 41 |

qev's **single sentence arm is the useful finding**: it preserved every ordinary
word on this surface while repairing seven of eight names (30 of 46 answers were
abstain). Adding neighboring context produced nine unwanted edits. That is a
repair/preservation tradeoff worth retaining for the current sentence-only design;
it does not demonstrate a win over today's rules-first Ultra pipeline. Laya lost
repairs and made more unwanted edits overall. Pocket base mostly kept everything:
all 32 phone answers were keep. Its median A/B/C probability mass was 0.9999991,
so the result was not produced by forcing three implausible next tokens.

Phone replay uses the original UTF-8 byte offsets and the original Rust scorer.
These are total word errors against the 79-word read-aloud, not per-candidate gold
labels (the frozen phone candidates have `want: null`).

| Model | Parakeet errors single / neighbor | Phonon errors single / neighbor |
|---|---|---|
| Raw phone ASR | 3 / 3 | 5 / 5 |
| Ultra INT4 frozen choices, rescored | 2 / 3 | 4 / 5 |
| Laya English | 2 / 3 | 4 / 4 |
| Pocket base | 3 / 3 | 5 / 5 |
| qev | 2 / 2 | 4 / 4 |

Fresh resource measurements: AMD Ryzen 7 PRO 6850U, four CPU threads, FP32,
one discarded warm-up, candidates run separately. No ASR model was loaded by the
probe. Other desktop load was uncontrolled. Ultra's old native packed-batch timing
is not a fresh speed control and is deliberately omitted.

| Model | Load | Median candidate | All 132 candidates | Process peak RSS |
|---|---|---|---|---|
| Laya English | 19.68 s | 330 ms | 43.70 s | 2.781 GiB |
| Pocket base | 3.77 s | 260 ms | 34.25 s | 2.428 GiB |
| qev | 4.92 s | 575 ms | 75.66 s | 4.592 GiB |

No quantized, Android, multilingual Laya or typed-decisions Laya inference was
run in this trial. No model promotion: qev's current-sentence preservation needs
rechecking against the current grammar-gated production corpus before any native
port or quantized/mobile work. These synthetic rows are constructed and correlated;
the phone evidence is one old read-aloud, not a general accuracy estimate.

Complete private results, transcripts, stdout/stderr, model SOURCE manifests and
SHA-verified payloads are under `/tmp/transcrust-decision-trials-20261129/`.
`*-results.json`, `*-summary.json`, and `*-phone.tsv` hold the result details.
`apply_phone.py` reconstructs transcripts outside the repo, and the original
`tools/pair-router-probe/phone-household-q8/score.rs` scores them. The new applier
reproduced the frozen Ultra 2/3 and 4/5 phone errors exactly.
