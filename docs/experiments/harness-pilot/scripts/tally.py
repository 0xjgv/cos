#!/usr/bin/env python3
"""Token tally per leg, from transcripts on disk, priced at list API rates.

Claude: every ~/.claude/projects/<slug>/*.jsonl (and <session>/subagents/*.jsonl) whose slug is the leg's worktree;
usage per assistant message, deduplicated by message id, priced by the message's model.
Codex: every rollout under ~/.codex/sessions/<since day..> whose session_meta cwd is under the leg's worktree;
per-request usage from each token_count event's last_token_usage (deduplicated by its running total), priced by
request size (OpenAI's >272K-input tier).
Usage: tally.py <leg-name> <worktree> <since-iso> <out.json>
"""
import glob
import json
import os
import sys
from pathlib import Path

leg, worktree, since, out = sys.argv[1:]
M = 1e6
# USD per 1M tokens. Claude: anthropic claude-api skill table (cached 2026-11-03); cache write 1.25x (5m) / 2x (1h).
CLAUDE = {
    "claude-opus-5-5": dict(inp=4.00, w5=5.00, w1h=8.00, read=0.20, out=20.00),
    "claude-fable-5-2": dict(inp=8.00, w5=10.00, w1h=16.00, read=0.20, out=40.00),
    "claude-sonnet-5-5": dict(inp=2.00, w5=2.50, w1h=4.00, read=0.10, out=10.00),
    "claude-haiku-5-5": dict(inp=0.10, w5=0.125, w1h=0.20, read=0.01, out=0.50),
}
# OpenAI developers.openai.com/api/docs/pricing, standard tier, fetched 2026-12-02: (short, long >272K input).
OPENAI = {
    "gpt-6.2-sol": (dict(inp=2.00, read=0.10, out=10.00), dict(inp=4.00, read=0.20, out=15.00)),
    "gpt-6.2-astra": (dict(inp=8.00, read=0.40, out=40.00), dict(inp=16.00, read=0.80, out=60.00)),
}


def claude_slug(p):
    return "".join(c if c.isalnum() else "-" for c in p)


def claude_files(wt):
    files = []
    for d in glob.glob(os.path.expanduser("~/.claude/projects/*")):
        if os.path.basename(d) == claude_slug(wt) or os.path.basename(d).startswith(claude_slug(wt) + "-"):
            files += glob.glob(f"{d}/*.jsonl") + glob.glob(f"{d}/*/subagents/*.jsonl")
    return sorted(files)


def tally_claude(files):
    seen, by_model, unknown = set(), {}, set()
    first = last = None
    for f in files:
        for line in open(f, errors="replace"):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            ts = e.get("timestamp")
            if ts:
                first = min(first or ts, ts)
                last = max(last or ts, ts)
            m = e.get("message") or {}
            u = m.get("usage")
            if e.get("type") != "assistant" or not u or m.get("model") in (None, "<synthetic>"):
                continue
            key = (m.get("id"), e.get("requestId"))
            if key in seen:
                continue
            seen.add(key)
            cc = u.get("cache_creation") or {}
            w1h = cc.get("ephemeral_1h_input_tokens", 0)
            w5 = u.get("cache_creation_input_tokens", 0) - w1h
            t = by_model.setdefault(m["model"], dict(requests=0, input=0, cache_write_5m=0, cache_write_1h=0,
                                                     cache_read=0, output=0))
            t["requests"] += 1
            t["input"] += u.get("input_tokens", 0)
            t["cache_write_5m"] += w5
            t["cache_write_1h"] += w1h
            t["cache_read"] += u.get("cache_read_input_tokens", 0)
            t["output"] += u.get("output_tokens", 0)
    usd = 0.0
    for model, t in by_model.items():
        p = next((v for k, v in CLAUDE.items() if model.startswith(k)), None)
        if p is None:
            unknown.add(model)
            continue
        t["usd"] = round((t["input"] * p["inp"] + t["cache_write_5m"] * p["w5"] + t["cache_write_1h"] * p["w1h"]
                          + t["cache_read"] * p["read"] + t["output"] * p["out"]) / M, 4)
        usd += t["usd"]
    return dict(files=files, by_model=by_model, usd=round(usd, 4), unpriced_models=sorted(unknown),
                first=first, last=last)


def codex_files(wt, since_day):
    files = []
    for f in sorted(glob.glob(os.path.expanduser("~/.codex/sessions/*/*/*/rollout-*.jsonl"))):
        day = "-".join(Path(f).parts[-4:-1])
        if day < since_day:
            continue
        with open(f, errors="replace") as fh:
            try:
                meta = json.loads(fh.readline()).get("payload", {})
            except ValueError:
                continue
        if str(meta.get("cwd", "")).startswith(wt):
            files.append(f)
    return files


def tally_codex(files):
    by_model, per_file, unknown = {}, {}, set()
    first = last = None
    for f in files:
        model, prev_total = None, None
        for line in open(f, errors="replace"):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            ts = e.get("timestamp")
            if ts:
                first = min(first or ts, ts)
                last = max(last or ts, ts)
            p = e.get("payload") or {}
            if e.get("type") == "turn_context" and p.get("model"):
                model = p["model"]
            if e.get("type") == "session_meta":
                per_file[f] = dict(id=p.get("id"), source=p.get("source"), thread_source=p.get("thread_source"))
            if p.get("type") != "token_count" or not p.get("info"):
                continue
            total = p["info"]["total_token_usage"].get("total_tokens")
            if total == prev_total:
                continue
            prev_total = total
            lu = p["info"]["last_token_usage"]
            m = model or "unknown"
            t = by_model.setdefault(m, dict(requests=0, input_uncached=0, cached_input=0, cache_write=0, output=0,
                                            reasoning_output=0, long_ctx_requests=0, usd=0.0))
            cached = lu.get("cached_input_tokens", 0)
            unc = lu.get("input_tokens", 0) - cached
            t["requests"] += 1
            t["input_uncached"] += unc
            t["cached_input"] += cached
            t["cache_write"] += lu.get("cache_write_input_tokens", 0)
            t["output"] += lu.get("output_tokens", 0)
            t["reasoning_output"] += lu.get("reasoning_output_tokens", 0)
            prices = OPENAI.get(m)
            if prices is None:
                unknown.add(m)
                continue
            long_ctx = lu.get("input_tokens", 0) > 272_000
            t["long_ctx_requests"] += long_ctx
            pr = prices[long_ctx]
            # output_tokens already includes reasoning tokens (last_usage_includes_reasoning).
            t["usd"] += (unc * pr["inp"] + cached * pr["read"] + lu.get("output_tokens", 0) * pr["out"]) / M
    usd = 0.0
    for t in by_model.values():
        t["usd"] = round(t["usd"], 4)
        usd += t["usd"]
    return dict(files=per_file, by_model=by_model, usd=round(usd, 4), unpriced_models=sorted(unknown),
                first=first, last=last)


res = dict(leg=leg, worktree=worktree, claude=tally_claude(claude_files(worktree)),
           codex=tally_codex(codex_files(worktree, since[:10].replace("-", "-"))))
res["usd_total"] = round(res["claude"]["usd"] + res["codex"]["usd"], 4)
json.dump(res, open(out, "w"), indent=1)
print(json.dumps({k: res[k] for k in ("leg", "usd_total")}),
      json.dumps({"claude": res["claude"]["by_model"], "codex": res["codex"]["by_model"]}, indent=None)[:1500])
