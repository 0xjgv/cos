"""`cos teammate host`'s deliver action (cos/bin/deliver.py) through the cos-actions listener, against stub rex,
rex-agents, ledger, claude and reason-network that read one world file and log every call."""
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import effects  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from herdr_harness import herdr_server  # noqa: E402

from cos import teammate  # noqa: E402

# Each stub logs {cmd, argv (rex's without its connection flags), conv} and answers from world.json. The box path is baked in: Reason runs with a
# stripped environment.
STUB = r"""#!/usr/bin/env python3
import json, os, pathlib, sys, time
box, cmd, args = pathlib.Path(BOX), pathlib.Path(sys.argv[0]).name, sys.argv[1:]
world = json.loads((box / "world.json").read_text())
conv = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID")
if cmd == "rex":
    args = [a for a in args if a not in ("--autostart=false", "--timeout", "8s")]
with (box / "calls.jsonl").open("a") as f:
    f.write(json.dumps({"cmd": cmd, "argv": args, "conv": conv}) + "\n")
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
    if args[0] == "new":
        out({"session_id": "session:new", "initial_windows": [{"window_id": "window:w", "block_ids": ["block:new"]}]})
    if args[0] in ("run", "window"):
        out({"window_id": "window:w2", "block_ids": ["block:run"]})
    sys.exit(0)
if cmd == "ledger":
    board = world.get("boards", {}).get(pathlib.Path(os.environ.get("LEDGER_DIR", "")).name)
    if board is not None and args[:1] == ["show"]:
        out(next(t for t in board["tasks"] if t["id"] == args[-1]))
    sys.exit(1) if board is None else out(board)
if cmd == "rex-agents":
    sys.exit(world.get("rex_agents_rc", 0))
sys.exit(0)
"""

ME = "mini-person"
NATIVE = "11111111-2222-4333-8444-555555555555"
CONV = f"claude-code:{NATIVE}"
OWNER = "claude-code:99999999-2222-4333-8444-555555555555"
PANE = "block:01a22268-7ec4-77b4-835c-3259bbd2a7e5"
AGENT = {"process": {"foreground": {"name": "2.1.332"}},
         "program_status": {"records": [{"state": "idle", "updated_at": "2026-11-28T14:45:00+01:00"}]}}
HUSK = {"process": {"foreground": {"name": "zsh"}}, "program_status": {"records": []}}
CORE = "a" * 32
ROUTE = {"hc_name": "lead-a", "hc_terminal": "t4", "hc_machine": CORE, "hc_launch": "b" * 32}
TERMINAL = {"address": "t4", "state": "live", "name": "lead-a", "keep": False, "pid": 7,
            "labels": {"cos.launch": ROUTE["hc_launch"], "cos.conv": CONV},
            "foreground": {"name": "claude", "pid": 7}, "status": {"state": "idle"}}


