"""Apply frozen phone decisions exactly as the Pocket probe did (UTF-8 byte offsets)."""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("result", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    repo = Path(__file__).resolve().parents[2]
    if a.output.resolve().is_relative_to(repo):
        p.error("household transcripts must stay outside the repository")
    rows = json.loads(a.result.read_text())["rows"]
    a.output.mkdir(parents=True, exist_ok=True)
    for source in ["parakeet", "phonon"]:
        evidence = json.loads((repo / "tools/pair-router-probe/phone-household-q8/evidence" /
            f"{source}-decision.json").read_text())
        for arm in ["single", "two"]:
            text = evidence["input"].encode("utf-8")
            candidates = [row["case"]["candidate"] for row in rows
                if row["case"]["source"] == source and row["case"]["arm"] == arm
                and row["choice"] == "name"]
            for candidate in sorted(candidates, key=lambda c: c["start"], reverse=True):
                start, end = candidate["start"], candidate["end"]
                if text[start:end] != candidate["heard"].encode("utf-8"):
                    raise ValueError("frozen candidate occurrence span mismatch")
                text = text[:start] + candidate["canonical"].encode("utf-8") + text[end:]
            (a.output / f"{source}-{arm}.txt").write_bytes(text)


if __name__ == "__main__":
    main()
