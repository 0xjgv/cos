import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stubs  # noqa: E402
from wake_harness import REAL_EFFECTS, URL, Wakes, after_do, conv, footer, pr_facts  # noqa: E402

import effects  # noqa: E402

# The commands deliver.act, deliver.close and deliver.popup run, each a script that reads and logs in its stub
# directory beside bin/ (effects.as_reason runs reason-network with a bare environment).
# reason-network: `who` reads who-<CLAUDE_CODE_SESSION_ID>.json, else no session; `send` logs to reason-network.log
# and lands in sessions.jsonl unless it is a pop-up.
REASON = r"""import json, os, sys
d, args = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stub"), sys.argv[1:]
if args[:1] == ["who"]:
    f = os.path.join(d, f"who-{os.environ.get('CLAUDE_CODE_SESSION_ID', '')}.json")
    print(open(f).read() if os.path.exists(f) else json.dumps({"person": "me", "sessions": []}))
elif args[:1] == ["send"]:
    with open(os.path.join(d, "reason-network.log"), "a") as f:
        f.write(" ".join(args) + "\n")
    if args[1] != "--notify":
        with open(os.path.join(d, "sessions.jsonl"), "a") as f:
            f.write(json.dumps({"to": args[-2], "text": args[-1]}) + "\n")
"""
# rex: a block is a pane while pane-<id>.json holds what `rex block call` answers for it; `new` and `run` run their
# command.
REX = r"""import json, os, subprocess, sys
d, args = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stub"), sys.argv[1:]
if args[:1] == ["--autostart=false"]:
    args = args[3:] if args[1:3] == ["--timeout", "8s"] else args[1:]
pane = lambda block: os.path.join(d, f"pane-{block.split(':', 1)[-1]}.json")
if args[:2] == ["session", "inspect"]:
    if not os.path.exists(pane(args[2])):
        sys.exit(print(f'Error: session target "{args[2]}" not found', file=sys.stderr) or 3)
    print(json.dumps({"session_id": "session:p"}))
elif args[:2] == ["block", "call"]:
    print(json.dumps(json.loads(open(pane(args[args.index("-b") + 1])).read())[args[-1]]))
elif args[:2] == ["ls", "--json"]:
    print(json.dumps({"sessions": []}))
elif args[:1] in (["new"], ["run"]):
    subprocess.run(args[args.index("--") + 1:], check=True)
    print(json.dumps({"session_id": "session:new"}))
else:
    sys.exit(print(f"stub rex: {args}", file=sys.stderr) or 1)
"""
# claude: a resume lands in sessions.jsonl as "claude <its arguments>" with the prompt it was given.
CLAUDE = r"""import json, os, sys
d, args = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stub"), sys.argv[1:]
with open(os.path.join(d, "sessions.jsonl"), "a") as f:
    f.write(json.dumps({"to": " ".join(["claude", *args[:args.index("--")]]), "text": args[-1]}) + "\n")
"""
LOGGED = r"""import os, sys
d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stub")
with open(os.path.join(d, os.path.basename(sys.argv[0]) + ".log"), "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
sys.exit(1)
"""
AGENT = {"process": {"foreground": {"name": "2.1.332"}},
         "program_status": {"records": [{"state": "idle", "updated_at": "2026-11-28T14:45:00+01:00"}]}}


