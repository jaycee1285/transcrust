"""Run Laya, qev, or generative Pocket on existing frozen decision rows.

The input can contain household speech: output MUST stay outside the repository.
This is research PyTorch inference, never an application backend.
"""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import resource
import sys
import time


def main():
    p = argparse.ArgumentParser()
    p.add_argument("backend", choices=["laya", "qev", "pocket-base"])
    p.add_argument("model", type=Path)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    repo = Path(__file__).resolve().parents[2]
    if a.output.resolve().is_relative_to(repo):
        p.error("research output must stay outside the repository")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", USE_TF="0")
    import torch

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    sys.path.insert(0, str(a.model.resolve()))
    start = time.perf_counter()
    if a.backend == "laya":
        from rl_agent_api import RLAgent

        model = RLAgent(str(a.model), device="cpu")
        decide = model.system_one
    elif a.backend == "qev":
        from qev import QEV

        model = QEV.from_pretrained(str(a.model), device="cpu", backend="transformers")
        decide = model.decide
    else:
        from transformers import AutoModelForCausalLM, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(a.model)
        model = AutoModelForCausalLM.from_pretrained(a.model, dtype=torch.float32,
            attn_implementation="sdpa").eval()
        letters = [tokenizer.encode(x, add_special_tokens=False) for x in "ABC"]
        if any(len(x) != 1 for x in letters):
            raise ValueError("letter readout requires exactly one token per option")
        letter_ids = [x[0] for x in letters]

        @torch.inference_mode()
        def decide(state, questions):
            q = questions["decision"]
            options = list(q["criteria"])
            prompt = "State:\n" + state + "\n\nQuestion:\n" + q["instructions"]
            for letter, key in zip("ABC", options, strict=True):
                prompt += f"\n{letter}. {key}: {q['criteria'][key]}"
            prompt += "\n\nAnswer with exactly one letter A, B, or C."
            ids = tokenizer.apply_chat_template([{"role": "user", "content": prompt}],
                add_generation_prompt=True, enable_thinking=False, return_tensors="pt")
            if hasattr(ids, "keys"):
                ids = ids["input_ids"]
            # Only the final next-token distribution is read; skip unused prompt-position LM heads.
            logits = model(input_ids=ids, use_cache=False, logits_to_keep=1).logits[0, -1].float()
            probs = torch.softmax(logits[letter_ids], dim=0).tolist()
            unconstrained = torch.softmax(logits, dim=0)
            return {"decision": {"choice": options[max(range(3), key=probs.__getitem__)],
                "probabilities": dict(zip(options, probs, strict=True)),
                "option_token_probability_mass": unconstrained[letter_ids].sum().item(),
                "unconstrained_next_token": tokenizer.decode([int(logits.argmax())]),
                "input_tokens": int(ids.shape[-1])}}
    load = time.perf_counter() - start
    source = json.loads(a.input.read_text())
    rows = source["rows"][:a.limit]
    # Same question, state and fixed keep/name/abstain order as the native Pocket probe.
    def question(row):
        q = dict(row["question"])
        q["criteria"] = {key: q["criteria"][key] for key in ["keep", "name", "abstain"]}
        return {"decision": q}

    decide(rows[0]["state"], question(rows[0]))
    results = []
    for i, row in enumerate(rows):
        start = time.perf_counter()
        result = decide(row["state"], question(row))
        answer = result.get("answers", result)["decision"]
        results.append({"case": row["case"], "state": row["state"],
                        "question": question(row)["decision"], **answer,
                        "seconds": time.perf_counter() - start})
        print(f"{a.backend} {i + 1}/{len(rows)} {answer.get('choice')}", flush=True)
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(json.dumps({"backend": a.backend, "model": str(a.model),
            "source": str(a.input), "load_seconds": load,
            "torch": torch.__version__, "transformers": importlib.metadata.version("transformers"),
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "rows": results}, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
