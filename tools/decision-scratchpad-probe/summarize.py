"""Print aggregate scores only; no household text is printed."""
import json
from pathlib import Path
import statistics
import sys


def summarize(path):
    data = json.loads(Path(path).read_text())
    rows = data["rows"]
    groups = {}
    phone_groups = {}
    for row in rows:
        case = row["case"]
        if case["source"] != "synthetic":
            # Phone rows carry no per-candidate gold label; count choices, never call them errors.
            group = phone_groups.setdefault(f"{case['source']}/{case['arm']}",
                dict(n=0, name_choices=0, abstentions=0))
            group["n"] += 1
            group["name_choices"] += row["choice"] == "name"
            group["abstentions"] += row["choice"] == "abstain"
            continue
        if case["split"] == "diagnostic":
            continue
        group = groups.setdefault(case["arm"], dict(repairs=0, repair_total=0,
            unwanted=0, preservation_total=0, abstentions=0))
        repair = case["want"] == "name"
        group["repair_total"] += repair
        group["preservation_total"] += not repair
        group["repairs"] += repair and row["choice"] == "name"
        group["unwanted"] += not repair and row["choice"] == "name"
        group["abstentions"] += row["choice"] == "abstain"
    times = [row["seconds"] for row in rows if "seconds" in row]
    masses = [row["option_token_probability_mass"] for row in rows
              if "option_token_probability_mass" in row]
    return {"file": str(path), "rows": len(rows), "groups": groups, "phone_groups": phone_groups,
            "load_seconds": data.get("load_seconds"),
            "median_candidate_seconds": statistics.median(times) if times else None,
            "total_candidate_seconds": sum(times) if times else None,
            "median_option_token_probability_mass": statistics.median(masses) if masses else None,
            "peak_rss_kib": data.get("peak_rss_kib")}


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(json.dumps(summarize(path), sort_keys=True))
