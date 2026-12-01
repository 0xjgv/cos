import fcntl
import json
import os
import pty
import re
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))

import leadpane  # noqa: E402
import side  # noqa: E402

AGENT_VARS = ("LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "COS_ROLE")
# A fake Rex: one session, one tab, its panes in state.json; each call is logged there.
FAKE_REX = """#!{python}
import json, sys
path = {state!r}
st = json.load(open(path))
args = [a for a in sys.argv[1:] if a != "--autostart=false"]
if args[:1] == ["--timeout"]:
    args = args[2:]
st["log"].append(args)
blocks = st["blocks"]
def opt(name):
    return args[args.index(name) + 1] if name in args else None
def missing(target):
    print('Error: block target "%s" not found' % target, file=sys.stderr)
    sys.exit(1)
out = None
if args[:2] == ["session", "inspect"]:
    if args[2] not in blocks and args[2] != "session:s":
        json.dump(st, open(path, "w"))
        missing(args[2])
    out = {{"session_id": "session:s", "windows": [{{"window_id": "window:w", "layers": [{{"blocks": [
        {{"block_id": b, "label": v["label"]}} for b, v in blocks.items()]}}]}}]}}
elif args[:2] == ["block", "call"]:
    b = blocks.get(opt("-b")) or missing(opt("-b"))
    out = {{"foreground": {{"name": b["fg"]}}}} if args[-1] == "process" else {{"records": []}}
elif args[:2] == ["block", "close"]:
    blocks.pop(args[-1], None) if args[-1] in blocks else missing(args[-1])
elif args[:1] == ["split"]:
    new = "block:side%d" % len(st["log"])
    blocks[new] = {{"label": opt("--label"), "fg": "python3.9"}}
    out = {{"block_ids": [new]}}
json.dump(st, open(path, "w"))
if out is not None:
    print(json.dumps(out))
"""


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text(body)
    path.chmod(0o755)


class Open(unittest.TestCase):
    """cos chief's side pane: opened beside the chief's pane once, reused while it runs, replaced when it is a husk."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.state = self.tmp / "rex.json"
        self.rex({"block:chief": {"label": "chief", "fg": "claude"}})
        stub(self.tmp, "rex", FAKE_REX.format(python=sys.executable, state=str(self.state)))
        path = os.environ["PATH"]
        os.environ["PATH"] = f"{self.tmp}:{path}"
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        self.ledger = str(self.tmp / "state/cos-x")

    def rex(self, blocks):
        self.state.write_text(json.dumps({"blocks": blocks, "log": []}))

    def calls(self, verb):
        return [a for a in json.loads(self.state.read_text())["log"] if a[:len(verb)] == verb]

    def test_it_opens_a_third_of_the_chiefs_tab_beside_it_unfocused_and_reuses_it(self):
        block, how = side.open_pane(self.ledger, "block:chief")
        self.assertEqual(how, "opened")
        split, = self.calls(["split"])
        command = split[split.index("--") + 1:]
        self.assertEqual(split[:split.index("--")],
                         ["split", "-s", "session:s", "-b", "block:chief", "--split=right", "--ratio", "33",
                          "--label", "cos-side:cos-x", "--focus=false", "--json"])
        self.assertEqual(command[0], "env")
        for key in AGENT_VARS:
            self.assertIn(key, command[command.index("-u", command.index(key) - 1) + 1:command.index("cos")])
        self.assertEqual(command[-3:], ["cos", "side", self.ledger])
        # A resume, a second launch: the live pane stays, and no second one opens.
        self.assertEqual(side.open_pane(self.ledger, "block:chief"), (block, "reused"))
        self.assertEqual(len(self.calls(["split"])), 1)
        self.assertEqual(self.calls(["block", "close"]), [])

    def test_a_husk_with_its_label_is_closed_and_replaced(self):
        self.rex({"block:chief": {"label": "chief", "fg": "claude"},
                  "block:husk": {"label": "cos-side:cos-x", "fg": "zsh"},
                  "block:other": {"label": "cos-side:cos-y", "fg": "python3.9"}})
        block, how = side.open_pane(self.ledger, "block:chief")
        self.assertEqual(how, "replaced")
        self.assertEqual(self.calls(["block", "close"]), [["block", "close", "-s", "session:s", "block:husk"]])
        self.assertEqual(len(self.calls(["split"])), 1)
        self.assertNotIn("block:husk", json.loads(self.state.read_text())["blocks"])
        self.assertIn("block:other", json.loads(self.state.read_text())["blocks"])

    def test_a_chief_pane_rex_does_not_know_is_an_error(self):
        with self.assertRaises(leadpane.Error):
            side.open_pane(self.ledger, "block:gone")
        self.assertEqual(self.calls(["split"]), [])

    def test_restart_stale_and_the_doorbell_never_select_it(self):
        # restart-stale types only into rex-agents workers, which rex-agents finds by this label prefix, and tells chiefs
        # over Reason with no pane; the doorbell types only into the pane `cos chief` exec'd in (tests/test_chief.py
        # checks its block is the chief's, not the side pane's).
        self.assertFalse(side.label(self.ledger).startswith(leadpane.WORKER))

class Render(unittest.TestCase):
    def item(self, n, kind="ask", ledger="cos-x", **more):
        return dict({"id": f"{ledger}:{kind}:#{n}", "ledger": ledger, "kind": kind, "task": None, "age": "5m",
                     "pr": "", "ask": f"question {n}", "text": f"question {n}\nin full", "sha": "", "diff": None,
                     "status": None, "options": ["yes: do it", "no"], "rank": n}, **more)

    def test_it_shows_the_top_item_in_full_the_rest_in_a_line_and_counts_other_ledgers(self):
        lines = side.render([self.item(1), self.item(2)], {"cos-y": 3, "watch": 1}, ["no open requests"], [], "",
                            (100, 40))
        text = "\n".join(lines)
        self.assertIn("1 of 2  cos-x:ask:#1", text)
        self.assertIn("question 1\nin full", text)
        self.assertIn("  1. yes: do it  (the asker's pick: Enter)", text)
        self.assertIn("2. ask - 5m question 2", text)
        self.assertIn("other ledgers: 4 (cos-y 3, watch 1)", text)
        self.assertIn("no open requests", text)
        self.assertTrue(all(len(line) <= 100 for line in lines))

    def test_under_60_columns_it_shows_counts_and_the_top_item_only(self):
        lines = side.render([self.item(1, ask="x" * 200), self.item(2)], {"cos-y": 3}, ["r1", "r2"], [], "", (40, 40))
        self.assertTrue(all(len(line) <= 40 for line in lines), lines)
        self.assertEqual(lines[0], "needs you 2 · other 3")
        self.assertTrue(lines[1].startswith("> ask "), lines)
        self.assertNotIn("question 2", "\n".join(lines))

    def test_it_never_draws_more_rows_than_the_pane_has_and_problems_win_them(self):
        lines = side.render([self.item(n) for n in range(1, 30)], {}, [], [], "", (100, 10))
        self.assertLessEqual(len(lines), 9)
        lines = side.render([self.item(1)], {}, [], ["p1", "p2", "p3"], "n1\nn2\nn3\nn4", (100, 6))
        self.assertEqual(lines, ["p3", "n1", "n2", "n3", "n4"])

    def test_open_requests_come_from_cos_boards_renderer_given_the_ledgers_board(self):
        real = side.RENDERER
        self.addCleanup(setattr, side, "RENDERER", real)
        side.RENDERER = None
        self.assertEqual(side.requests({"requests": []}, 80), ["(request tracking is not installed yet)"])
        side.RENDERER = lambda found, width: [f"  req-1 pending {found['requests'][0]['title'][:width - 18]}"] \
            if found["requests"] else []
        self.assertEqual(side.requests({"requests": [{"title": "x" * 99}]}, 30), ["  req-1 pending " + "x" * 12])
        self.assertEqual(side.requests({"requests": []}, 80), ["no open requests"])
        self.assertEqual(side.requests(None, 80), ["ledger read failed: requests not shown"])

    def test_a_skip_ends_when_the_item_moves_on_though_it_never_left_the_queue(self):
        # A ready PR skipped at one head, listed again at the next with no refresh in between that missed it.
        listed = [[self.item(1, kind="ready", sha="a" * 40, at="t1")], [self.item(1, kind="ready", sha="b" * 40, at="t2")]]
        real, side.review_queue.queue = side.review_queue.queue, lambda reads=None, read=None: (listed.pop(0), [], [], {})
        self.addCleanup(setattr, side.review_queue, "queue", real)
        passed = {side.review_queue.instance(self.item(1, kind="ready", sha="a" * 40, at="t1"))}
        mine, *_ = side.refresh("/s/cos-x", passed, None, {})
        self.assertEqual(mine, [])
        mine, *_ = side.refresh("/s/cos-x", passed, ([], {}), {})
        self.assertEqual([i["sha"] for i in mine], ["b" * 40])

    def test_a_passed_id_is_forgotten_once_the_queue_no_longer_lists_it(self):
        listed = [[self.item(1, kind="prompt"), self.item(2)], [self.item(2)], [self.item(1, kind="prompt")]]
        calls = []

        def queue(reads=None, read=None):
            calls.append((reads, read))
            return listed.pop(0), [], [], {}
        real, side.review_queue.queue = side.review_queue.queue, queue
        self.addCleanup(setattr, side.review_queue, "queue", real)
        passed, reads = {side.review_queue.instance(self.item(1, kind="prompt"))}, {"block:l": []}
        mine, *_ = side.refresh("/s/cos-x", passed, None, reads)
        self.assertEqual([i["id"] for i in mine], ["cos-x:ask:#2"])
        side.refresh("/s/cos-x", passed, ([], {}), reads)
        self.assertEqual(passed, set())
        mine, *_ = side.refresh("/s/cos-x", passed, ([], {}), reads)
        self.assertEqual([i["id"] for i in mine], ["cos-x:prompt:#1"])
        self.assertTrue(all(r is reads for r, _ in calls))


class Pane(unittest.TestCase):
    """cos side in a terminal, on a scratch ledger whose chief is this test's process."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp())
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f'#!/bin/sh\nexec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"\n')
        stub(bin_, "rex-agents", "#!/bin/sh\necho '{\"workers\": []}'\n")
        stub(bin_, "rex", "#!/bin/sh\nexit 1\n")
        stub(bin_, "reason-network", f'#!/bin/sh\ncase $1 in who) cat {t}/who ;; send) shift; echo "$*" >>{t}/sent ;; '
                                     f'esac\n')
        self.env = {k: v for k, v in os.environ.items() if k not in (*AGENT_VARS, "LEDGER_DIR", "CLAUDE_CODE_SESSION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        REASON_NETWORK=str(bin_ / "reason-network"), COS_RESTATE_ADMIN="http://127.0.0.1:9",
                        COS_RESTATE_INGRESS="http://127.0.0.1:9", CLAUDE_CONFIG_DIR=str(t / "claude"))
        self.ledger = t / "state/cos-x"
        self.ledger.mkdir(parents=True)
        (t / "state/cos-y").mkdir()
        (t / "state/cos-y/events.jsonl").write_text("")
        self.ask("Which port?")
        # The ledger's live chief: this process, its Claude Code registry naming conv-chief, on Reason as me/chief@m.
        pid = os.getpid()
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (t / "claude/sessions").mkdir(parents=True)
        (t / "claude/sessions" / f"{pid}.json").write_text(json.dumps({"pid": pid, "sessionId": "conv-chief"}))
        (self.ledger / "chief.json").write_text(json.dumps(
            {"procs": [{"pid": pid, "start": start, "config": str(t / "claude")}], "conv": "conv-chief"}))
        (t / "who").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/chief@m", "since": 1}]}))

    def ask(self, text, ledger=None):
        got = subprocess.run(["ledger", "ask", "-", text, "--to", "human", "--as", "driver"], capture_output=True,
                             text=True, env=dict(self.env, LEDGER_DIR=str(ledger or self.ledger)))
        self.assertEqual(got.returncode, 0, got.stderr)

    def log(self):
        return [json.loads(line) for line in (self.ledger / "events.jsonl").read_text().splitlines()]

    def side(self, columns=100, rows=40, env=None):
        """cos side on a terminal of columns x rows; (write a key, the screen so far without escapes)."""
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main(sys.argv[1:]))"
        p = subprocess.Popen([sys.executable, "-c", code, "side", str(self.ledger)], stdin=slave, stdout=slave,
                             stderr=slave, env=env or self.env, start_new_session=True)
        os.close(slave)
        out = []

        def read():
            while True:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    return
                if not chunk:
                    return
                out.append(chunk.decode(errors="replace"))
        threading.Thread(target=read, daemon=True).start()

        def stop():
            if p.poll() is None:
                p.kill()
            p.wait(timeout=10)
            os.close(master)
        self.addCleanup(stop)
        screen = lambda: re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", "".join(out)).replace("\r", "")
        return (lambda k: os.write(master, k.encode())), screen, p

    def until(self, check, seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return
            time.sleep(0.1)
        self.fail("timed out")

    def test_it_refuses_inside_an_agent_and_records_nothing(self):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main(sys.argv[1:]))"
        for key in AGENT_VARS:
            got = subprocess.run([sys.executable, "-c", code, "side", str(self.ledger)], capture_output=True,
                                 text=True, env=dict(self.env, **{key: "x"}), stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(got.returncode, 3, key)
            self.assertIn(f"only the human decides, and {key} is set", got.stderr)
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])

    def test_a_ledger_event_shows_in_the_pane_without_waiting_for_restate(self):
        # Its ledgers are the ones beside its own, whatever COS_STATE says.
        _, screen, _ = self.side(env=dict(self.env, COS_STATE=str(self.tmp / "elsewhere")))
        self.until(lambda: "Which port?" in screen())
        self.assertIn("other ledgers: 0", screen())
        self.ask("Deploy now?")
        self.until(lambda: "Deploy now?" in screen(), seconds=side.READ_S / 4)
        self.ask("Rotate keys?", ledger=self.tmp / "state/cos-y")
        self.until(lambda: "other ledgers: 1 (cos-y 1)" in screen(), seconds=side.READ_S / 4)

    def test_a_key_decides_the_top_item_through_decide_and_the_asker_gets_it(self):
        press, screen, p = self.side()
        self.until(lambda: "Which port?" in screen())
        # A key as the item comes to the top was meant for the one before: it is not applied.
        press("a")
        self.until(lambda: "cos-x:ask:#1 just came to the top: read it, then press again" in screen())
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])
        time.sleep(side.GRACE_S)
        press("r")
        self.until(lambda: "reason: " in screen())
        press("use 8081\n")
        self.until(lambda: "told the chief: sent to its session" in screen())
        decision, = [e for e in self.log() if e["kind"] == "decision"]
        self.assertEqual((decision["item"], decision["verdict"], decision["reason"], decision["by"]),
                         ("cos-x:ask:#1", "reject", "use 8081", "human"))
        self.assertIn("me/chief@m", (self.tmp / "sent").read_text())
        self.assertIn("use 8081", (self.tmp / "sent").read_text())
        self.until(lambda: "nothing needs you" in screen())
        self.assertIsNone(p.poll())
        press("q")
        self.assertEqual(p.wait(timeout=10), 0)


if __name__ == "__main__":
    unittest.main()
