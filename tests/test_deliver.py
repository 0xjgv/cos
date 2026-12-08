"""`cos teammate host`'s deliver action (cos/bin/deliver.py) through the cos-actions listener, against stub rex,
rex-agents, ledger, claude and reason-network that read one world file and log every call."""
import fcntl
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import effects  # noqa: E402

from cos import teammate  # noqa: E402

# Each stub logs {cmd, argv (rex's without its connection flags), conv, dir, as} and answers from world.json. The box path is baked in: Reason runs with a
# stripped environment.
STUB = r"""#!/usr/bin/env python3
import json, os, pathlib, sys, time
box, cmd, args = pathlib.Path(BOX), pathlib.Path(sys.argv[0]).name, sys.argv[1:]
world = json.loads((box / "world.json").read_text())
conv = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID")
if cmd == "rex":
    args = [a for a in args if a not in ("--autostart=false", "--timeout", "8s")]
if cmd == "rex-agents" and args == ["resume", "--help"]:
    sys.exit(print("--tab | --new-session [LABEL] | --with WORKER"))
with (box / "calls.jsonl").open("a") as f:
    f.write(json.dumps({"cmd": cmd, "argv": args, "conv": conv, "dir": os.environ.get("LEDGER_DIR"),
                        "as": os.environ.get("LEDGER_AS")}) + "\n")
def out(value):
    print(json.dumps(value))
    sys.exit(0)
if cmd == "reason-network":
    if args[0] == "listen":
        inbox = box / f"inbox-{args[args.index('--as') + 1]}"
        if inbox.exists():
            print(inbox.read_text())
            inbox.unlink()
            sys.exit(0)
        sys.exit(1)
    if args[:2] == ["who", "--json"]:
        if world.get("who_fails"):
            sys.exit(1)
        if "who" in world:
            out(world["who"])
        live = conv in world.get("live", [])
        out({"sessions": [{"is_me": True, "status": "active", "address": f"lp/s-{conv}", "since": 1}] if live else []})
    if args[0] == "send":
        sys.exit(world.get("send_rc", 0))
if cmd == "rex":
    if world.get("rex_down"):
        sys.exit(print("Error: cannot reach the Rex server", file=sys.stderr) or 1)
    # As in Rex: a block outside the default session is found by `session inspect`, or by a call scoped to it.
    if args[:2] == ["session", "inspect"]:
        if args[2] not in world.get("panes", {}):
            sys.exit(print(f'Error: session target "{args[2]}" not found', file=sys.stderr) or 3)
        out({"session_id": "session:p"})
    if args[:2] == ["block", "call"]:
        pane = world.get("panes", {}).get(args[args.index("-b") + 1])
        if pane is None or args[2:4] != ["-s", "session:p"]:
            sys.exit(print(f'Error: block target "{args[args.index("-b") + 1]}" not found', file=sys.stderr) or 3)
        out(pane[args[-1]])
    if args[:2] == ["ls", "--json"]:
        out({"sessions": world.get("sessions", [])})
    if args[:2] == ["block", "close"]:  # its pane, and the worker rex-agents lists in it, go
        world["panes"] = {b: p for b, p in world.get("panes", {}).items() if b != args[-1]}
        world["workers"] = [w for w in world.get("workers", []) if w.get("block") != args[-1]]
        (box / "world.json").write_text(json.dumps(world))
        sys.exit(0)
    if args[0] == "new":
        out({"session_id": "session:new", "initial_windows": [{"window_id": "window:w", "block_ids": ["block:new"]}]})
    if args[0] in ("run", "window"):
        out({"window_id": "window:w2", "block_ids": ["block:run"]})
    sys.exit(0)
if cmd == "ledger" and args[:1] == ["ask"]:
    sys.exit(1) if world.get("ask_fails") else out({"seq": 5})
if cmd == "ledger":
    board = world.get("boards", {}).get(pathlib.Path(os.environ.get("LEDGER_DIR", "")).name)
    sys.exit(1) if board is None else out(board)
if cmd == "rex-agents" and args[:2] == ["status", "--all"]:
    sys.exit(1) if world.get("status_fails") else out({"workers": world.get("workers", [])})
if cmd == "rex-agents" and args[:1] == ["resume"]:
    name = args[args.index("--name") + 1]
    if world.get("reopened"):  # another resume opened the worker in a pane of its own meanwhile
        world["workers"] = world.get("workers", []) + [world["reopened"]]
        world["panes"] = dict(world.get("panes", {}), **{world["reopened"]["block"]: world["reopened_pane"]})
        (box / "world.json").write_text(json.dumps(world))
    if any(w.get("name") == name for w in world.get("workers", [])):  # any pane labelled with it, a husk too
        sys.exit(print(f"Error: Worker {name} already has a Rex pane; close it before relaunching", file=sys.stderr)
                 or 1)
if cmd == "rex-agents":
    sys.exit(world.get("rex_agents_rc", 0))
if cmd == "gh":
    # A PR's state read (prstate.states): owner, repo and number n0 of PR alias p0.
    got = dict(a.split("=", 1) for a in args if a[:3] in ("o0=", "r0=", "n0="))
    url = "https://github.com/{}/{}/pull/{}".format(got.get("o0"), got.get("r0"), got.get("n0"))
    state = world.get("pr_states", {}).get(url) if args[:2] == ["api", "graphql"] else None
    sys.exit(1) if state is None else print(json.dumps({"data": {"p0": {"pullRequest": {"state": state,
                                                                                       "headRefOid": "a1"}}}}))
sys.exit(0)
"""

ME = "mini-person"
NATIVE = "11111111-2222-4333-8444-555555555555"
CONV = f"claude-code:{NATIVE}"
OWNER = "claude-code:99999999-2222-4333-8444-555555555555"
PANE = "block:01a22268-7ec4-77b4-835c-3259bbd2a7e5"
AGENT = {"process": {"foreground": {"name": "2.1.332"}},
         "program_status": {"records": [{"state": "idle", "updated_at": "2026-11-28T14:45:00+01:00"}]}}
PR = "https://github.com/o/r/pull/7"
HUSK = {"process": {"foreground": {"name": "zsh"}}, "program_status": {"records": []}}


