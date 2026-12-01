"""Resume a pinned large HF payload in bounded parallel HTTP ranges.

The original partial prefix is retained. The final file is published only after
matching the upstream LFS SHA256 and byte length supplied on the command line.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import shutil
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("url")
    p.add_argument("destination", type=Path)
    p.add_argument("size", type=int)
    p.add_argument("sha256")
    p.add_argument("--jobs", type=int, default=8)
    a = p.parse_args()
    if a.jobs < 1 or a.size < 1:
        p.error("positive size and jobs required")
    repo = Path(__file__).resolve().parents[2]
    if a.destination.resolve().is_relative_to(repo):
        p.error("payload must stay outside repo")
    partial = a.destination.with_name(a.destination.name + ".partial")
    start = partial.stat().st_size if partial.exists() else 0
    if start > a.size:
        p.error("partial is larger than expected file")
    work = a.destination.with_name(a.destination.name + ".ranges")
    work.mkdir(parents=True, exist_ok=True)
    # Preserve received prefixes of interrupted ranges too. Small requests avoid
    # losing tens of MB whenever the server resets a long download stream.
    pieces = [(0, start, partial)] if start else []
    for path in work.iterdir():
        bounds = path.name.split("-")
        if len(bounds) != 2 or not all(x.isdigit() for x in bounds):
            continue
        lo, hi = map(int, bounds)
        length = path.stat().st_size
        if length > hi - lo + 1 or hi >= a.size:
            p.error(f"invalid cached range {path}")
        if length:
            pieces.append((lo, lo + length, path))
    pieces.sort()
    cursor, gaps = 0, []
    for lo, end, path in pieces:
        if lo < cursor:
            p.error(f"overlapping cached ranges at {path}; stop all other writers")
        if lo > cursor:
            gaps.append((cursor, lo))
        cursor = end
    if cursor < a.size:
        gaps.append((cursor, a.size))
    stride = 1024 * 1024
    ranges = [(n, min(n + stride, end) - 1)
              for lo, end in gaps for n in range(lo, end, stride)]
    print("retained bytes", sum(end - lo for lo, end, _ in pieces),
          "missing chunks", len(ranges), flush=True)

    def get(bounds):
        lo, hi = bounds
        dest = work / f"{lo}-{hi}"
        if not dest.exists() or dest.stat().st_size != hi - lo + 1:
            subprocess.run(["curl", "--fail", "--location", "--http1.1", "--silent",
                            "--show-error", "--retry", "5", "--retry-all-errors",
                            "--connect-timeout", "30", "--range", f"{lo}-{hi}",
                            a.url, "--output", str(dest)], check=True)
        if dest.stat().st_size != hi - lo + 1:
            raise ValueError(f"server did not return requested range: {dest}")
        print("received", lo, hi, flush=True)
        return dest

    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        parts = list(pool.map(get, ranges))
    pieces.extend((lo, hi + 1, path) for (lo, hi), path in zip(ranges, parts))
    pieces.sort()
    assembled = work / "assembled"
    with assembled.open("wb") as out:
        for _, _, path in pieces:
            with path.open("rb") as src:
                shutil.copyfileobj(src, out)
    with assembled.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    if assembled.stat().st_size != a.size or sha != a.sha256:
        raise ValueError(f"payload verification failed: {sha}")
    if a.destination.exists():
        p.error("destination already exists; refusing overwrite")
    assembled.rename(a.destination)
    print("verified", a.destination, a.size, sha, flush=True)


if __name__ == "__main__":
    main()
