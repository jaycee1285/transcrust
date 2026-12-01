"""Pinned, checksummed research downloads; payloads stay outside the repository."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("repo")
    p.add_argument("revision")
    p.add_argument("destination", type=Path)
    p.add_argument("files", nargs="+")
    a = p.parse_args()
    root = a.destination.resolve()
    repo_root = Path(__file__).resolve().parents[2]
    if root.is_relative_to(repo_root):
        p.error("model payloads must live outside the repository")
    root.mkdir(parents=True, exist_ok=True)
    manifest = {"repo": a.repo, "revision": a.revision, "files": {}}
    for name in a.files:
        dest = root / name
        if not dest.resolve().is_relative_to(root):
            p.error("file escapes destination")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            part = dest.with_name(dest.name + ".partial")
            subprocess.run(["curl", "--fail", "--location", "--http1.1", "--retry", "3",
                            "--retry-all-errors", "--continue-at", "-", "--silent",
                            "--show-error", f"https://huggingface.co/{a.repo}/resolve/{a.revision}/{name}",
                            "--output", str(part)], check=True)
            part.rename(dest)
        h = hashlib.file_digest(dest.open("rb"), "sha256").hexdigest()
        manifest["files"][name] = {"bytes": dest.stat().st_size, "sha256": h}
        print(name, dest.stat().st_size, h, flush=True)
    (root / "SOURCE.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