class Deliver(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.box = self.tmp / "box"
        self.box.mkdir()
        for name in ("rex", "rex-agents", "ledger", "claude", "reason-network", "gh"):
            stub = self.box / name
            stub.write_text(STUB.replace("BOX", repr(str(self.box))))
            stub.chmod(0o755)
        self.state, self.home, self.cwd = self.tmp / "state", self.tmp / "home", self.tmp / "wt"
        for d in (self.state, self.home, self.cwd):
            d.mkdir()
        env = {"PATH": f"{self.box}:{os.environ['PATH']}", "REASON_NETWORK": str(self.box / "reason-network"),
               "COS_STATE": str(self.state), "HOME": str(self.home), "XDG_STATE_HOME": str(self.tmp / "xdg")}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        for key in ("LEDGER_DIR", "LEDGER_AS", "CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG", "CLAUDE_CODE_SESSION_ID",
                    "CODEX_THREAD_ID", "CLAUDECODE"):
            os.environ.pop(key, None)
        self.resolved, self.ingress_code = [], 202
        test = self

        class Ingress(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                test.resolved.append((self.path, json.loads(body)))
                self.send_response(test.ingress_code)
                self.end_headers()

            def log_message(self, *_):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ingress)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        os.environ["COS_RESTATE_INGRESS"] = f"http://127.0.0.1:{server.server_port}"
        reason = mock.patch.object(effects, "REASON", str(self.box / "reason-network"))
        reason.start()
        self.addCleanup(reason.stop)
        (self.state / "machine.json").write_text(json.dumps({"reason": "laptop", "rex": None, "orchestrator": ME}))
        self.world({})

    def world(self, world):
        (self.box / "world.json").write_text(json.dumps(world))

    def transcript(self, home=None):
        path = (home or self.home / ".claude") / "projects" / "-tmp-wt" / f"{NATIVE}.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("{}\n")

    def deliver(self, sender=f"{ME}/terminal", raw=None, **fields):
        (self.box / "calls.jsonl").unlink(missing_ok=True)
        self.resolved.clear()
        body = {"id": "d-1", "conv": CONV, "pane": PANE, "cwd": str(self.cwd), "packet": "WAKE ci-failed · PR #7",
                "resume": True, "reply": "sign_1a/b", **fields}
        (self.box / "inbox-cos-actions").write_text(
            f'<reason-message from="{sender}" agent="cli" repo="r" id="M1">\n{raw or json.dumps(body)}\n</reason-message>\n')
        with mock.patch("sys.stderr") as err:
            self.assertEqual(teammate.actions(once=True), 0)
        calls = [json.loads(line) for line in (self.box / "calls.jsonl").read_text().splitlines()]
        self.assertEqual([c for c in calls if "--reply-to" in c["argv"]], [], "no reply goes back over Reason")
        self.assertLessEqual(len(self.resolved), 1)
        for path, _ in self.resolved:
            self.assertEqual(path, f"/restate/awakeables/{quote(body['reply'], safe='')}/resolve")
        return (self.resolved[0][1] if self.resolved else None, [c for c in calls if c["argv"][:1] != ["listen"]],
                "".join(c.args[0] for c in err.write.call_args_list))

    def acts(self, calls):
        """The calls that change something: a send to the session, a Rex tab or a pane closed, a rex-agents run (not
        its status read)."""
        return [c for c in calls if c["argv"][:1] == ["send"]
                or c["cmd"] == "rex-agents" and c["argv"][:1] != ["status"]
                or c["cmd"] == "rex" and {"run", "new", "close"} & set(c["argv"])]

    def test_a_live_session_gets_the_packet_over_reason(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        reply, calls, _ = self.deliver()
        self.assertEqual(reply, {"id": "d-1", "result": "delivered", "why": f"sent to lp/s-{NATIVE}"})
        self.assertEqual([c["argv"] for c in self.acts(calls)], [["send", f"lp/s-{NATIVE}", "WAKE ci-failed · PR #7"]])
        who = next(c for c in calls if c["argv"][:1] == ["who"])
        self.assertEqual(who["conv"], NATIVE, "the address is looked up as the session's own conversation")

    def off_reason(self, calls):
        """(the ledger asks, the human's pop-ups) in calls."""
        return ([c for c in calls if c["cmd"] == "ledger" and c["argv"][:1] == ["ask"]],
                [c for c in calls if c["argv"][:2] == ["send", "--notify"]])

    PACKET_KEY = hashlib.sha256("WAKE ci-failed · PR #7".encode()).hexdigest()[:16]
    OFF = f"pane {PANE} runs a program, but Reason has no live session for {CONV}"
    WHO = {"person": "laptop-person", "sessions": []}  # this machine's person; no live session for the conversation

    def test_a_lead_in_a_live_pane_off_reason_gets_its_wake_in_its_inbox_and_the_human_one_pop_up(self):
        os.environ["LEDGER_AS"] = "a-chief"
        task = {"id": "a", "lead": "lead-a", "state": "review", "fields": {"owner": OWNER, "lead_conversation": CONV}}
        self.world({"panes": {PANE: AGENT}, "boards": self.ledgers(L1=[task]), "who": self.WHO})
        reply, calls, _ = self.deliver()
        self.assertEqual(reply, {"id": "d-1", "result": "failed",
                                 "why": f"{self.OFF}; inbox item #5 for lead-a, human popped up"})
        asks, pops = self.off_reason(calls)
        self.assertEqual([(c["argv"], c["dir"], c["as"]) for c in asks], [(
            ["ask", "a", "cos could not send you this over Reason, which has no live session for you:\n"
             "WAKE ci-failed · PR #7", "--to", "lead-a", "--as", "heartbeat", "--json", "--key",
             f"wake:{CONV}:{self.PACKET_KEY}"],
            str(self.state / "L1"), None)])
        self.assertEqual([c["argv"] for c in pops], [[
            "send", "--notify", "laptop-person",
            f"cos: {CONV} (L1/a) runs in pane {PANE} here but has no Reason session, so its WAKE went to its ledger "
            "inbox as #5; in that pane run /mcp and reconnect reason-network"]])
        self.assertEqual([c for c in self.acts(calls) if c not in pops], [], "nothing is sent to the session")
        # A retry of the same WAKE (a new id): the same item's key, and no second pop-up.
        reply, calls, _ = self.deliver(id="d-2")
        asks, pops = self.off_reason(calls)
        self.assertEqual(([c["argv"][-1] for c in asks], pops), ([f"wake:{CONV}:{self.PACKET_KEY}"], []))
        self.assertEqual(reply["why"], f"{self.OFF}; inbox item #5 for lead-a, human already popped up")

    def test_a_session_off_reason_that_leads_no_open_task_pops_the_human_up_only(self):
        ended = {"id": "a", "lead": "lead-a", "state": "done", "fields": {"owner": OWNER, "lead_conversation": CONV}}
        for i in range(2):  # no ledger here, then one whose task it led is done
            (self.state / "deliveries.json").unlink(missing_ok=True)
            boards = self.ledgers(L1=[ended]) if i else {}
            self.world({"panes": {PANE: AGENT}, "boards": boards, "who": self.WHO})
            reply, calls, _ = self.deliver(id=f"d-{i}")
            asks, pops = self.off_reason(calls)
            self.assertEqual((reply["result"], reply["why"], asks), ("failed", f"{self.OFF}; human popped up", []))
            self.assertEqual([c["argv"][2:] for c in pops], [[
                "laptop-person", f"cos: {CONV} runs in pane {PANE} here but has no Reason session, so its WAKE was "
                "not delivered; in that pane run /mcp and reconnect reason-network"]])

    def test_a_failed_pop_up_is_tried_again_and_an_unread_ledger_takes_no_item(self):
        self.ledgers(L1=[])
        for i, (rc, said) in enumerate(((1, "the pop-up failed"), (0, "human popped up"),
                                        (0, "human already popped up"))):
            self.world({"panes": {PANE: AGENT}, "boards": {}, "who": self.WHO, "send_rc": rc})
            reply, calls, _ = self.deliver(id=f"d-{i}")
            asks, pops = self.off_reason(calls)
            self.assertEqual(reply["why"], f"{self.OFF}; a ledger board could not be read, so no inbox item, {said}")
            self.assertEqual((asks, len(pops)), ([], int(i < 2)), said)

    def test_a_failed_send_is_failed(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE], "send_rc": 1})
        self.assertEqual(self.deliver()[0]["result"], "failed")

    def test_a_gone_session_resumes_with_the_packet_in_a_cos_sessions_tab(self):
        self.transcript()
        for pane in ({}, {PANE: HUSK}):  # no pane in Rex, and a bare shell left where it ran
            self.world({"panes": pane})
            reply, calls, _ = self.deliver(id=f"d-{len(pane)}")
            self.assertEqual(reply["result"], "resumed", pane)
            claude = str(self.box / "claude")
            self.assertEqual([c["argv"] for c in self.acts(calls)],
                             [["new", "cos-sessions", "-c", str(self.cwd), "--window", CONV, "--json", "--",
                               claude, "--resume", NATIVE, "--", "WAKE ci-failed · PR #7"]], pane)
        # A cos-sessions session already there takes a new tab.
        self.world({"sessions": [{"session_id": "session:s", "label": "cos-sessions"}]})
        reply, calls, _ = self.deliver(id="d-2", pane=None)
        self.assertEqual(reply["result"], "resumed")
        self.assertEqual(self.acts(calls)[0]["argv"][:9],
                         ["run", "-s", "session:s", "-c", str(self.cwd), "--focus=false", "--label", CONV, "--json"])

    def test_a_transcript_in_another_config_dir_resumes_with_that_dir(self):
        lead = self.tmp / "lead-config"
        self.transcript(lead)
        with mock.patch.dict(os.environ, COS_LEAD_CONFIG=str(lead)):
            reply, calls, _ = self.deliver(pane=None)
        self.assertEqual(reply["result"], "resumed")
        self.assertEqual(self.acts(calls)[0]["argv"][7:10],
                         ["--", "/usr/bin/env", f"CLAUDE_CONFIG_DIR={lead}"])

    def test_a_transcript_in_a_claude_dash_dir_in_home_resumes_with_that_dir(self):
        work = self.home / ".claude-work"
        self.transcript(work)
        (work / ".claude.json").write_text("{}")
        reply, calls, _ = self.deliver(pane=None)
        self.assertEqual(reply["result"], "resumed")
        self.assertEqual(self.acts(calls)[0]["argv"][7:10], ["--", "/usr/bin/env", f"CLAUDE_CONFIG_DIR={work}"])

    def test_a_session_with_a_copy_in_two_accounts_resumes_on_the_account_with_its_newest_copy(self):
        work = self.home / ".claude-work"
        self.transcript()
        self.transcript(work)
        (work / ".claude.json").write_text("{}")
        left = self.home / ".claude" / "projects" / "-tmp-wt" / f"{NATIVE}.jsonl"
        os.utime(left, (1, 1))
        reply, calls, _ = self.deliver(pane=None)
        self.assertEqual(self.acts(calls)[0]["argv"][7:10], ["--", "/usr/bin/env", f"CLAUDE_CONFIG_DIR={work}"])
        os.utime(work / "projects" / "-tmp-wt" / f"{NATIVE}.jsonl", (0, 0))
        reply, calls, _ = self.deliver(id="d-2", pane=None)
        self.assertEqual(self.acts(calls)[0]["argv"][7:9], ["--", str(self.box / "claude")], "moved back to default")

    def test_a_copy_of_a_claude_dash_dir_or_one_without_a_login_is_no_config_home(self):
        # cp -r ~/.claude-work ~/.claude-work.bak: a name cos start --account refuses is a copy, not an account, though
        # its .claude.json came along; and a ~/.claude-<name> holding no .claude.json is no account either.
        for name in (".claude-work.bak", ".claude-work.old", ".claude-work~", ".claude-work.2026-12-02"):
            self.transcript(self.home / name)
            (self.home / name / ".claude.json").write_text("{}")
        self.transcript(self.home / ".claude-spare")
        reply, calls, _ = self.deliver(pane=None)
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("no transcript", reply["why"])
        # A capital letter is no copy: APFS folds case, so cos start --account lead runs ~/.claude-Lead.
        self.transcript(self.home / ".claude-Lead")
        (self.home / ".claude-Lead" / ".claude.json").write_text("{}")
        reply, calls, _ = self.deliver(id="d-2", pane=None)
        self.assertEqual(reply["result"], "resumed")
        self.assertEqual(self.acts(calls)[0]["argv"][7:10],
                         ["--", "/usr/bin/env", f"CLAUDE_CONFIG_DIR={self.home / '.claude-Lead'}"])

    def test_claude_config_dir_spelled_with_a_slash_is_still_the_default_home(self):
        # CLAUDE_CONFIG_DIR=~/.claude/ names ~/.claude: setting it on the resume would read ~/.claude/.claude.json.
        self.transcript(self.home / ".claude")
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=f"{self.home / '.claude'}/"):
            reply, calls, _ = self.deliver(pane=None)
        self.assertEqual(reply["result"], "resumed")
        self.assertNotIn("/usr/bin/env", self.acts(calls)[0]["argv"])

    def test_a_gone_session_with_no_transcript_or_no_resume_asked_is_failed(self):
        reply, calls, _ = self.deliver()
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("no transcript", reply["why"])
        self.transcript()
        reply, calls, _ = self.deliver(id="d-2", resume=False)
        self.assertEqual((reply["result"], reply.get("gone"), self.acts(calls)), ("failed", True, []))

    def test_a_live_session_with_no_pane_here_is_elsewhere(self):
        self.transcript()
        self.world({"live": [NATIVE]})
        reply, calls, _ = self.deliver()
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("not in pane", reply["why"])

    def test_a_live_session_with_no_pane_recorded_is_sent_the_packet(self):
        self.transcript()
        self.world({"live": [NATIVE]})
        reply, calls, _ = self.deliver(pane=None)
        self.assertEqual(reply["result"], "delivered", reply)
        self.assertEqual([c["argv"] for c in self.acts(calls)], [["send", f"lp/s-{NATIVE}", "WAKE ci-failed · PR #7"]])

    def test_an_unread_rex_or_reason_is_unknown(self):
        self.transcript()
        for world in ({"rex_down": True, "live": [NATIVE]}, {"panes": {PANE: AGENT}, "who_fails": True},
                      {"who_fails": True}):
            self.world(world)
            reply, calls, _ = self.deliver(id=json.dumps(world))
            self.assertEqual((reply["result"], self.acts(calls)), ("unknown", []), world)

    def record(self, **fields):
        h = hashlib.sha256(OWNER.encode()).hexdigest()[:16]
        path = self.tmp / "xdg" / "rex-agents" / "workers" / h / "lead-a.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"kind": "claude", "id": NATIVE, "cwd": str(self.cwd), **fields}))

    def test_a_gone_lead_resumes_with_rex_agents_as_its_owner(self):
        self.record()
        (self.state / "L1").mkdir()
        (self.state / "L1" / "events.jsonl").write_text("")
        task = {"id": "a", "lead": "lead-a", "state": "review", "fields": {"owner": OWNER}}
        self.world({"boards": {"L1": {"tasks": [task]}}})
        reply, calls, _ = self.deliver()
        self.assertEqual(reply["result"], "resumed")
        runs = [c for c in self.acts(calls) if c["cmd"] == "rex-agents"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["argv"], ["resume", "--new-session", "L1-leads", "--name", "lead-a", "--task",
                                           "WAKE ci-failed · PR #7"])
        self.assertEqual(runs[0]["conv"], OWNER.split(":")[1])
        # Its record without an open task to name its owner: no resume at all, not a plain one.
        self.world({"boards": {"L1": {"tasks": [dict(task, state="done")]}}})
        reply, calls, _ = self.deliver(id="d-2")
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.world({})
        reply, calls, _ = self.deliver(id="d-3")
        self.assertEqual((reply["result"], self.acts(calls)), ("unknown", []))

    def test_a_lead_rex_restored_as_a_husk_has_it_closed_then_resumes_with_its_wake(self):
        # After a reboot Rex restores the lead's pane as a bare shell still labelled with its worker, which rex-agents
        # will not resume over: deliver closes it first, placed beside nothing, then resumes the lead.
        self.record()
        boards = self.ledgers(L1=[{"id": "a", "lead": "lead-a", "state": "review", "fields": {"owner": OWNER}}])
        h = hashlib.sha256(OWNER.encode()).hexdigest()[:16]
        husk = {"name": "lead-a", "owner": h, "session": "session:p", "block": PANE}
        self.world({"boards": boards, "panes": {PANE: HUSK}, "workers": [husk]})
        reply, calls, _ = self.deliver()
        self.assertEqual(reply["result"], "resumed", reply["why"])
        self.assertEqual([c["argv"][:5] for c in self.acts(calls)],
                         [["block", "close", "-s", "session:p", PANE], ["resume", "--new-session", "L1-leads", "--name",
                                                                         "lead-a"]], "closed, then resumed")
        # Its worker runs in a pane again: another resume reopened it, so the wake is offered again, no resume run.
        moved = dict(husk, block="block:moved")
        self.world({"boards": boards, "panes": {"block:moved": AGENT}, "workers": [moved]})
        reply, calls, _ = self.deliver(id="d-2")
        self.assertEqual((reply["result"], self.acts(calls)), ("unknown", []), reply["why"])
        # Reopened between deliver's look and its resume: rex-agents refuses, the pane runs, so unknown too.
        self.world({"boards": boards, "panes": {PANE: HUSK}, "workers": [husk], "reopened": moved,
                    "reopened_pane": AGENT})
        reply, calls, _ = self.deliver(id="d-3")
        self.assertEqual(reply["result"], "unknown", reply["why"])
        # Refused while no pane of it runs: failed, never unknown, so the wake goes on to the next.
        self.world({"boards": boards, "panes": {}, "workers": [], "reopened": dict(husk, block="block:shell"),
                    "reopened_pane": HUSK})
        reply, calls, _ = self.deliver(id="d-4")
        self.assertEqual(reply["result"], "failed", reply["why"])
        self.assertIn("already has a Rex pane", reply["why"])

    def close(self, close=PR, id="c-1", conv=CONV, idle=False, **more):
        """A close request (with idle, a close_idle request) for CONV on close, through the listener, with cos close a
        stub that logs its task and LEDGER_DIR and exits as world's close_rc, its stdout world's close_out, its stderr
        world's close_err."""
        import deliver
        stub = self.box / "cos-close"
        stub.write_text(
            "#!/usr/bin/env python3\nimport json, os, pathlib, sys\n"
            f"box = pathlib.Path({str(self.box)!r})\n"
            "world = json.loads((box / 'world.json').read_text())\n"
            "with (box / 'calls.jsonl').open('a') as f:\n"
            "    f.write(json.dumps({'cmd': 'cos-close', 'argv': sys.argv[1:], 'conv': None,\n"
            "                        'ledger': os.environ.get('LEDGER_DIR'),\n"
            "                        'as': os.environ.get('LEDGER_AS')}) + '\\n')\n"
            "print(world.get('close_out', f'closed {sys.argv[1]}: done'))\n"
            "print(world.get('close_err', ''), file=sys.stderr)\n"
            "sys.exit(world.get('close_rc', 0))\n")
        stub.chmod(0o755)
        body = json.dumps({"id": id, "conv": conv, "close_idle" if idle else "close": close, "notice": "delivered",
                           "reply": "sign_1a/b", **more})
        with mock.patch.object(deliver, "CLOSE", stub):
            reply, calls, err = self.deliver(raw=body)
        return reply, [c for c in calls if c["cmd"] == "cos-close" or c["argv"][:1] == ["ask"]], err

    def ledgers(self, **boards):
        for name in boards:
            (self.state / name).mkdir()
            (self.state / name / "events.jsonl").write_text("")
        return {name: {"tasks": tasks} for name, tasks in boards.items()}

    def test_a_close_request_runs_cos_close_on_the_open_task_the_session_leads_on_that_pr(self):
        os.environ["LEDGER_AS"] = "a-chief"
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR + "/", "lead_conversation": CONV}}
        other = {"id": "b", "lead": "lead-b", "state": "review", "fields": {"owner": OWNER, "pr": PR + "0"}}
        boards = self.ledgers(L0=[], L1=[other], L2=[lead])
        del boards["L0"]  # unreadable, which a task found in a later ledger outlives
        self.world({"boards": boards})
        reply, calls, err = self.close()
        self.assertEqual(reply, {"id": "c-1", "result": "delivered", "why": "closed a: done"})
        self.assertEqual([(c["argv"][:2], c.get("ledger", c.get("dir")), c["as"]) for c in calls],
                         [(["a"], str(self.state / "L2"), None), (["ask", "-"], str(self.state / "L2"), None)])
        self.assertIn(f"c-1 {CONV}: delivered: closed a: done", err)

    def test_an_end_notice_goes_as_an_fyi_only_to_the_lead_of_its_prs_open_task_and_its_close_follows(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        notice = f"cos: o/r#7 {PR} merged; nothing more comes for it."
        plain, fyi = ["send", f"lp/s-{NATIVE}", notice], ["send", "--fyi", f"lp/s-{NATIVE}", notice]
        self.ledgers(L1=[])
        cases = (("the lead of its open task", [lead], {"fyi": PR}, fyi),
                 ("that lead, sent no fyi as an earlier orchestrator sends it", [lead], {}, plain),
                 ("a watcher", [dict(lead, fields=dict(lead["fields"], lead_conversation=OWNER))], {"fyi": PR}, plain),
                 ("the lead of a done task", [dict(lead, state="done")], {"fyi": PR}, plain),
                 ("the lead of another PR", [dict(lead, fields=dict(lead["fields"], pr=PR.replace("/7", "/8")))],
                  {"fyi": PR}, plain),
                 ("a lead whose ledger cannot be read", None, {"fyi": PR}, plain))
        for i, (case, tasks, more, want) in enumerate(cases):
            boards = {} if tasks is None else {"L1": {"tasks": tasks}}
            self.world({"panes": {PANE: AGENT}, "live": [NATIVE], "boards": boards})
            reply, calls, _ = self.deliver(id=f"d-{i}", packet=notice, resume=False, **more)
            self.assertEqual((reply["result"], [c["argv"] for c in self.acts(calls)]), ("delivered", [want]), case)
            self.assertEqual(reply["why"], f"sent to lp/s-{NATIVE}" + (" as an FYI" if want == fyi else ""), case)
        # The FYI is a delivered notice, so the close that follows it runs cos close as after any other.
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE], "boards": {"L1": {"tasks": [lead]}}})
        reply, calls, _ = self.deliver(id="d-9", packet=notice, resume=False, fyi=PR)
        self.assertEqual((reply["result"], [c["argv"] for c in self.acts(calls)]), ("delivered", [fyi]))
        reply, calls, _ = self.close(id="c-9", notice=reply["result"], pane=PANE)
        self.assertEqual((reply, [(c["cmd"], c["argv"][:2]) for c in calls]),
                         ({"id": "c-9", "result": "delivered", "why": "closed a: done"},
                          [("cos-close", ["a"]), ("ledger", ["ask", "-"])]))

    def test_an_end_notices_lead_lookup_ends_at_its_deadline_and_sends_plain_inside_the_owners_wait(self):
        import deliver
        import ingress
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        notice = f"cos: o/r#7 {PR} merged; nothing more comes for it."
        self.ledgers(L1=[], L2=[], L3=[], L4=[])
        clock, reads = [0.0], []

        def slow(env, timeout=20):
            """A board read that takes 8 s, or times out sooner; the lead's task is in the last ledger."""
            name, took = Path(env["LEDGER_DIR"]).name, min(8, timeout)
            reads.append((name, timeout))
            clock[0] += took
            return {"tasks": [lead] if name == "L4" else []} if took == 8 else None
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        with mock.patch.object(effects, "read_board", slow), \
                mock.patch.object(deliver, "time", mock.Mock(monotonic=lambda: clock[0], time=time.time)):
            reply, calls, _ = self.deliver(packet=notice, resume=False, fyi=PR)
        self.assertEqual((reply["result"], [c["argv"] for c in self.acts(calls)]),
                         ("delivered", [["send", f"lp/s-{NATIVE}", notice]]))
        self.assertEqual(reads, [("L1", 20), ("L2", 12), ("L3", 4)], "L4 is never read")
        # The send starts at the deadline and its own 60 s bound still ends inside the Owner's wait.
        self.assertEqual(clock[0], deliver.FYI_S)
        self.assertLess(clock[0] + 60, ingress.deliver_s())

    def test_a_task_its_lead_set_done_with_its_worktree_still_there_goes_to_the_driver(self):
        lead = {"id": "a", "lead": "lead-a", "state": "done",
                "fields": {"owner": OWNER, "pr": PR, "worktree": str(self.cwd), "lead_conversation": CONV}}
        boards = self.ledgers(L1=[lead])
        for i, state in enumerate(("done", "dropped")):
            self.world({"boards": {"L1": {"tasks": [dict(lead, state=state)]}} if i else boards})
            reply, calls, _ = self.close(id=f"c-{i}")
            why = (f"a reads {state} but its worktree {self.cwd} is still there, so cos close never ran: "
                   + ("ledger set a state=active" if state == "done"
                      else "ledger set a state=todo, then state=active")
                   + ", then cos close a")
            self.assertEqual(reply, {"id": f"c-{i}", "result": "failed", "why": why}, state)
            self.assertEqual([c["cmd"] for c in calls], ["ledger"], state)
            self.assertEqual(calls[0]["argv"][:2], ["ask", "-"], "an ended task takes no item of its own")
        # Its worktree gone, as a chief's cos close leaves it: nothing to close.
        gone = dict(lead, fields=dict(lead["fields"], worktree=str(self.tmp / "gone")))
        self.world({"boards": {"L1": {"tasks": [gone]}}})
        reply, calls, _ = self.close(id="c-9")
        self.assertEqual((reply["result"], calls), ("delivered", []))

    def test_a_lead_known_only_by_its_rex_agents_record_is_closed_claude_or_codex(self):
        for i, kind in enumerate(("claude", "codex")):
            shutil.rmtree(self.tmp / "xdg", ignore_errors=True)
            self.record(kind=kind, env=[f"LEDGER_DIR={self.state / 'L1'}", "LEDGER_AS=a"])
            task = {"id": "a", "lead": "lead-a", "state": "blocked",
                    "fields": {"owner": OWNER, "pr": PR, "worktree": str(self.cwd)}}
            self.world({"boards": {"L1": {"tasks": [task]}} if i else self.ledgers(L1=[task])})
            conv = f"codex:{NATIVE}" if kind == "codex" else CONV
            reply, calls, _ = self.close(id=f"c-{i}", conv=conv)
            self.assertEqual((reply["result"], [c["argv"][:2] for c in calls]), ("delivered", [["a"], ["ask", "-"]]),
                             kind)

    def test_a_worker_cos_close_would_stop_that_is_another_tasks_goes_to_the_driver_unclosed(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "worktree": str(self.cwd), "lead_conversation": CONV}}
        boards = self.ledgers(L1=[lead], L2=[])
        here = [f"LEDGER_DIR={self.state / 'L1'}", "LEDGER_AS=a"]
        # Another ledger's or task's worker by that name, or this task's relaunched lead, another conversation.
        for i, (env, native) in enumerate((([f"LEDGER_DIR={self.state / 'L2'}", "LEDGER_AS=a"], NATIVE),
                                           ([f"LEDGER_DIR={self.state / 'L1'}", "LEDGER_AS=b"], NATIVE),
                                           (here, "22222222-2222-4333-8444-555555555555"))):
            shutil.rmtree(self.tmp / "xdg", ignore_errors=True)
            self.record(env=env, id=native)
            self.world({"boards": boards})
            reply, calls, _ = self.close(id=f"c-{i}")
            self.assertEqual(reply["result"], "failed", env)
            self.assertIn(f"the rex-agents worker lead-a is not verified as {CONV} on this task", reply["why"])
            self.assertEqual([c["cmd"] for c in calls], ["ledger"], "no cos close, one ask")
        # A live worker by that name whose record cannot be read is not verified either.
        shutil.rmtree(self.tmp / "xdg", ignore_errors=True)
        live = [{"name": "lead-a", "owner": hashlib.sha256(OWNER.encode()).hexdigest()[:16]}]
        self.world({"boards": boards, "workers": live})
        reply, calls, _ = self.close(id="c-9")
        self.assertEqual((reply["result"], [c["cmd"] for c in calls]), ("failed", ["ledger"]))
        self.world({"boards": boards, "status_fails": True})
        reply, calls, _ = self.close(id="c-10")
        self.assertEqual((reply["result"], calls), ("unknown", []))

    def test_the_verified_lead_task_is_found_past_an_earlier_ledgers_same_named_one(self):
        decoy = {"id": "a", "lead": "lead-a", "state": "review",
                 "fields": {"owner": OWNER, "pr": PR, "worktree": "/elsewhere"}}
        lead = dict(decoy, fields=dict(decoy["fields"], worktree=str(self.cwd)))
        self.record(env=[f"LEDGER_DIR={self.state / 'L2'}", "LEDGER_AS=a"])
        self.world({"boards": self.ledgers(L1=[decoy], L2=[lead])})
        reply, calls, _ = self.close()
        self.assertEqual((reply["result"], [(c["argv"][:2], c.get("ledger", c.get("dir"))) for c in calls]),
                         ("delivered", [(["a"], str(self.state / "L2")), (["ask", "-"], str(self.state / "L2"))]))

    def test_a_close_answered_for_one_end_is_answered_again_without_acting(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        boards = self.ledgers(L1=[lead])
        self.world({"boards": boards, "close_rc": 1, "close_err": "cos-close: a: worktree /w has uncommitted changes"})
        first, calls, _ = self.close(id="c-1", end="2026-11-30T10:00:00Z")
        self.assertEqual((first["result"], [c["cmd"] for c in calls]), ("failed", ["cos-close", "ledger"]))
        # Its reply lost, the orchestrator asks again for that end, the worktree clean by now: the refusal stands.
        self.world({"boards": boards})
        again, calls, _ = self.close(id="c-2", end="2026-11-30T10:00:00Z")
        self.assertEqual((again, calls), (dict(first, id="c-2"), []))
        # A later end (the PR reopened and ended again) acts afresh.
        later, calls, _ = self.close(id="c-3", end="2026-11-30T11:00:00Z")
        self.assertEqual((later["result"], [c["cmd"] for c in calls]), ("delivered", ["cos-close", "ledger"]))

    def test_a_lead_that_missed_its_end_notice_goes_to_the_driver_unclosed(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        boards = self.ledgers(L1=[lead])
        missed = {"id": "c-1", "result": "failed", "why": f"{CONV} did not get the end notice of {PR}; "
                  "look at what it is doing, then run cos close a when it is safe"}
        # Missed, no notice at all (a request from before notice was kept), or gone then and live again now: in
        # Reason, or in its Rex pane with no Reason session.
        cases = (("missed", {}), (None, {}), ("gone", {"live": [NATIVE]}), ("gone", {"panes": {PANE: AGENT}}))
        for i, (notice, world) in enumerate(cases):
            self.world({"boards": boards, **world})
            reply, calls, _ = self.close(id=f"c-{i}", notice=notice, pane=PANE)
            self.assertEqual(reply, dict(missed, id=f"c-{i}"), notice)
            self.assertEqual([c["cmd"] for c in calls], ["ledger"], notice)
        # Its recorded pane gone, but its rex-agents worker runs in another pane now.
        mine = [{"name": "lead-a", "owner": hashlib.sha256(OWNER.encode()).hexdigest()[:16], "block": PANE}]
        self.world({"boards": boards, "panes": {PANE: AGENT}, "workers": mine})
        reply, calls, _ = self.close(id="c-4", notice="gone", pane="block:01a22268-0000-77b4-835c-3259bbd2a7e5")
        self.assertEqual((reply["result"], [c["cmd"] for c in calls]), ("failed", ["ledger"]), "moved pane")
        self.world({"boards": boards})
        reply, calls, _ = self.close(id="c-5", notice="gone")
        self.assertEqual((reply["result"], [c["cmd"] for c in calls]), ("delivered", ["cos-close", "ledger"]),
                         "still gone")
        self.world({"boards": boards, "who_fails": True})
        reply, calls, _ = self.close(id="c-6", notice="gone")
        self.assertEqual((reply["result"], calls), ("unknown", []))

    def test_a_session_that_leads_no_open_task_on_the_pr_closes_nothing(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        cases = {"a watcher": dict(lead, fields=dict(lead["fields"], lead_conversation=OWNER)),
                 "a closed task": dict(lead, state="done"), "a dropped task": dict(lead, state="dropped"),
                 "a task not started": dict(lead, state="todo"),
                 "another PR": dict(lead, fields=dict(lead["fields"], pr=PR.replace("/7", "/8")))}
        boards = self.ledgers(L1=[])
        for i, (case, task) in enumerate(cases.items()):
            self.world({"boards": dict(boards, L1={"tasks": [task]})})
            reply, calls, _ = self.close(id=f"c-{i}")
            ended = task["state"] in ("done", "dropped")
            why = f"a is {task['state']} and its worktree is gone; nothing to close" if ended \
                else f"no open task here has {CONV} as the lead of {PR}; nothing to close"
            self.assertEqual(reply, {"id": f"c-{i}", "result": "delivered", "why": why}, case)
            self.assertEqual(calls, [], case)

    def test_a_refused_close_leaves_the_task_and_asks_its_driver_once_by_key(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        self.world({"boards": self.ledgers(L1=[lead]), "close_rc": 1,
                    "close_err": "cos-close: a: worktree /w has uncommitted changes"})
        reply, calls, _ = self.close()
        self.assertEqual(reply, {"id": "c-1", "result": "failed",
                                 "why": "cos-close: a: worktree /w has uncommitted changes"})
        self.assertEqual([c["cmd"] for c in calls], ["cos-close", "ledger"])
        self.assertEqual(calls[1]["argv"], [
            "ask", "a", f"{PR} ended, and cos close a did not run or did not finish: "
                        "cos-close: a: worktree /w has uncommitted changes",
            "--to", "driver", "--as", "heartbeat", "--json", "--key", "auto-close:a:c-1"])
        # With no item written, nothing reports the refusal yet: unknown, which the orchestrator tries again.
        self.world({"boards": {"L1": {"tasks": [lead]}}, "close_rc": 1,
                    "close_err": "cos-close: a: worktree /w has uncommitted changes", "ask_fails": True})
        reply, calls, _ = self.close(id="c-2", end="e2")
        self.assertEqual(reply, {"id": "c-2", "result": "unknown", "why": "cos-close: a: worktree /w has uncommitted "
                                 "changes; the ledger item to its driver failed too"})
        # Its retry, the worktree clean by now, writes that item and closes nothing: the driver decides.
        self.world({"boards": {"L1": {"tasks": [lead]}}})
        reply, calls, _ = self.close(id="c-3", end="e2")
        self.assertEqual((reply["result"], [c["cmd"] for c in calls]), ("failed", ["ledger"]))
        self.assertEqual(calls[0]["argv"][-1], "auto-close:a:e2")

    def test_a_close_that_ran_tells_the_driver_once_on_no_task_and_a_refusal_adds_no_such_item(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        self.world({"boards": self.ledgers(L1=[lead])})
        told = lambda end: ["ask", "-", f"{PR} ended and cos closed its lead lead-a (a): closed a: done", "--to",
                            "driver", "--as", "heartbeat", "--json", "--key", f"auto-close:a:{end}"]
        reply, calls, _ = self.close(end="e1")
        self.assertEqual(reply, {"id": "c-1", "result": "delivered", "why": "closed a: done"})
        self.assertEqual([(c["cmd"], c["argv"], c.get("ledger", c.get("dir")), c["as"]) for c in calls], [
            ("cos-close", ["a"], str(self.state / "L1"), None), ("ledger", told("e1"), str(self.state / "L1"), None)])
        # The same request again, by its id or as a new one for the same end: nothing runs and nothing more is filed.
        for i in ("c-1", "c-2"):
            again, calls, _ = self.close(id=i, end="e1")
            self.assertEqual((again, calls), (dict(reply, id=i), []), i)
        # An item that cannot be written leaves the close unknown; its retry files only the item.
        self.world({"boards": {"L1": {"tasks": [lead]}}, "ask_fails": True})
        reply, calls, _ = self.close(id="c-3", end="e2")
        self.assertEqual((reply["result"], reply["why"], [c["cmd"] for c in calls]),
                         ("unknown", "closed a: done; the ledger item to its driver failed too", ["cos-close", "ledger"]))
        self.world({"boards": {"L1": {"tasks": [lead]}}})
        reply, calls, _ = self.close(id="c-4", end="e2")
        self.assertEqual((reply["result"], [c["argv"] for c in calls]), ("delivered", [told("e2")]))
        # A refusal files its own item on the task and none saying it closed.
        self.world({"boards": {"L1": {"tasks": [lead]}}, "close_rc": 1, "close_err": "cos-close: a: dirty"})
        reply, calls, _ = self.close(id="c-5", end="e3")
        self.assertEqual((reply["result"], [c["argv"][:2] for c in calls]), ("failed", [["a"], ["ask", "a"]]))

    def test_a_task_the_chief_ended_before_cos_close_ran_files_no_item(self):
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "lead_conversation": CONV}}
        already = "a is already done; no process of its lead runs"
        self.world({"boards": self.ledgers(L1=[lead]), "close_out": already})
        reply, calls, _ = self.close()
        self.assertEqual(reply, {"id": "c-1", "result": "delivered", "why": already})
        self.assertEqual([c["cmd"] for c in calls], ["cos-close"])

    def test_an_unread_ledger_or_a_bad_close_request_closes_nothing(self):
        self.world({"boards": {}})
        self.ledgers(L1=[])
        reply, calls, _ = self.close()
        self.assertEqual((reply["result"], calls), ("unknown", []))
        reply, calls, _ = self.close(close=None, id="c-3")
        self.assertEqual((reply["result"], reply["why"], calls), ("failed", "bad request: close must be a PR URL", []))
        reply, calls, _ = self.close(close="https://github.com/o/r/issues/7", id="c-2")
        self.assertEqual((reply["result"], reply["why"], calls), ("failed", "bad request: close must be a PR URL", []))
        reply, calls, _ = self.close(close="https://github.com/o/r/issues/7", id="c-4", idle=True)
        self.assertEqual((reply["result"], reply["why"], calls),
                         ("failed", "bad request: close_idle must be a PR URL", []))
        for i, idle in enumerate((False, True), 5):
            reply, calls, _ = self.close(close="https://github.com/o/r/compare/main...feat#L1/a", id=f"c-{i}", idle=idle)
            self.assertEqual((reply["result"], reply["why"], calls),
                             ("failed", f"bad request: {'close_idle' if idle else 'close'} must be a PR URL", []))

    def test_a_close_idle_request_closes_only_a_lead_whose_pane_reads_its_turn_is_over(self):
        self.record(env=[f"LEDGER_DIR={self.state / 'L1'}", "LEDGER_AS=a"])
        lead = {"id": "a", "lead": "lead-a", "state": "review",
                "fields": {"owner": OWNER, "pr": PR, "worktree": str(self.cwd), "lead_conversation": CONV}}
        boards = self.ledgers(L1=[lead])
        worker = {"name": "lead-a", "owner": hashlib.sha256(OWNER.encode()).hexdigest()[:16], "session": "session:p",
                  "block": PANE}
        at = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))
        shows = lambda state, ago=0: dict(AGENT, program_status={"records": [{"state": state, "updated_at": at(ago)}]})
        # As cos board reads the pane: working, hung (no update for 30+ min), a state it does not know, a pane Rex
        # does not have, or a lead in no worker pane or two, whose pane it does not read.
        busy = (("working", {PANE: shows("working")}, [worker]),
                ("hung", {PANE: shows("working", 2 * 3600)}, [worker]),
                ("unknown", {PANE: shows("compacting")}, [worker]),
                ("unread", {}, [worker]),
                ("unread", {}, []),
                ("unread", {PANE: AGENT}, [worker, dict(worker, block="block:other")]))
        for i, (state, panes, workers) in enumerate(busy):
            self.world({"boards": boards, "panes": panes, "workers": workers})
            reply, calls, _ = self.close(id=f"b-{i}", end="e0", idle=True)
            self.assertEqual((reply, calls), ({"id": f"b-{i}", "result": "busy",
                                               "why": f"lead-a's pane reads {state}, so cos close waits for its turn "
                                                      "to end"}, []), state)
        # The pane the request names is not the worker's: that pane may hold the lead mid-turn, so the worker's idle
        # one is not read.
        self.world({"boards": boards, "panes": {PANE: AGENT, "block:other": shows("working")}, "workers": [worker]})
        reply, calls, _ = self.close(id="b-p", end="e0", idle=True, pane="block:other")
        self.assertEqual((reply["result"], reply["why"], calls),
                         ("busy", "lead-a's pane reads unread, so cos close waits for its turn to end", []))
        # A read that fails, rex-agents status or, for a lead told gone, Rex and Reason, is busy too (a plain close's
        # unknown).
        for i, (world, more, why) in enumerate((({"status_fails": True}, {}, "rex-agents status could not be read here"),
                                                ({"who_fails": True}, {"notice": "gone"},
                                                 "Rex or Reason could not be read here"))):
            self.world({"boards": boards, **world})
            reply, calls, _ = self.close(id=f"u-{i}", end="e0", idle=True, **more)
            self.assertEqual((reply, calls), ({"id": f"u-{i}", "result": "busy", "why": why}, []), why)
        # Busy is not kept: the same end asked again closes once the pane reads idle, waiting on a prompt or in error,
        # the request naming no pane or the worker's.
        for i, (case, panes, workers) in enumerate((("idle", {PANE: AGENT}, [worker]),
                                                    ("waiting_input", {PANE: shows("blocked")}, [worker]),
                                                    ("error", {PANE: shows("error")}, [worker]))):
            self.world({"boards": boards, "panes": panes, "workers": workers})
            reply, calls, _ = self.close(id=f"c-{i}", end=f"e{i}", idle=True, **({"pane": PANE} if i else {}))
            self.assertEqual((reply["result"], [c["cmd"] for c in calls]), ("delivered", ["cos-close", "ledger"]), case)
        # A lead told gone, and still gone here, has no turn to wait for, though its worker's pane cannot be read.
        self.world({"boards": boards, "panes": {}, "workers": [worker]})
        reply, calls, _ = self.close(id="g-1", end="g", idle=True, notice="gone", pane=PANE)
        self.assertEqual((reply["result"], [c["cmd"] for c in calls]), ("delivered", ["cos-close", "ledger"]), "gone")
        # A plain close, which the orchestrator sends from its bound on, runs whatever the pane reads.
        self.world({"boards": boards, "panes": {PANE: shows("working")}, "workers": [worker]})
        reply, calls, _ = self.close(id="d-1", end="e9")
        self.assertEqual((reply["result"], [c["cmd"] for c in calls]), ("delivered", ["cos-close", "ledger"]))

    def test_a_gone_lead_whose_pr_ended_is_never_resumed(self):
        self.record()
        (self.state / "L1").mkdir()
        (self.state / "L1" / "events.jsonl").write_text("")
        pr = "https://github.com/o/r/pull/7"
        task = {"id": "a", "lead": "lead-a", "state": "review", "fields": {"owner": OWNER, "pr": pr}}
        for i, (state, result) in enumerate((("MERGED", "failed"), ("CLOSED", "failed"), (None, "unknown"),
                                             ("OPEN", "resumed"))):
            self.world({"boards": {"L1": {"tasks": [task]}}, "pr_states": {pr: state} if state else {}})
            reply, calls, _ = self.deliver(id=f"d-{i}")
            self.assertEqual(reply["result"], result, state)
            self.assertEqual(len([c for c in self.acts(calls) if c["cmd"] == "rex-agents"]), state == "OPEN", state)
            if state in ("MERGED", "CLOSED"):
                self.assertEqual(reply["why"], f"a's PR {pr} is {state.lower()}: cos close a, never resume it")

    def test_a_session_that_exited_cleanly_is_never_resumed(self):
        self.transcript()
        mark = self.state / ".sessions" / "ended" / CONV
        mark.parent.mkdir(parents=True)
        mark.write_text("prompt_input_exit")
        reply, calls, _ = self.deliver()
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertEqual(reply["why"], f"{CONV} exited cleanly, so cos never resumes it")
        mark.unlink()
        reply, calls, _ = self.deliver(id="d-2")
        self.assertEqual(reply["result"], "resumed")

    def test_a_lead_known_by_its_task_alone_is_never_resumed_plain(self):
        self.transcript()
        (self.state / "L1").mkdir()
        (self.state / "L1" / "events.jsonl").write_text("")
        pr = "https://github.com/o/r/pull/7"
        task = {"id": "a", "lead": "lead-a", "state": "review", "fields": {"owner": OWNER, "lead_conversation": CONV}}
        cases = [(dict(task, fields=dict(task["fields"], pr=pr)), {pr: "MERGED"}, "lead-a has no rex-agents record"),
                 (dict(task, state="done"), {}, "lead-a's task is done, so it is never resumed"),
                 (task, {}, "lead-a has no rex-agents record here: cos start --recover a")]
        for i, (t, states, why) in enumerate(cases):
            self.world({"boards": {"L1": {"tasks": [t]}}, "pr_states": states})
            reply, calls, _ = self.deliver(id=f"d-{i}")
            self.assertEqual((reply["result"], self.acts(calls)), ("failed", []), t)
            self.assertTrue(reply["why"].startswith(why), reply["why"])

    def test_an_unreadable_ledger_does_not_hide_an_open_lead_found_in_another(self):
        self.record()
        for name in ("L0", "L1"):
            (self.state / name).mkdir()
            (self.state / name / "events.jsonl").write_text("")
        task = {"id": "a", "lead": "lead-a", "state": "review", "fields": {"owner": OWNER}}
        self.world({"boards": {"L1": {"tasks": [task]}}})
        reply, calls, _ = self.deliver()
        self.assertEqual(reply["result"], "resumed")

    def test_a_wake_for_one_conversation_never_resumes_another_under_the_lead_name(self):
        # CONV's id sits in another worker's record; the task's lead name now maps to a different conversation.
        h = hashlib.sha256(OWNER.encode()).hexdigest()[:16]
        workers = self.tmp / "xdg" / "rex-agents" / "workers" / h
        workers.mkdir(parents=True)
        (workers / "old-a.json").write_text(json.dumps({"kind": "claude", "id": NATIVE}))
        (workers / "lead-a.json").write_text(json.dumps({"kind": "claude", "id": "22222222-2222-4333-8444-555555555555"}))
        (self.state / "L1").mkdir()
        (self.state / "L1" / "events.jsonl").write_text("")
        task = {"id": "a", "lead": "lead-a", "state": "review", "fields": {"owner": OWNER, "lead_conversation": CONV}}
        self.world({"boards": {"L1": {"tasks": [task]}}})
        reply, calls, _ = self.deliver()
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("disagree", reply["why"])

    def test_a_repeated_id_acts_once_and_replays_its_reply(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        first, calls, _ = self.deliver()
        self.assertEqual(len(self.acts(calls)), 1)
        again, calls, _ = self.deliver(reply="sign_2")
        self.assertEqual((again, self.acts(calls)), (first, []), "the stored reply goes to the repeat's awakeable")
        # An attempt cut short between its mark and its reply acts no more.
        seen = json.loads((self.state / "deliveries.json").read_text())
        seen["d-9"] = {"at": seen["d-1"]["at"], "reply": None}
        (self.state / "deliveries.json").write_text(json.dumps(seen))
        reply, calls, _ = self.deliver(id="d-9")
        self.assertEqual((reply["result"], self.acts(calls)), ("unknown", []))

    def test_a_foreign_sender_is_refused_with_one_line_and_no_reply(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        for sender in ("lp/cos-orchestrator", f"{ME}x/cos-orchestrator"):
            reply, calls, err = self.deliver(sender=sender)
            self.assertEqual((reply, self.acts(calls), err.count("\n")), (None, [], 1), sender)
            self.assertIn(f"refused a message from {sender}", err)
        (self.state / "machine.json").write_text(json.dumps({"reason": "laptop"}))
        reply, calls, err = self.deliver()
        self.assertEqual((reply, self.acts(calls)), (None, []))
        self.assertIn("names no orchestrator", err)

    def test_a_bad_request_is_failed_and_acts_on_nothing(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        for i, fields in enumerate(({"conv": "x"}, {"cwd": "rel"}, {"packet": " "}, {"resume": "yes"},
                                    {"pane": 7}, {"id": ""})):
            reply, calls, _ = self.deliver(**{"id": f"bad-{i}", **fields})
            self.assertEqual((reply["result"], self.acts(calls)), ("failed", []), fields)

    def test_a_request_with_no_awakeable_is_failed_and_acts_on_nothing(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        for i, reply_to in enumerate((None, "", 7)):
            reply, calls, err = self.deliver(id=f"r-{i}", reply=reply_to)
            self.assertEqual((reply, self.acts(calls)), (None, []), reply_to)
            self.assertIn(f"r-{i} {CONV}: failed: bad request: reply must be an awakeable id", err)

    def test_a_crash_while_acting_replies_unknown_at_once(self):
        import deliver
        with mock.patch.object(deliver, "act", side_effect=RuntimeError("boom")):
            reply, _, _ = self.deliver()
        self.assertEqual(reply, {"id": "d-1", "result": "unknown", "why": "deliver failed here: RuntimeError: boom"})

    def test_a_failed_resolve_is_one_line_and_the_host_goes_on(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        self.ingress_code = 500
        reply, calls, err = self.deliver()
        self.assertEqual((reply["result"], len(self.acts(calls))), ("delivered", 1))
        self.assertEqual(err.count("\n"), 2, err)
        self.assertIn("d-1: reply failed: POST ", err)
        self.assertIn("HTTP 500", err)


    def test_a_pop_up_text_from_the_orchestrator_is_logged_with_no_reply_and_acts_on_nothing(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        reply, calls, err = self.deliver(sender=f"{ME}/terminal", raw="cos doctor: restate admin is down")
        self.assertEqual((reply, self.acts(calls), err.count("\n")), (None, [], 1))
        self.assertIn("a notice, no reply: cos doctor: restate admin is down", err)

    def test_a_pop_up_for_another_person_goes_to_its_cos_actions_and_ones_own_stays_bare(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
        import machine
        for notify, want in (("laptop-person", None), ("phone", "phone/cos-actions"), (None, None)):
            (self.state / "machine.json").write_text(json.dumps({"reason": "laptop", "person": "laptop-person",
                                                                 "orchestrator": ME, "notify": notify}))
            self.assertEqual(machine.notify_to(), want, notify)

    def test_the_host_runs_deliver_on_its_own_listener_beside_the_teammates_one(self):
        heard, both = [], threading.Event()

        def listen(session, handle, once=False):
            heard.append((session, once))
            if len(heard) == 2:
                both.set()
            return 0
        with mock.patch.object(teammate, "team", return_value=("laptop", {})), \
                mock.patch.object(teammate, "listen", side_effect=listen):
            self.assertEqual(teammate.host(), 0)
            self.assertTrue(both.wait(5))
        self.assertEqual(sorted(heard), [("cos-actions", False), ("teammates", False)])

    def test_a_machine_json_holding_retired_switches_reads_and_a_write_drops_only_those_keys(self):
        self.world({"who": {"machine": "laptop", "person": "laptop-person"}})
        machine = Path(__file__).resolve().parents[1] / "cos" / "bin" / "machine.py"
        run = lambda *args: subprocess.run([sys.executable, str(machine), *args], capture_output=True, text=True)
        retired = ("auto_canary", "auto_failover", "auto_revive", "auto_chief_revive")
        seeded = json.dumps({"reason": "laptop", "person": "laptop-person", "auto_promises": "off",
                             **{k: "off" for k in retired}}) + "\n"
        (self.state / "machine.json").write_text(seeded)
        got = run()
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(json.loads(got.stdout)["auto_promises"], "off")
        for key in retired:
            self.assertNotIn(key, json.loads(got.stdout))
            self.assertEqual(run("--write", "--" + key.replace("_", "-"), "off").returncode, 2, key)
        self.assertEqual((self.state / "machine.json").read_text(), seeded, "a refused write changes nothing")
        self.assertEqual(run("--write", "--notify", "phone").returncode, 0)
        written = json.loads((self.state / "machine.json").read_text())
        self.assertEqual({k: v for k, v in written.items() if v is not None},
                         {"reason": "laptop", "person": "laptop-person", "auto_promises": "off", "notify": "phone"})

    def test_cos_machine_records_its_person_the_orchestrator_notify_stop_gate_and_auto_parts_and_a_later_write_keeps_them(self):
        self.world({"who": {"machine": "laptop", "person": "laptop-person"}})
        machine = Path(__file__).resolve().parents[1] / "cos" / "bin" / "machine.py"
        run = lambda *args: subprocess.run([sys.executable, str(machine), *args], capture_output=True, text=True)
        written = lambda: json.loads((self.state / "machine.json").read_text())
        (self.state / "machine.json").unlink()
        self.assertEqual(run("--write", "--orchestrator", ME).returncode, 0)
        want = {"reason": "laptop", "person": "laptop-person", "rex": None, "orchestrator": ME, "notify": None,
                "stop_gate": None, "auto_restart": None, "auto_watchdog": None, "auto_promises": None}
        self.assertEqual(written(), want)
        self.assertEqual((run("--write").returncode, written()), (0, want))
        self.assertEqual(run("--write", "--notify", "phone").returncode, 0)
        want["notify"] = "phone"
        self.assertEqual(written(), want)
        self.assertEqual(run("--write", "--orchestrator", "boss").returncode, 0)
        want["orchestrator"] = "boss"
        self.assertEqual(written(), want)
        self.assertEqual(run("--write", "--stop-gate", "block").returncode, 0)
        want["stop_gate"] = "block"
        self.assertEqual(written(), want)
        self.assertEqual((run("--write", "--notify", "tablet").returncode, written()), (0, dict(want, notify="tablet")))
        self.assertEqual((run("--write", "--stop-gate", "off").returncode, written()),
                         (0, dict(want, notify="tablet", stop_gate="off")))
        self.assertEqual(run("--write", "--auto-watchdog", "on", "--auto-restart", "on").returncode, 0)
        want.update(notify="tablet", stop_gate="off", auto_watchdog="on", auto_restart="on")
        self.assertEqual(written(), want)
        self.assertEqual((run("--write", "--auto-restart", "off").returncode, written()),
                         (0, dict(want, auto_restart="off")))
        want["auto_restart"] = "off"
        self.assertEqual((run("--write", "--auto-watchdog", "off").returncode, written()),
                         (0, dict(want, auto_watchdog="off")))
        self.assertEqual((run("--write", "--notify", "tablet").returncode, written()),
                         (0, dict(want, auto_watchdog="off")), "a later write keeps it")
        want["auto_watchdog"] = "off"
        self.assertEqual((run("--write", "--auto-promises", "off").returncode, written()),
                         (0, dict(want, auto_promises="off")))
        self.assertEqual((run("--write", "--notify", "tablet").returncode, written()),
                         (0, dict(want, auto_promises="off")), "a later write keeps it")
        want["auto_promises"] = "off"
        for args in (["--orchestrator", ME], ["--write", "--orchestrator"], ["--write", "--orchestrator", "a/b"],
                     ["--write", "--notify"], ["--write", "--notify", "-x"], ["--write", "--notify", "a", "--notify", "b"],
                     ["--write", "--bogus", "x"], ["--write", "--stop-gate"], ["--write", "--stop-gate", "on"],
                     ["--write", "--stop-gate", "BLOCK"], ["--write", "--stop_gate", "block"],
                     ["--write", "--auto-restart"], ["--write", "--auto-restart", "block"],
                     ["--write", "--auto-restart", "1"], ["--write", "--auto-restart", "OFF"],
                     ["--write", "--auto_restart", "on"],
                     ["--write", "--auto-watchdog"], ["--write", "--auto-watchdog", "0"],
                     ["--write", "--auto-promises"],
                     ["--write", "--auto-promises", "1"]):
            self.assertEqual(run(*args).returncode, 2, args)
        self.assertEqual(written(), want, "a refused write changes nothing")
        self.world({})
        self.assertEqual((run("--write", "--auto-restart", "on").returncode, written()),
                         (0, dict(want, auto_restart="on")),
                         "with Reason down a write keeps the recorded identity")

    def human(self):
        """The environment of a write the human runs: no agent marker, and the fixture ps showing a terminal."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "COS_ROLE")}
        return dict(env, PATH=f"{Path(__file__).resolve().parent / 'fixtures' / 'bin'}:{env['PATH']}")

    def machine(self, env, *args):
        machine = Path(__file__).resolve().parents[1] / "cos" / "bin" / "machine.py"
        return subprocess.run([sys.executable, str(machine), *args], env=env, capture_output=True, text=True)

    def test_a_machine_json_with_keys_cos_no_longer_reads_reads_and_the_next_write_drops_them(self):
        self.world({"who": {"machine": "laptop", "person": "laptop-person"}})
        old = {"reason": "laptop", "person": "laptop-person", "auto_merge": "off", "merge_repos": "o/r"}
        (self.state / "machine.json").write_text(json.dumps(old))
        got = self.machine(self.human())
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual({k: v for k, v in json.loads(got.stdout).items() if v is not None},
                         {"reason": "laptop", "person": "laptop-person"})
        self.assertEqual(self.machine(self.human(), "--write", "--notify", "phone").returncode, 0)
        self.assertEqual(set(json.loads((self.state / "machine.json").read_text())) & {"auto_merge", "merge_repos"},
                         set())

    def test_a_write_waits_for_the_lock_beside_machine_json(self):
        self.world({"who": {"machine": "laptop", "person": "laptop-person"}})
        before = (self.state / "machine.json").read_text()
        machine = Path(__file__).resolve().parents[1] / "cos" / "bin" / "machine.py"
        with open(self.state / "machine.lock", "a") as held:  # another write, between its read and its replace
            fcntl.flock(held, fcntl.LOCK_EX)
            proc = subprocess.Popen([sys.executable, str(machine), "--write", "--notify", "phone"],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.addCleanup(proc.kill)
            calls, deadline = self.box / "calls.jsonl", time.monotonic() + 30
            while not (calls.exists() and "whoami" in calls.read_text()) and time.monotonic() < deadline:
                time.sleep(0.05)  # until its probe is done and the write is at the lock
            with self.assertRaises(subprocess.TimeoutExpired):
                proc.wait(timeout=1)
            self.assertEqual((self.state / "machine.json").read_text(), before)
        _, err = proc.communicate(timeout=30)
        self.assertEqual((proc.returncode, err, json.loads((self.state / "machine.json").read_text())["notify"]),
                         (0, "", "phone"))

    def test_cos_machine_takes_the_state_root_a_linked_ledger_is_named_under(self):
        # A ledger linked into the state root from elsewhere: its state root is the link's parent, not its target's.
        self.world({"who": {"machine": "laptop", "person": "laptop-person"}})
        elsewhere = self.tmp / "elsewhere"
        (elsewhere / "cos-x").mkdir(parents=True)
        (elsewhere / "cos-x" / "events.jsonl").touch()
        decoy = json.dumps({"reason": "decoy", "notify": "d"})
        (elsewhere / "machine.json").write_text(decoy)
        link = self.state / "cos-x"
        link.symlink_to(elsewhere / "cos-x")
        env = dict(self.human(), LEDGER_DIR=str(link))
        read = lambda: json.loads(self.machine(env).stdout)
        self.assertEqual(read()["reason"], "laptop")
        self.assertEqual(self.machine(env, "--write", "--notify", "phone").returncode, 0)
        self.assertEqual((read()["notify"], (elsewhere / "machine.json").read_text()), ("phone", decoy))
        with mock.patch.dict(os.environ, {"LEDGER_DIR": str(link)}):
            self.assertEqual(effects.ledgers(), (str(self.state), [str(link)]))


class TranscriptHome(unittest.TestCase):
    def test_a_transcript_gone_after_the_glob_is_skipped(self):
        import deliver
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home)
        native = "5e551011-0000-4000-8000-000000000001"
        gone, kept = (home / config / "projects" / "-tmp-proj" / f"{native}.jsonl" for config in (".claude",
                                                                                                    ".claude-work"))
        for path in (gone, kept):
            path.parent.mkdir(parents=True)
        (home / ".claude-work" / ".claude.json").write_text("{}")
        gone.symlink_to(home / "nowhere")  # a dangling link: the glob finds it, stat does not
        kept.write_text("{}\n")
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            for key in ("CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG"):
                os.environ.pop(key, None)
            self.assertEqual(deliver.transcript_home(native), str(home / ".claude-work"))


if __name__ == "__main__":
    unittest.main()
