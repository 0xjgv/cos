#!/usr/bin/env python3
"""Pull the findings JSON out of an agy review output, shuffle, relabel F1..Fn without reviewer identity.
Usage: findings.py <review output.json> <findings.json out> <key.json out>"""
import json
import random
import re
import sys

src, out, key_out = sys.argv[1:]
raw = json.load(open(src))
text = raw.get("response", "") if isinstance(raw, dict) else ""


def last_findings(t):
    # The last JSON object in the text that parses and has "findings".
    for m in reversed(list(re.finditer(r"\{", t))):
        try:
            obj, _ = json.JSONDecoder().raw_decode(t[m.start():])
        except ValueError:
            continue
        if isinstance(obj, dict) and "findings" in obj:
            return obj
    return None


obj = last_findings(text)
if obj is None:
    print(f"no findings JSON in {src}", file=sys.stderr)
    sys.exit(1)
items = list(obj["findings"])
order = list(range(len(items)))
random.Random(len(text)).shuffle(order)
pooled, key = [], {}
for n, i in enumerate(order, 1):
    f = items[i]
    pooled.append({"id": f"F{n}", **{k: f.get(k) for k in ("file", "line", "severity", "claim", "failure_scenario")}})
    key[f"F{n}"] = {"reviewer": "gemini", "index": i}
json.dump(pooled, open(out, "w"), indent=1)
json.dump(key, open(key_out, "w"), indent=1)
print(f"{len(pooled)} findings")