class RealOutsideTests(Wakes, unittest.TestCase):
    """A pass with the real outside, wakes.Effects (deliver.act, deliver.close, deliver.popup, effects.packet), and
    the commands it runs stubbed: what reaches a session, and what a close request gets back."""

    def setUp(self):
        super().setUp()
        self.stubs, bin_dir, self.home, self.wt = (self.dir / d for d in ("stub", "bin", "home", "wt"))
        for d in (self.stubs, bin_dir, self.home, self.wt):
            d.mkdir()
        py = f"#!{sys.executable} -S\n"
        for name, text in (("reason-network", REASON), ("rex", REX), ("claude", CLAUDE), ("rex-agents", LOGGED),
                           ("gh", LOGGED)):
            stubs.link(bin_dir / name, py + text)
        env = mock.patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home),
                                           "REASON_NETWORK": str(bin_dir / "reason-network"),
                                           "XDG_STATE_HOME": str(self.dir / "xdg"), "COS_GH_BIN": str(bin_dir / "gh")})
        env.start()
        self.addCleanup(env.stop)
        for key in ("LEDGER_AS", "CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID",
                    "CLAUDECODE"):
            os.environ.pop(key, None)
        reason = mock.patch.object(effects, "REASON", str(bin_dir / "reason-network"))
        reason.start()
        self.addCleanup(reason.stop)
        self.fx = REAL_EFFECTS()

    def entry(self, n, via="push"):
        return {"conv": conv(n, 1), "address": "", "worktree": str(self.wt), "via": via, "pane": f"block:{n}-1",
                "cwd": str(self.wt)}

    def live(self, n):
        """PR n's session runs here: Reason resolves it to me/s<n>, and its pane runs Claude Code."""
        (self.stubs / f"who-c{n}-1.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": f"me/s{n}", "since": 1}]}))
        (self.stubs / f"pane-{n}-1.json").write_text(json.dumps(AGENT))

    def arrived(self, n):
        try:
            got = [json.loads(line) for line in (self.stubs / "sessions.jsonl").read_text().splitlines()]
        except OSError:
            return []
        return [(r["to"], r["text"]) for r in got if URL.format(n) in r["text"]]

    def sent(self):
        try:
            return (self.stubs / "reason-network.log").read_text().splitlines()
        except OSError:
            return []

    def assert_a_wake(self, text, n):
        lines = text.split("\n")
        self.assertTrue(lines[0].startswith(f"WAKE ci-failed · {URL.format(n)} @ aaaaaaa"), lines[0])
        self.assertEqual(after_do(text), footer())

    def test_a_live_session_gets_its_wake_from_its_machines_deliver(self):
        self.live(701)
        self.call_subscribe(701, self.entry(701))
        self.run_pass({URL.format(701): pr_facts(701)})
        [(to, text)] = self.arrived(701)
        self.assertEqual(to, "me/s701")
        self.assert_a_wake(text, 701)
        st = self.state(701)
        self.assertEqual((st["owner"], st["pending"]["phase"], "started" in st["pending"]),
                         (conv(701, 1), "delivered", False))

    def test_a_gone_session_is_resumed_with_its_wake(self):
        transcript = self.home / ".claude" / "projects" / "-wt" / "c702-1.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("{}\n")
        self.call_subscribe(702, self.entry(702))
        self.run_pass({URL.format(702): pr_facts(702)})
        [(to, text)] = self.arrived(702)
        self.assertEqual(to, "claude --resume c702-1")
        self.assert_a_wake(text, 702)
        st = self.state(702)
        self.assertEqual((st["owner"], st["pending"]["phase"], st["pending"]["started"]), (conv(702, 1), "delivered", True))
        self.assertEqual(self.sent(), [], "no Reason send")

    def test_a_merged_prs_end_notice_reaches_its_push_only_session(self):
        url = URL.format(704)
        self.live(704)
        self.call_subscribe(704, self.entry(704))
        self.run_pass({url: pr_facts(704, state="MERGED", flags=())})
        notice = f"cos: {url} merged; nothing more comes. Carry on with what waited on it, if anything."
        self.assertEqual(self.arrived(704), [("me/s704", notice)])
        st = self.state(704)
        self.assertEqual((list(st["told"]), "ended" in st), ([conv(704, 1)], True))
        # The close request that follows the notice reaches this machine's deliver.close, which finds no task here.
        close = st["sessions"][conv(704, 1)]["close"]
        self.assertEqual((close["result"], close["why"], close["due"]), (
            "delivered", f"no open task here has {conv(704, 1)} as the lead of {url}; nothing to close", None))

    def test_a_pop_up_goes_to_the_person_machine_json_names_as_notify(self):
        url = URL.format(5)
        self.machine_json(person="me", notify="phone")
        self.call_subscribe(5, self.entry(5, via="watch"))
        self.run_pass({url: pr_facts(5, flags=(), review="APPROVED")})
        self.assertEqual([line for line in self.sent() if url in line], [
            f"send --notify phone/cos-actions cos o/r#5: t {url} is ready to merge (review APPROVED, checks green); "
            "cos queue lists it"])


if __name__ == "__main__":
    unittest.main()
