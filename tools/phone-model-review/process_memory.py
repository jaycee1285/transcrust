"""Sample only a launched child process, never the Python monitor's memory."""
import argparse
import json
from pathlib import Path
import subprocess
import time


def sample(pid):
    root = Path("/proc") / str(pid)
    def fields(path):
        try:
            return {line.split(":", 1)[0]: int(line.split()[1])
                    for line in path.read_text().splitlines()
                    if ":" in line and len(line.split()) > 1 and line.split()[1].isdigit()}
        except (FileNotFoundError, ProcessLookupError):
            return {}
    rollup, status = fields(root / "smaps_rollup"), fields(root / "status")
    rss, swap = rollup.get("Rss", 0), status.get("VmSwap", 0)
    return {"rss_kib": rss, "pss_kib": rollup.get("Pss", 0),
            "hwm_kib": status.get("VmHWM", 0), "swap_kib": swap,
            "rss_plus_swap_kib": rss + swap}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cwd", type=Path, default=Path("/tmp"))
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("command required")
    if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error("runtime output must stay outside the repository")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    peaks = {key: 0 for key in sample(0)}
    start = time.perf_counter()
    with args.output.with_suffix(".stdout.log").open("wb") as stdout:
        process = subprocess.Popen(command, cwd=args.cwd, stdout=stdout, stderr=subprocess.STDOUT)
        count = 0
        while process.poll() is None:
            for key, value in sample(process.pid).items():
                peaks[key] = max(peaks[key], value)
            count += 1
            time.sleep(0.01)
    ceiling_observed = max(peaks["rss_plus_swap_kib"], peaks["hwm_kib"] + peaks["swap_kib"]) * 1024
    report = {"command": command, "pid": process.pid, "returncode": process.returncode,
              "seconds": time.perf_counter() - start, "samples": count, "peaks": peaks,
              "conservative_peak_bytes": ceiling_observed,
              "rss_plus_swap_under_350MB": process.returncode == 0 and peaks["rss_kib"] > 0 and ceiling_observed < 350_000_000}
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