class Deliver(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.box = self.tmp / "box"
        self.box.mkdir()
        for name in ("rex", "rex-agents", "ledger", "claude", "reason-network"):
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
        threading.Thread(target=server.serve_forever, daemon=True).start()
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
        """The calls that change something: a send to the session, a Rex tab, a rex-agents run."""
        return [c for c in calls if c["argv"][:1] == ["send"] or c["cmd"] == "rex-agents"
                or c["cmd"] == "rex" and {"run", "new"} & set(c["argv"])]

    def test_a_live_session_gets_the_packet_over_reason(self):
        self.world({"panes": {PANE: AGENT}, "live": [NATIVE]})
        reply, calls, _ = self.deliver()
        self.assertEqual(reply, {"id": "d-1", "result": "delivered", "why": f"sent to lp/s-{NATIVE}"})
        self.assertEqual([c["argv"] for c in self.acts(calls)], [["send", f"lp/s-{NATIVE}", "WAKE ci-failed · PR #7"]])
        who = next(c for c in calls if c["argv"][:1] == ["who"])
        self.assertEqual(who["conv"], NATIVE, "the address is looked up as the session's own conversation")

    def test_a_live_pane_with_no_reason_session_fails_and_sends_nothing(self):
        self.world({"panes": {PANE: AGENT}})
        reply, calls, _ = self.deliver()
        self.assertEqual(reply["result"], "failed")
        self.assertIn("Reason has no live session", reply["why"])
        self.assertEqual(self.acts(calls), [])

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
        reply, calls, _ = self.deliver(pane=None)
        self.assertEqual(reply["result"], "resumed")
        self.assertEqual(self.acts(calls)[0]["argv"][7:10], ["--", "/usr/bin/env", f"CLAUDE_CONFIG_DIR={work}"])

    def test_a_gone_session_with_no_transcript_or_no_resume_asked_is_failed(self):
        reply, calls, _ = self.deliver()
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("no transcript", reply["why"])
        self.transcript()
        reply, calls, _ = self.deliver(id="d-2", resume=False)
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))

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

    def herdr(self, **results):
        """This machine's Herdr core: a stub socket answering as CORE, with results by method."""
        endpoint, core = herdr_server(self)
        os.environ["HC_SOCKET"] = endpoint
        core.results.update({"server.status": {"core": {"id": CORE}}, **results})
        return core

    def test_a_live_herdr_session_gets_the_packet_over_reason_and_nothing_is_typed(self):
        core = self.herdr(**{"terminal.get": TERMINAL})
        self.world({"live": [NATIVE]})
        reply, calls, _ = self.deliver(pane=None, **ROUTE)
        self.assertEqual(reply, {"id": "d-1", "result": "delivered", "why": f"sent to lp/s-{NATIVE}"})
        self.assertEqual([c["argv"] for c in self.acts(calls)], [["send", f"lp/s-{NATIVE}", "WAKE ci-failed · PR #7"]])
        self.assertEqual({r["method"] for r in core.requests}, {"server.status", "terminal.get"})
        self.assertEqual({r["params"].get("terminal") for r in core.requests if r["method"] == "terminal.get"}, {"t4"})

    def test_a_live_herdr_terminal_with_no_reason_session_or_another_conversation_is_failed(self):
        core = self.herdr(**{"terminal.get": TERMINAL})
        reply, calls, _ = self.deliver(pane=None, **ROUTE)
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("Reason has no live session", reply["why"])
        self.world({"live": [NATIVE]})
        core.results["terminal.get"] = dict(TERMINAL, labels=dict(TERMINAL["labels"], **{"cos.conv": OWNER}))
        reply, calls, _ = self.deliver(id="d-2", pane=None, **ROUTE)
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("not in Herdr terminal lead-a", reply["why"])

    def test_a_gone_herdr_lead_resumes_on_this_core_as_its_open_task(self):
        core = self.herdr()
        (self.state / "L1").mkdir()
        (self.state / "L1" / "events.jsonl").write_text("")
        task = {"id": "a", "lead": "lead-a", "state": "review", "fields": {
            "runner": "hc", "lead_machine": CORE, "lead_terminal": "t4", "lead_launch": ROUTE["hc_launch"],
            "lead_conversation": CONV}}
        self.world({"boards": {"L1": {"tasks": [task]}}})
        with mock.patch.object(effects.leadpane, "resume_hc", return_value={"hc_terminal": "t5"}) as resume:
            reply, calls, _ = self.deliver(pane=None, **ROUTE)
            self.assertEqual(reply, {"id": "d-1", "result": "resumed", "why": "reopened lead-a at t5"})
            self.assertEqual(self.acts(calls), [])
            ledger, got, packet = resume.call_args.args
            self.assertEqual((Path(ledger).name, got["id"], packet), ("L1", "a", "WAKE ci-failed · PR #7"))
            reply, _, _ = self.deliver(id="d-2", pane=None, resume=False, **ROUTE)
            self.assertEqual(reply["result"], "failed")
            self.assertEqual(resume.call_count, 1)
        self.assertNotIn("terminal.send", {r["method"] for r in core.requests})

    def test_a_herdr_session_on_another_core_an_unread_core_or_a_partial_route_acts_on_nothing(self):
        core = self.herdr(**{"terminal.get": TERMINAL})
        self.world({"live": [NATIVE]})
        reply, calls, _ = self.deliver(pane=None, **dict(ROUTE, hc_machine="c" * 32))
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("not on this machine's", reply["why"])
        self.assertEqual([r["method"] for r in core.requests], ["server.status"])
        os.environ["HC_SOCKET"] = str(self.tmp / "absent.sock")
        reply, calls, _ = self.deliver(id="d-2", pane=None, **ROUTE)
        self.assertEqual((reply["result"], self.acts(calls)), ("unknown", []))
        reply, calls, _ = self.deliver(id="d-3", pane=None, hc_name="lead-a")
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.assertIn("bad request: hc_name must be a whole Herdr location", reply["why"])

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
        self.assertEqual(runs[0]["argv"][4:], ["resume", "--name", "lead-a", "--task", "WAKE ci-failed · PR #7"])
        self.assertEqual(runs[0]["conv"], OWNER.split(":")[1])
        # Its record without an open task to name its owner: no resume at all, not a plain one.
        self.world({"boards": {"L1": {"tasks": [dict(task, state="done")]}}})
        reply, calls, _ = self.deliver(id="d-2")
        self.assertEqual((reply["result"], self.acts(calls)), ("failed", []))
        self.world({})
        reply, calls, _ = self.deliver(id="d-3")
        self.assertEqual((reply["result"], self.acts(calls)), ("unknown", []))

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

    def test_cos_machine_records_its_person_the_orchestrator_notify_and_stop_gate_and_a_later_write_keeps_them(self):
        self.world({"who": {"machine": "laptop", "person": "laptop-person"}})
        machine = Path(__file__).resolve().parents[1] / "cos" / "bin" / "machine.py"
        run = lambda *args: subprocess.run([sys.executable, str(machine), *args], capture_output=True, text=True)
        written = lambda: json.loads((self.state / "machine.json").read_text())
        (self.state / "machine.json").unlink()
        self.assertEqual(run("--write", "--orchestrator", ME).returncode, 0)
        want = {"reason": "laptop", "person": "laptop-person", "rex": None, "orchestrator": ME, "notify": None,
                "stop_gate": None}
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
        for args in (["--orchestrator", ME], ["--write", "--orchestrator"], ["--write", "--orchestrator", "a/b"],
                     ["--write", "--notify"], ["--write", "--notify", "-x"], ["--write", "--notify", "a", "--notify", "b"],
                     ["--write", "--bogus", "x"], ["--write", "--stop-gate"], ["--write", "--stop-gate", "on"],
                     ["--write", "--stop-gate", "BLOCK"], ["--write", "--stop_gate", "block"]):
            self.assertEqual(run(*args).returncode, 2, args)
        self.assertEqual(written()["stop_gate"], "off", "a refused write changes nothing")


if __name__ == "__main__":
    unittest.main()
