"""Compare review policies on the frozen cross-family review results."""
import argparse
import json
import sys
from pathlib import Path

METRICS = Path(__file__).resolve().parents[1] / "docs/experiments/cross-family-review.metrics.json"
WEIGHT = {"blocker": 3, "real": 1}


def shown(value):
    return value if value.isprintable() else ascii(value)


def paired(cases, grade, reviewers, pilot):
    """Retain a case only when both policies have all their reviews."""
    keep, excluded = [], []
    reviewers = sorted(reviewers)
    for case_id, case in sorted(cases.items()):
        if case["pilot"] != pilot:
            continue
        runs, problems = case[grade], []
        for name in reviewers:
            if name not in runs:
                problems.append(f"{shown(name)} missing")
            elif runs[name]["exit"] != 0:
                problems.append(f"{shown(name)} exit {shown(str(runs[name]['exit']))}")
            elif runs[name]["parse_error"] is not None:
                problems.append(f"{shown(name)} parse error")
        if problems:
            excluded.append(f"excluded {shown(case_id)}: {', '.join(problems)}")
        else:
            keep.append(case)
    return keep, excluded


def total(runs, key, template):
    values = [run[key] for run in runs if run.get(key) is not None]
    value = template.format(sum(values)) if values else "unavailable"
    return f"{value} ({len(values)}/{len(runs)} runs)"


def describe(label, names, cases, grade):
    known = recalled = weight = recalled_weight = wrong = clean_wrong = clean_material = 0
    reviews = []
    for case in cases:
        runs = [case[grade][name] for name in names]
        reviews.extend(runs)
        defects = {kid: WEIGHT[defect["severity"]] for kid, defect in case["known"].items()}
        found = {kid for run in runs for kid in run["known_found"]}
        known += len(defects)
        recalled += len(found)
        weight += sum(defects.values())
        recalled_weight += sum(defects[kid] for kid in found)
        wrong += sum(run["wrong"] for run in runs)
        if case["kind"] == "clean":
            clean_wrong += sum(run["wrong"] for run in runs)
            clean_material += sum(run["material"] for run in runs)
    return [
        f"{label} {' + '.join(map(shown, names))}",
        f"  known defects found {recalled}/{known} (weighted {recalled_weight}/{weight})",
        f"  wrong findings {wrong}, {clean_wrong} on clean controls",
        f"  material findings on clean controls {clean_material}",
        f"  review cost {total(reviews, 'usd', 'USD {:.2f}')}, "
        f"total review time {total(reviews, 'wall_s', '{:g}s')}",
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", nargs="+", default=["claude-a", "claude-b"], metavar="REVIEWER")
    parser.add_argument("--candidate", nargs="+", default=["claude-a", "codex"], metavar="REVIEWER")
    parser.add_argument("--split", choices=("pilot", "held-out"), default="held-out")
    parser.add_argument("--grades", choices=("r3", "r2_strict", "r2_lenient"), default="r3")
    parser.add_argument("--metrics", type=Path, default=METRICS, help="frozen metrics JSON")
    args = parser.parse_args()
    policies = (("baseline", args.baseline), ("candidate", args.candidate))
    try:
        cases = json.loads(args.metrics.read_text(encoding="utf-8"))
        if not isinstance(cases, dict) or not cases:
            raise ValueError("expected a nonempty object of cases")
        reviewers = {name for case in cases.values() for name in case[args.grades]}
        for label, names in policies:
            if len(names) != len(set(names)):
                parser.error(f"{label} contains a repeated reviewer")
            if unknown := set(names) - reviewers:
                parser.error(f"{label} contains an unknown reviewer: {', '.join(map(shown, sorted(unknown)))}")
        common, excluded = paired(cases, args.grades, set(args.baseline) | set(args.candidate), args.split == "pilot")
        clean = sum(case["kind"] == "clean" for case in common)
        lines = [f"{args.split} ({args.grades}): {len(common)}/{len(common) + len(excluded)} paired cases, "
                 f"clean controls {clean}", *excluded]
        if common:
            for label, names in policies:
                lines.extend(describe(label, names, common, args.grades))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"rsi replay: {shown(str(args.metrics))}: {shown(str(error))}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    if not common:
        print("rsi replay: no paired cases", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
