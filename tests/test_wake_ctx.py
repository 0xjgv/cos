"""PR handlers on an in-memory Restate context: what a shared read sees at each point where the handler awaits, and
the delayed sends it makes. The cases run under the harness's Python, which has restate-sdk (uv when this one
lacks it)."""
import asyncio
import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT

URL, KEY, A = "https://github.com/o/r/pull/1", "aaaaaaa1/ci-failed/", "claude-code:c1"
LAST = {"state": "OPEN", "flags": ["ci-failed"], "wake_key": KEY, "sha": "aaaaaaa1"}
ENTRY = {"conv": A, "address": "a/s1", "person": "me", "pane": "block:1", "cwd": "/w/1"}


class Ctx:
    """A virtual object's context: its state, the state a shared handler reads at each await, and its sends."""

    def __init__(self, state, now):
        self.state, self.now, self.reads, self.sends = copy.deepcopy(state), now, [], []

    def key(self):
        return URL

    def request(self):
        return type("Request", (), {"id": "inv_test"})()

    async def get(self, name, type_hint=None):
        self.reads.append(copy.deepcopy(self.state))
        return copy.deepcopy(self.state.get(name))

    async def time(self):
        self.reads.append(copy.deepcopy(self.state))
        return self.now

    def set(self, name, value):
        self.state[name] = copy.deepcopy(value)

    def clear(self, name):
        self.state.pop(name, None)

    def object_send(self, handler, key, arg, send_delay=None, idempotency_key=None):
        self.sends.append({"handler": handler.__name__, "arg": arg,
                           "delay": send_delay.total_seconds() if send_delay else None})


def migrating_load():
    """PR state an earlier build kept, its wake offered to A: the gen a shared read finds at each await of load."""
    from cos.bin import ingress
    from cos.durable import objects
    pending = {"key": KEY, "to": A, "at": "2026-11-01T00:00:00Z", "gen": "inv_1", "phase": "offered", "tried": []}
    ctx = Ctx({"subscribers": [ENTRY], "last": LAST, "pending": pending, "wake": {"key": KEY, "packet": "WAKE"}},
              1793491300)
    asyncio.run(objects.load(ctx))
    return {"gens": [ingress.wakes_of(seen).get(KEY, {}).get("gen") for seen in ctx.reads],
            "left": sorted(k for k in ingress.LEGACY if k in ctx.state)}


def first_delivery():
    """A's report that the wake offered to it at now was delivered: the delay of the ack timer it arms."""
    from cos.durable import objects
    wake = {"packet": "WAKE", "phase": "offered", "to": A, "gen": "inv_1", "at": "2026-11-01T00:00:00Z", "tried": [],
            "sent": {A: 100}, "read": {}, "backoff": {}}
    ctx = Ctx({"subscribers": [ENTRY], "last": LAST, "wakes": {KEY: wake}}, 100.99)
    asyncio.run(objects.report.__wrapped__(ctx, {"owner": A, "key": KEY, "gen": "inv_1", "result": "delivered",
                                                 "why": "", "address": "", "started": False}))
    return [s["delay"] for s in ctx.sends if s["handler"] == "timeout"]


def run(case, **env):
    got = subprocess.run([*durable_harness.python_argv(), __file__, case], cwd=ROOT, capture_output=True, text=True,
                         timeout=120, env={**os.environ, **env})
    if got.returncode:
        raise AssertionError(got.stderr)
    return json.loads(got.stdout)


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class ContextTests(unittest.TestCase):
    def test_a_shared_read_while_an_earlier_builds_wake_is_rebuilt_always_finds_its_offer(self):
        got = run("migrating_load")
        self.assertGreater(len(got["gens"]), 1)
        self.assertEqual(got, {"gens": ["inv_1"] * len(got["gens"]), "left": []})

    def test_a_first_delivery_arms_its_ack_timer_for_the_whole_ack_delay(self):
        self.assertEqual(run("first_delivery", COS_ACK_S="0.5"), [0.5])


if __name__ == "__main__":
    if sys.argv[1:2] in (["migrating_load"], ["first_delivery"]):
        sys.path.insert(0, str(ROOT))
        print(json.dumps(globals()[sys.argv[1]]()))
    else:
        unittest.main()
