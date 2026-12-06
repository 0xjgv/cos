"""`cos failover` (cos/bin/failover.py): which sessions hit their account's usage cap, read from real Claude Code
2.1.334 records, and how a capped lead or chief moves to the next account in the same conversation. HOME is a temp
dir holding the accounts; Rex panes, the ledger boards, Reason and the clock are faked, and rex-agents, ledger, rex
and claude are stubs on PATH; nothing real runs."""
import fcntl
import hashlib
import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import deliver  # noqa: E402
import effects  # noqa: E402
import identities  # noqa: E402
import failover  # noqa: E402
import leadpane  # noqa: E402
import restart  # noqa: E402
import review_queue  # noqa: E402
import revive  # noqa: E402

FIX = Path(__file__).resolve().parent / "failover"
RESET = 1796218457  # the real cap record's apiErrorParams.rate_limit_info.resetsAt
CAP = "1ff4a0d0-bbcc-4fd1-a469-512232134bc4"  # its uuid
CHIEF = "claude-code:c0c0c0c0-2222-4333-8444-555555555555"
SLUG = "-tmp-proj"
RULE = "─" * 80
# Logs each call, and whether CLAUDE_CONFIG_DIR was in its environment at all; `ledger ask` prints the item it filed,
# #41 for the first and one more for each after it. A call whose arguments hold STUB_FAIL fails.
STUB = """#!/usr/bin/env python3
import json, os, sys
try:
    asked = sum(json.loads(line)["argv"][:2] == ["ledger", "ask"] for line in open(os.environ["STUB_LOG"]))
except OSError:
    asked = 0
with open(os.environ["STUB_LOG"], "a") as f:
    f.write(json.dumps({"argv": [os.path.basename(sys.argv[0]), *sys.argv[1:]],
                        "config": os.environ.get("CLAUDE_CONFIG_DIR"), "ledger": os.environ.get("LEDGER_DIR"),
                        "as": os.environ.get("CLAUDE_CODE_SESSION_ID")}) + "\\n")
if os.environ.get("STUB_FAIL") and os.environ["STUB_FAIL"] in " ".join(sys.argv[1:]):
    sys.exit(1)
if sys.argv[1:2] == ["ask"]:
    print(json.dumps({"seq": 41 + asked, "kind": "ask"}))
sys.exit(int(os.environ.get("STUB_EXIT", "0")))
"""


# A usage menu as the reviewer drew it below a composer: indented, its heading wrapped, no cursor row drawn.
MENU = ("  What do you want to\n  do?\n    1. Stop and wait for limit to reset\n"
        "    2. Wait here, then continue automatically at Dec 10 at 10am\n"
        "    3. Add funds to continue with usage credits\n")
# Each dialog the pane model draws, verbatim: the usage cap as the 2026-12-05 capture shows it, and the whole screens
# Claude Code 2.1.337 drew in a probe pane, its copy dialog on Exit Claude Code and its confirmation armed on Go Back.
DIALOGS = {"usage-cap-dialog": (FIX / "usage-cap-dialog.2026-12-05.txt").read_text().splitlines(),
           **{name: (FIX / f"{name}.probe-2.1.337.txt").read_text().splitlines()
              for name in ("copy-dialog", "copy-confirm")}}
# The registry entry Claude Code 2.1.337 wrote for the probe's process while either copy dialog showed, verbatim.
REGISTRY = json.loads((FIX / "registry-dialog.probe-2.1.337.json").read_text())
# Each screen of the probe in tests/failover/<name>.probe-2.1.337.txt.
PROBES = ("copy-dialog", "copy-dialog-on-copy", "copy-confirm-unarmed", "copy-confirm")


def record(kind):
    return json.loads((FIX / f"{kind}.jsonl").read_text())


def sid(n):
    return f"5e551011-0000-4000-8000-{n:012d}"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Classify(unittest.TestCase):
    def test_the_real_cap_record_is_a_cap_with_its_reset(self):
        self.assertEqual(failover.classify(record("cap")), ("cap", RESET))

    def test_the_real_per_minute_429_is_rate_and_the_real_529_is_overloaded(self):
        self.assertEqual(failover.classify(record("rate")), ("rate", None))
        self.assertEqual(failover.classify(record("overloaded")), ("overloaded", None))

    def test_the_reset_is_rate_limit_infos_and_the_text_is_never_read(self):
        r = record("cap")
        r["quotaLimits"]["resetsAt"] = 1
        r["message"]["content"][0]["text"] = "something else"
        self.assertEqual(failover.classify(r), ("cap", RESET))
        r = record("rate")
        r["message"]["content"][0]["text"] = record("cap")["message"]["content"][0]["text"]
        self.assertEqual(failover.classify(r), ("rate", None), "the cap's words on a 429 are no cap")

    def test_a_normal_reply_or_another_record_is_none(self):
        r = record("cap")
        for k in ("apiError", "apiErrorParams", "quotaLimits", "error", "isApiErrorMessage", "apiErrorStatus",
                  "apiErrorType"):
            r.pop(k)
        self.assertIsNone(failover.classify(r))
        self.assertIsNone(failover.classify({"type": "last-prompt"}))
        self.assertIsNone(failover.classify(None))


class LastLimit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_each_real_transcript_reads_as_its_error_past_the_metadata_after_it(self):
        for kind, want in (("cap", ("cap", RESET)), ("rate", ("rate", None)), ("overloaded", ("overloaded", None))):
            path = FIX / f"{kind}.transcript.jsonl"
            last = json.loads(path.read_text().splitlines()[-1])
            self.assertNotEqual(last["type"], "assistant", "the error is not the last record")
            got = failover.last_limit(path)
            self.assertEqual(got[:2], want, kind)
            self.assertTrue(got[2], "the record's uuid")

    def test_a_later_normal_reply_clears_the_cap(self):
        path = self.tmp / "t.jsonl"
        shutil.copyfile(FIX / "cap.transcript.jsonl", path)
        with path.open("a") as f:
            f.write(json.dumps({"type": "assistant", "message": {"role": "assistant",
                                                                 "content": [{"type": "text", "text": "OK"}]}}) + "\n")
            f.write(json.dumps({"type": "last-prompt", "lastPrompt": "go on"}) + "\n")
        self.assertIsNone(failover.last_limit(path))

    def test_no_transcript_or_an_unreadable_line_is_none(self):
        self.assertIsNone(failover.last_limit(None))
        self.assertIsNone(failover.last_limit(self.tmp / "missing.jsonl"))
        path = self.tmp / "t.jsonl"
        path.write_text("{not json\n")
        self.assertIsNone(failover.last_limit(path))


class Dialogs(unittest.TestCase):
    # Each capture in tests/failover/, as the dialog dialog() reads it: the 2026-12-05 ones, and the whole screens
    # Claude Code 2.1.337 drew in a probe pane, its rows indented and its footer below them.
    CAPTURES = {"usage-cap-dialog.2026-12-05": "usage-cap", "copy-dialog.2026-12-05": "copy",
                "copy-confirm.2026-12-05": "confirm", "copy-dialog.probe-2.1.337": "copy",
                "copy-dialog-on-copy.probe-2.1.337": "copy", "copy-confirm-unarmed.probe-2.1.337": "confirm",
                "copy-confirm.probe-2.1.337": "confirm"}

    def test_each_real_capture_reads_as_its_dialog(self):
        for name, want in self.CAPTURES.items():
            text = (FIX / f"{name}.txt").read_text()
            with self.subTest(name), mock.patch.object(restart, "vt", lambda pane: text):
                self.assertEqual(failover.dialog({"block": "block:1"}), want)


class Claude:
    """One Claude Code process in a Rex pane: its registry entry under its account, its transcript, its screen, each
    key, text and signal that reached it (keys), and what its exit does to its pane (a lead's closes, as Rex closes a
    rex-agents worker's; a chief's shows its shell)."""

    def __init__(self, w, pid, n, account, name, kind="lead", transcript="cap"):
        self.w, self.pid, self.sid, self.account, self.name, self.kind = w, pid, sid(n), account, name, kind
        self.status, self.composer, self.shell, self.keys = "idle", "", "", []
        self.idle_s, self.rc = 600, False  # how long its status has held; whether Remote Control is connected
        self.state = "claude"  # claude, shell, gone, or frozen (exited, its pane open with no shell)
        self.start = "s"  # its start as ps prints it
        # The DIALOGS entry its pane shows over its prompt, the option row its ❯ is on, and each row Enter picked;
        # the lines drawn above that dialog (an earlier one's, say), its heading as drawn (None: as captured), and
        # when it draws its cursor row (show()).
        self.dialog, self.cursor, self.picked = None, 0, []
        self.above, self.heading, self.arms = [], None, 0
        self.listed = True  # whether rex-agents lists its pane
        self.cwd = None  # the cwd its registry names, when the test sets one
        self.registered = None  # the session id its registry names instead of its own, as one lagging behind a copy
        self.on_exit = "shell" if kind == "chief" else "gone"
        self.pane = {"name": name, "owner": identities.owner_hash(CHIEF), "session": "session:s", "block": f"block:{pid}"}
        self.log = w.config(account) / "projects" / SLUG / f"{self.sid}.jsonl"
        if transcript:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(FIX / f"{transcript}.transcript.jsonl", self.log)
        self.set(status="idle")

    def set(self, status):
        """Its registry entry with status, or, while either copy dialog shows, REGISTRY with its pid and conversation,
        as Claude Code 2.1.337 writes it."""
        self.status = status
        reg = {"pid": self.pid, "sessionId": self.registered or self.sid, "name": self.name, "version": "2.1.334",
               "status": status,
               "statusUpdatedAt": int((self.w.t - self.idle_s) * 1000), "kind": "interactive"}
        if self.rc:
            reg["bridgeSessionId"] = "session_01abc"
        if self.cwd:
            reg["cwd"] = self.cwd
        if self.dialog in ("copy-dialog", "copy-confirm"):
            reg = dict(REGISTRY, pid=self.pid, sessionId=self.registered or self.sid)
        path = self.w.config(self.account) / "sessions" / f"{self.pid}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(reg))

    def layout(self):
        """Its dialog's lines, where the dialog starts (its top border, else its heading), its heading, its indent, and
        its option rows: each line below the heading at that indent, then ❯ and a space or two spaces, then text."""
        lines = DIALOGS[self.dialog]
        top = next((i for i, line in enumerate(lines) if line.startswith("▔")), None)  # its top border, if drawn
        start, head = (0, 0) if top is None else (top, top + 1)
        pad = lines[head][:len(lines[head]) - len(lines[head].lstrip())]
        rows = [i for i, line in enumerate(lines) if i > head and line.startswith(pad)
                and line[len(pad):len(pad) + 2] in ("❯ ", "  ") and line[len(pad) + 2:len(pad) + 3].strip()]
        return lines, start, head, pad, rows

    def rows(self):
        return self.layout()[4]

    def show(self, dialog):
        """Claude Code opens dialog (None: none) as 2.1.337 does: its copy dialog with its cursor on Exit Claude Code,
        its confirmation on Go Back with no cursor row drawn for its first arm_s; while either shows, its registry
        entry is REGISTRY, with its pid and conversation."""
        self.dialog, self.cursor = dialog, int(dialog == "copy-confirm")
        self.arms = self.w.t + self.w.arm_s if dialog == "copy-confirm" else 0
        if dialog in ("copy-dialog", "copy-confirm"):
            self.set(self.status)

    def by_hand(self, *rows):
        """The human picks each row that starts with one of rows, in turn: its cursor there, then Enter."""
        for row in rows:
            lines, _, _, pad, at = self.layout()
            self.cursor = next(i for i, x in enumerate(at) if lines[x][len(pad) + 2:].startswith(row))
            self.choose()

    def screen(self):
        if self.state != "claude":
            return "% " + self.shell + "\n"
        said = ["❯ hi", "  ⎿  You've hit your 5-hour limit · resets 2:34pm (Europe/Madrid)"]
        if self.dialog:
            lines, start, head, pad, rows = self.layout()
            at = rows[self.cursor] if self.w.t >= self.arms else None
            lines = [pad + ("❯ " if i == at else "  ") + line[len(pad) + 2:] if i in rows else line
                     for i, line in enumerate(lines)]
            lines = ((lines[:start] if start else said) + self.above + lines[start:head]
                     + (self.heading or lines[head:head + 1]) + lines[head + 1:])
            return "\n".join(lines) + "\n"
        return "\n".join(said + [RULE, "❯\xa0" + self.composer, RULE, "  ⚠ Usage limit reached · limit resets 2:34pm",
                                 "    Continuing automatically at 2:34pm · Esc to cancel"]) + "\n"

    def send(self, text):
        """Typed text: on the usage-cap dialog, a digit picks the row it numbers at once, wherever the cursor is, and
        one that numbers no row does nothing, as Claude Code 2.1.337's numbered pickers took digits in a probe pane; on
        the copy dialog or its confirmation, which number no row, it confirms nothing and puts the cursor back on the
        row the dialog opens on, as 2.1.337 did there; else it goes to the prompt, or the shell."""
        self.keys.append(("send", text))
        if self.dialog == "usage-cap-dialog":
            if text.isdigit() and 1 <= int(text) <= len(self.rows()):
                self.choose(int(text) - 1)
        elif self.dialog:
            self.cursor = int(self.dialog == "copy-confirm")
        elif self.state == "claude":
            self.composer += text
        else:
            self.shell += text

    def choose(self, row=None):
        """What picking its dialog's row (its cursor row by default, as Enter picks) does: a row cos must never pick is
        only recorded."""
        lines, _, _, pad, rows = self.layout()
        picked = lines[rows[self.cursor if row is None else row]][len(pad) + 2:]
        self.picked.append(picked)
        if picked == "1. Stop and wait for limit to reset":
            self.stop()
        elif picked == "Exit Claude Code":
            self.leave()
        elif picked.startswith("Copy to "):
            self.show("copy-confirm")
        elif picked == "Go Back":
            self.show("copy-dialog")
        elif picked == "Continue":  # a branched session under a new id, each copy's its own, its history copied there
            self.registered = self.sid if self.w.lag else None
            self.dialog, self.sid = None, sid(int(self.sid[-12:]) + 500 * self.picked.count("Continue"))
            branch = self.w.config(self.account) / "projects" / SLUG / f"{self.sid}.jsonl"
            shutil.copyfile(self.log, branch)
            self.log = branch
            self.set("idle")

    def resume(self, conv, says="hi"):
        """/resume of the conversation conv in its process, another task's: its transcript under its account holds one
        user turn that says says, its registry names it, and its prompt is back."""
        self.dialog, self.sid, self.registered = None, conv, None
        self.log = self.w.config(self.account) / "projects" / SLUG / f"{conv}.jsonl"
        self.log.write_text(json.dumps({"type": "user", "uuid": f"turn-{conv[-4:]}", "sessionId": conv,
                                        "message": {"role": "user", "content": says}}) + "\n")
        self.set("idle")

    def stop(self):
        """Its usage-cap dialog closes as "Stop and wait" closes it: its prompt is back, and its idle time starts
        over."""
        self.dialog, self.idle_s = None, 0
        self.set("idle")

    def leave(self):
        """Claude Code exits from its copy dialog: its registry entry goes, and its pane closes or shows its shell."""
        (self.w.config(self.account) / "sessions" / f"{self.pid}.json").unlink()
        self.dialog, self.state = None, self.on_exit

    def key(self, name):
        """A key as Claude Code 2.1.337 took it in a probe pane: Esc exits it from its copy dialog, whatever row the
        cursor is on, and takes its confirmation back to that dialog, its cursor drawn or not, neither copying; on its
        usage-cap dialog Esc is that dialog's cancel, as its bundle binds it, which stops as "Stop and wait" does and
        picks no row, wherever the cursor is."""
        self.keys.append(("key", name))
        if name == "escape" and self.dialog == "usage-cap-dialog":
            self.stop()
            return
        if name == "escape" and self.dialog == "copy-dialog":
            self.leave()
            return
        if name == "escape" and self.dialog == "copy-confirm":
            self.show("copy-dialog")
            return
        if self.dialog and name in ("down", "up"):
            self.cursor = max(0, min(len(self.rows()) - 1, self.cursor + (1 if name == "down" else -1)))
            return
        if name != "enter":
            return
        if self.dialog:
            self.choose()

    def term(self):
        """SIGTERM, which Claude Code takes as an exit (leave), whatever its screen shows, unless on_exit is claude (it
        outlives the signal)."""
        self.keys.append(("signal", "SIGTERM"))
        if self.on_exit != "claude":
            self.leave()


class World(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home"
        self.work = str(self.home / ".claude-work")
        (self.home / ".claude").mkdir(parents=True)
        (self.home / ".claude.json").write_text("{}")
        Path(self.work).mkdir()
        (Path(self.work) / ".claude.json").write_text("{}")
        (self.home / ".claude-old").mkdir()  # no .claude.json: no account
        self.state = self.tmp / "state"
        self.ledger = self.state / "cos-x"
        self.ledger.mkdir(parents=True)
        (self.ledger / "events.jsonl").write_text("")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for tool in ("rex-agents", "ledger", "rex", "claude"):
            (self.bin / tool).write_text(STUB)
            (self.bin / tool).chmod(0o755)
        self.stub_log = self.tmp / "stub.log"
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "COS_STATE": str(self.state),
                                           "STUB_LOG": str(self.stub_log), "CLAUDE_CONFIG_DIR": self.work,
                                           "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"})
        env.start()
        self.addCleanup(env.stop)
        for key in ("LEDGER_DIR", "COS_LEAD_CONFIG", "STUB_FAIL"):
            os.environ.pop(key, None)
        self.t = RESET - 3600.0
        self.claudes, self.tasks, self.popups = [], [], []
        # Each Rex session `rex new` opened, by its arguments; whether cos chief, run there, records itself and brings
        # its Claude Code up; and why Rex refuses to open one, if it does.
        self.launched, self.records, self.refuses = [], True, None
        # reused: pid -> the start of a later process that took it, or of one that runs behind another program in its
        # pane; ps prints "" for any other pid no Claude Code here runs.
        self.refused, self.reused = None, {}
        self.arm_s = 0.5  # how long a copy confirmation draws no cursor row once open (Claude Code 2.1.337: 500 ms)
        self.listed_late = False  # whether rex-agents lists a resumed lead's pane only once the test says so
        self.kept = []  # each frozen pane (no shell) Rex keeps once the lead that ran there resumed elsewhere
        self.lag = False  # whether a copied session's registry names the id it was copied from until the test says
        self.prs = {}  # task id -> (url, state) effects.lead_pr gives, else its recorded pr, open
        self.on_resume = None  # the dialog a session shows once it comes back on its new account
        self.unread = False  # whether every Rex read of a pane fails
        # Restate: each PR's subscribers, as its state holds them, and each ingress.send, as (object, key, handler, arg).
        self.subscribers, self.handed = {}, []
        # A pane Rex closed (a lead's, with its process) reads as Rex reading nothing, as one it fails to read does.
        pane = lambda p: None if self.unread else next(
            (c for c in self.claudes if c.pane["block"] == p["block"] and c.state != "gone"), None)
        patches = [
            mock.patch.object(failover, "now", lambda: self.t),
            mock.patch.object(restart, "now", lambda: self.t),
            mock.patch.object(restart, "sleep", lambda s: setattr(self, "t", self.t + s)),
            mock.patch.object(restart, "front", lambda p: (lambda c: (False, None) if c is None else (
                True, c.pid if c.state == "claude" else None))(pane(p))),
            mock.patch.object(restart, "screen", lambda p: pane(p).screen() if pane(p) else ""),
            mock.patch.object(restart, "vt", lambda p: pane(p).screen() if pane(p) else ""),
            mock.patch.object(restart, "rex_send", lambda p, text: pane(p).send(text)),
            mock.patch.object(restart, "rex_key", lambda p, key: pane(p).key(key)),
            mock.patch.object(identities, "lstart", lambda pid, timeout=None: next(
                (c.start for c in self.claudes if c.pid == pid and c.state == "claude"), self.reused.get(pid, ""))),
            mock.patch.object(effects, "husk", lambda p: (lambda c: None if c is None else c.state == "shell")(pane(p))),
            mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: [
                c.pane for c in self.claudes if c.kind == "lead" and c.state != "gone" and c.listed]),
            mock.patch.object(effects, "ledgers", lambda: (str(self.state), [str(self.ledger)])),
            mock.patch.object(effects, "read_board", lambda env=None: {"tasks": self.tasks}),
            mock.patch.object(effects, "refusal", lambda t, conv=None, elsewhere=True, clean=True: self.refused),
            mock.patch.object(effects, "lead_pr", lambda t, timeout=30: self.prs.get(t["id"]) or (
                (t["fields"]["pr"], "OPEN") if t["fields"].get("pr") else (None, "NONE"))),
            mock.patch.object(leadpane, "run", self.place),
            mock.patch.object(leadpane, "rex", self.rex),
            mock.patch.object(os, "kill", self.kill),
            mock.patch.object(failover, "popup", lambda text: (self.popups.append(text), True)[1]),
            mock.patch.object(restart, "popup", lambda text: (self.popups.append(text), True)[1]),
            mock.patch.object(failover.ingress, "query", lambda sql, timeout=5: [
                {"service_key": key, "value_utf8": json.dumps(subs)} for key, subs in self.subscribers.items()]),
            mock.patch.object(failover.ingress, "send", lambda *a, **k: self.handed.append(a)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def place(self, ledger, command, execute, owner=None, ignore=None):
        """leadpane.run of a resume: rex-agents runs it, and once it succeeded the lead comes back (resumed())."""
        got = execute(command)
        if got[0]:
            self.resumed()
        return got

    def kill(self, pid, sig):
        """os.kill: SIGTERM to a Claude Code here (term); no other process may be signalled."""
        c = next((c for c in self.claudes if c.pid == pid and c.state == "claude"), None)
        if c is None or sig != signal.SIGTERM:
            raise AssertionError(f"os.kill({pid}, {sig}): no Claude Code here runs as pid {pid}")
        c.term()

    def rex(self, *args, parse=True, stdin=None):
        """leadpane.rex, which revive.open_chief and leadpane.view call here: `rex new` opens a Rex session,
        session:new, whose command is a chief's reopen line, where cos chief brings the chief back (back), unless
        records is false; Rex refuses it with refuses, when set. `rex session inspect <block or session>` gives the Rex
        session of the pane that block is, or that session, with the block of each pane here it holds, a frozen one
        Rex kept (kept) included, and finds no block or session no pane here is in, nor one of a pane Rex closed."""
        if args[:2] == ("session", "inspect"):
            panes = [c.pane for c in self.claudes if c.state != "gone"] + self.kept
            pane = next((x for x in panes if args[2] in (x["block"], x["session"])), None)
            if pane is None:
                raise leadpane.Error(f'{"session" if args[2].startswith("session:") else "block"} target "{args[2]}" '
                                     "not found")
            session = pane["session"]
            return {"session_id": session, "windows": [{"layers": [{"blocks": [
                {"block_id": x["block"]} for x in panes if x["session"] == session]}]}]}
        self.assertEqual(args[0], "new")
        self.launched.append(args)
        if self.refuses:
            raise leadpane.Error(self.refuses)
        if self.records:
            argv = shlex.split(args[-1].split(" && ", 1)[1])
            self.back(next((a.split("=", 1)[1] for a in argv if a.startswith("CLAUDE_CONFIG_DIR=")), "default"))
        return {"session_id": "session:new"}

    def back(self, account):
        """cos chief runs the chief's conversation as a new Claude Code in a new pane of session:new, the Rex session
        `rex new` opened, on account, records that process and pane in chief.json, as it records itself before it
        becomes Claude Code, and it shows on_resume."""
        old = next(c for c in self.claudes if c.kind == "chief")
        new = Claude(self, old.pid + 1000, int(old.sid[-12:]), account, "chief", kind="chief", transcript=None)
        new.pane["session"] = "session:new"
        self.assertTrue(new.log.exists(), "the move copied its transcript")
        rec = json.loads((self.ledger / "chief.json").read_text())
        proc = {"pid": new.pid, "start": "s", "pane": new.pane["block"], "session": None,
                "config": None if account == "default" else account}
        (self.ledger / "chief.json").write_text(json.dumps(dict(rec, procs=[proc], pane=proc["pane"],
                                                                config=proc["config"])))
        new.show(self.on_resume)
        self.claudes[self.claudes.index(old)] = new
        return new

    def config(self, account):
        return self.home / ".claude" if account == "default" else Path(account)

    def now_on(self, name):
        return next(c for c in self.claudes if c.name == name)

    def lead(self, n, account="default", transcript="cap", name=None, pid=None):
        c = Claude(self, pid or 100 + n, n, account, name or f"lead-{n}", transcript=transcript)
        self.claudes.append(c)
        self.tasks.append({"id": f"t{n}", "lead": c.name, "state": "active",
                           "fields": {"owner": CHIEF, "lead_conversation": f"claude-code:{c.sid}"}})
        return c

    def chief(self, n=9, account="default", transcript="cap", args=None):
        c = Claude(self, 100 + n, n, account, "chief", kind="chief", transcript=transcript)
        self.claudes.append(c)
        config = str(self.config(account))
        # session null, as cos chief records it: Rex sets REX_BLOCK in a pane, not REX_SESSION.
        proc = {"pid": c.pid, "start": "s", "pane": c.pane["block"], "session": None, "config": config}
        (self.ledger / "chief.json").write_text(json.dumps({
            "procs": [proc], "conv": c.sid, "previous": None, "pane": c.pane["block"], "session": None,
            "cwd": str(self.tmp / "repo"), "config": config, **({"args": args} if args is not None else {})}))
        return c

    def resumed(self):
        """Each lead rex-agents resumed since the last call comes back on the account it was resumed on, as rex-agents
        would run it: a new process with the same conversation and the transcript the move copied."""
        for call in self.calls("rex-agents"):
            if call.get("seen"):
                continue
            argv = call["argv"]
            name = argv[argv.index("--name") + 1]
            to = argv[argv.index("--env") + 1].split("=", 1)[1] or "default"
            old = next(c for c in self.claudes if c.name == name)
            new = Claude(self, old.pid + 1000, int((old.registered or old.sid)[-12:]), to, name, transcript=None)
            self.assertTrue(new.log.exists(), "the move copied its transcript")
            new.listed = not self.listed_late
            new.show(self.on_resume)
            if old.state == "frozen":  # Rex keeps that pane, open with no shell
                self.kept.append(old.pane)
            self.claudes[self.claudes.index(old)] = new
        self.seen = len(self.calls("rex-agents"))

    def calls(self, tool):
        lines = self.stub_log.read_text().splitlines() if self.stub_log.exists() else []
        got = [json.loads(line) for line in lines]
        return [dict(c, seen=i < getattr(self, "seen", 0)) for i, c in
                enumerate(c for c in got if c["argv"][0] == tool)]

    def run_main(self, *argv):
        with redirect_stdout(io.StringIO()) as out:
            code = failover.main(list(argv))
        return code, out.getvalue()

    def state_file(self):
        path = self.state / ".sessions" / "failover.json"
        return json.loads(path.read_text()) if path.exists() else None

    @contextmanager
    def committing(self, reply=None):
        """effects.run with the ledger committing to its events each `ledger say` the stub takes, as the real ledger
        does, then answering reply, the stub's own answer by default (a reply lost to a timeout, say)."""
        run = effects.run

        def say(*argv, **kwargs):
            got = run(*argv, **kwargs)
            if argv[:2] != ("ledger", "say") or not got[0]:
                return got
            with (self.ledger / "events.jsonl").open("a") as f:
                f.write(json.dumps({"seq": 90 + len(self.calls("ledger")), "actor": "failover", "kind": "say",
                                    "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.t)), "task": argv[2],
                                    "text": argv[5]}) + "\n")
            return reply or got
        with mock.patch.object(effects, "run", say):
            yield

    def edit_pending(self, change):
        """failover.json with change(its pending entries) applied, as an earlier cos might have left them."""
        path = self.state / ".sessions" / "failover.json"
        recs = json.loads(path.read_text())
        change(recs["pending"])
        path.write_text(json.dumps(recs))

    def with_reset(self, c, at=None, uuid=None):
        """c's transcript with its cap record's reset moved to at, or its uuid made uuid: each session's own cap record
        has its own."""
        lines = c.log.read_text().splitlines()
        for i, line in enumerate(lines):
            r = json.loads(line)
            if r.get("apiError") == "usage_limit_reached":
                info = r["apiErrorParams"]["rate_limit_info"]
                info["resetsAt"], r["uuid"] = at or info["resetsAt"], uuid or r["uuid"]
                lines[i] = json.dumps(r)
        c.log.write_text("\n".join(lines) + "\n")


class Leads(World):
    def test_a_capped_lead_moves_to_the_next_account_in_the_same_conversation(self):
        c = self.lead(1)
        code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        self.assertEqual(c.keys, [("signal", "SIGTERM")], "SIGTERM, and no key")
        (call,) = self.calls("rex-agents")
        argv = call["argv"]
        self.assertEqual(argv[:5] + argv[6:], ["rex-agents", "resume", "--name", "lead-1", "--task", "--env",
                                               f"CLAUDE_CONFIG_DIR={self.work}"])
        self.assertIn("usage cap", argv[5])
        self.assertIn("~/.claude-work", argv[5])
        self.assertIn("Continue where you stopped", argv[5])
        self.assertEqual(call["ledger"], str(self.ledger))
        self.assertEqual(sha(Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"), sha(c.log))
        ledger = [x["argv"] for x in self.calls("ledger")]
        self.assertEqual(ledger[0], ["ledger", "set", "t1", "--as", "failover", "--if", "lead=lead-1", "--if",
                                     f"owner={CHIEF}", f"account={self.work}"])
        self.assertEqual(ledger[1][:5], ["ledger", "say", "t1", "--as", "failover"])
        self.assertTrue(ledger[1][5].startswith("failover: default hit its usage cap"), ledger[1][5])
        self.assertEqual(self.state_file()["moved"], {c.sid: [CAP, RESET, "default"]})
        self.assertEqual(self.state_file()["caps"], {"default": RESET})
        self.assertEqual(self.popups, [])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual((self.state_file()["rebind"], out.count("lead-1: ")), ({}, 1), "its task names it already")

    def test_two_moves_of_one_task_whose_failover_lines_read_alike_each_say_theirs(self):
        c = self.lead(1)
        os.environ["STUB_FAIL"] = "failover: default"  # the ledger refuses each failover: line meanwhile
        self.run_main("--auto")
        back = Claude(self, 300, 1, "default", "lead-1")  # its conversation back on the default account, where it
        cap = next(json.loads(x) for x in back.log.read_text().splitlines() if "usage_limit_reached" in x)
        cap["uuid"], cap["apiErrorParams"]["rate_limit_info"]["resetsAt"] = "cap-2", RESET + 7 * 86400
        with back.log.open("a") as f:  # goes on and hits a cap that resets a week later, at the same hour
            f.write(json.dumps(cap) + "\n")
        self.claudes[next(i for i, x in enumerate(self.claudes) if x.name == "lead-1")] = back
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        first, second = (x["text"] for x in self.state_file()["notices"])
        line = f"failover: default hit its usage cap, resets {failover.when(RESET)}; moved to ~/.claude-work"
        self.assertEqual((first[:len(line)], second[:len(line)]), (line, line), "the same reset, a week apart")
        said = len(self.calls("ledger"))
        with self.committing():
            self.run_main("--auto")
            self.run_main("--auto")
        says = [x["argv"][5] for x in self.calls("ledger")[said:] if x["argv"][1] == "say"]
        self.assertEqual((says, self.state_file()["notices"]), ([first, second], []))
        self.assertEqual(self.state_file()["moved"], {c.sid: ["cap-2", RESET + 7 * 86400, "default"]})

    def test_a_failover_line_the_ledger_took_is_said_once_though_its_receipt_then_cannot_be_read(self):
        self.lead(1)
        with self.committing(reply=(False, "", "timed out")):  # the ledger takes the line, its reply lost
            self.run_main("--auto")
        self.assertEqual(len(self.state_file()["notices"]), 1)
        with mock.patch.object(failover.ideas, "committed", side_effect=OSError("busy")):
            _, out = self.run_main("--auto")
        self.assertIn("cos failover: the events of cos-x cannot be read, so the failover: line on t1 waits for the "
                      "next pass", out)
        self.run_main("--auto")
        says = [x for x in self.calls("ledger") if x["argv"][1] == "say"]
        self.assertEqual((len(says), self.state_file()["notices"]), (1, []))

    def test_dry_run_predicts_a_failover_line_only_once_its_receipt_reads_and_lacks_it(self):
        self.lead(1)
        with self.committing(reply=(False, "", "timed out")):  # the ledger takes the line, its reply lost
            self.run_main("--auto")
        with mock.patch.object(failover.ideas, "committed", side_effect=OSError("busy")):
            _, out = self.run_main("--dry-run")
        self.assertIn("the events of cos-x cannot be read, so the failover: line on t1 would wait", out)
        self.assertNotIn("would say", out)
        _, out = self.run_main("--dry-run")
        self.assertNotIn("would say", out, "the ledger holds it already")
        self.assertEqual(len(self.state_file()["notices"]), 1)

    def test_a_move_to_the_default_account_passes_an_empty_config_and_rex_agents_runs_without_one(self):
        self.lead(1, account=self.work)
        self.run_main("--auto")
        (call,) = self.calls("rex-agents")
        self.assertEqual(call["argv"][-2:], ["--env", "CLAUDE_CONFIG_DIR="])
        self.assertIsNone(call["config"], "rex-agents adds its caller's CLAUDE_CONFIG_DIR back over an empty one")
        self.assertIn("account=default", self.calls("ledger")[0]["argv"])

    def test_the_copy_keeps_the_original_byte_identical_and_takes_the_directory_beside_it(self):
        c = self.lead(1)
        c.log.chmod(0o600)
        side = c.log.with_suffix("") / "subagents" / "agent-1.jsonl"
        side.parent.mkdir(parents=True)
        side.write_text('{"type": "assistant"}\n')
        before = sha(c.log)
        self.run_main("--auto")
        moved = Path(self.work) / "projects" / SLUG
        self.assertEqual(sha(c.log), before)
        self.assertEqual(sha(moved / f"{c.sid}.jsonl"), before)
        self.assertEqual((moved / c.sid / "subagents" / "agent-1.jsonl").read_text(), side.read_text())
        self.assertTrue(side.exists(), "copied, never moved")
        self.assertEqual((moved / f"{c.sid}.jsonl").stat().st_mode & 0o777, 0o600, "as private as the original")

    def test_a_file_named_as_its_conversation_beside_the_transcript_is_never_copied(self):
        c = self.lead(1)
        c.log.with_suffix("").write_text('{"type": "user", "uuid": "saved-elsewhere"}\n')  # a file, not its directory
        _, out = self.run_main("--auto")
        moved = Path(self.work) / "projects" / SLUG
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual((sha(moved / f"{c.sid}.jsonl"), (moved / c.sid).exists()), (sha(c.log), False))

    def test_a_transcript_gone_once_the_lead_exits_resumes_nothing_on_an_earlier_copy_there(self):
        c = self.lead(1)
        there, earlier = Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl", c.log.read_bytes()[:154]
        there.parent.mkdir(parents=True)
        there.write_bytes(earlier)  # an earlier copy: the original's first bytes
        real = c.term

        def term():  # its transcript is archived as it exits
            real()
            c.log.rename(c.log.with_name("archived.jsonl"))
        c.term = term
        _, out = self.run_main("--auto")
        self.assertEqual((self.calls("rex-agents"), there.read_bytes()), ([], earlier))
        self.assertIn(f"lead-1: failed: its transcript {c.log} is not a regular file, so cos copies nothing", out)
        (text,) = self.popups
        self.assertIn(f"its transcript {c.log} is not a regular file", text)

    def test_a_copy_over_a_file_holding_what_the_original_lacks_gets_no_exit_and_one_pop_up_naming_both(self):
        c = self.lead(1)
        side = c.log.with_suffix("") / "subagents" / "agent-1.jsonl"
        side.parent.mkdir(parents=True)
        side.write_text('{"type": "assistant", "uuid": "a"}\n')
        moved = Path(self.work) / "projects" / SLUG
        there = moved / c.sid / "subagents" / "agent-1.jsonl"
        there.parent.mkdir(parents=True)
        there.write_text('{"type": "assistant", "uuid": "only-there"}\n')
        (moved / f"{c.sid}.jsonl").write_bytes(c.log.read_bytes()[:-100])  # an earlier copy: the original's first bytes
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents"), there.read_text()),
                         ([], [], '{"type": "assistant", "uuid": "only-there"}\n'))
        self.assertIn(f"lead-1: waits: {there} holds what {side} does not", out)
        (text,) = self.popups
        self.assertIn(f"{there} holds what {side} does not, so cos moves it nowhere", text)
        self.run_main("--auto")
        self.assertEqual((len(self.popups), c.keys), (1, []), "one pop-up per cap")
        there.unlink()  # the human sets it aside
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(sha(moved / f"{c.sid}.jsonl"), sha(c.log), "its earlier copy, its first bytes, replaced")

    def test_a_file_written_there_between_the_check_and_the_copy_is_not_overwritten(self):
        c = self.lead(1)
        there = Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"
        real = c.term

        def term():  # another pane writes the conversation there while this one exits
            real()
            there.parent.mkdir(parents=True, exist_ok=True)
            there.write_text('{"type": "user", "uuid": "only-there"}\n')
        c.term = term
        _, out = self.run_main("--auto")
        self.assertEqual((there.read_text(), self.calls("rex-agents")),
                         ('{"type": "user", "uuid": "only-there"}\n', []))
        self.assertIn(f"lead-1: failed: {there} holds what {c.log} does not", out)
        (text,) = self.popups
        self.assertIn(f"{there} holds what {c.log} does not", text)

    def test_a_turn_written_there_while_the_copy_runs_is_kept_and_the_copy_stops(self):
        c = self.lead(1)
        side = c.log.with_suffix("") / "subagents" / "agent-1.jsonl"
        side.parent.mkdir(parents=True)
        side.write_text('{"type": "assistant", "uuid": "a"}\n{"type": "assistant", "uuid": "b"}\n')
        there = Path(self.work) / "projects" / SLUG / c.sid / "subagents" / "agent-1.jsonl"
        there.parent.mkdir(parents=True)
        there.write_text('{"type": "assistant", "uuid": "a"}\n')  # an earlier copy: the original's first bytes
        turn, copyfile = '{"type": "user", "uuid": "only-there"}\n', shutil.copyfile

        def writes(src, dst, **kwargs):  # another writer appends a turn there while cos copies the transcript
            if Path(src) == c.log:
                with there.open("a") as f:
                    f.write(turn)
            return copyfile(src, dst, **kwargs)
        with mock.patch.object(shutil, "copyfile", writes):
            _, out = self.run_main("--auto")
        self.assertEqual((there.read_text(), self.calls("rex-agents")), ('{"type": "assistant", "uuid": "a"}\n' + turn,
                                                                          []))
        self.assertIn(f"lead-1: failed: {there} changed since cos compared it with {side}", out)
        (text,) = self.popups
        self.assertIn(f"{there} changed since cos compared it with {side}", text)

    def test_a_linked_directory_beside_the_transcript_gets_no_exit_and_one_pop_up_naming_it(self):
        c = self.lead(1)
        archive = self.tmp / "archive"
        archive.mkdir()
        (archive / "agent-1.jsonl").write_text('{"type": "assistant", "uuid": "a"}\n')
        link = c.log.with_suffix("") / "subagents"
        link.parent.mkdir()
        link.symlink_to(archive)
        there = Path(self.work) / "projects" / SLUG / c.sid / "subagents" / "agent-1.jsonl"
        there.parent.mkdir(parents=True)
        there.write_text('{"type": "assistant", "uuid": "only-there"}\n')
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents"), there.read_text()),
                         ([], [], '{"type": "assistant", "uuid": "only-there"}\n'))
        self.assertIn(f"lead-1: waits: {link} is a link, which cos never follows", out)
        (text,) = self.popups
        self.assertIn(f"{link} is a link, which cos never follows, so cos moves it nowhere", text)

    def test_a_lead_that_is_not_idle_waits_for_a_later_pass(self):
        c = self.lead(1)
        c.set("busy")
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents")), ([], []))
        self.assertIn("lead-1: waits", out)
        self.assertEqual(self.state_file()["moved"], {})
        c.set("idle")
        self.run_main("--auto")
        self.assertEqual(len(self.calls("rex-agents")), 1)

    def test_a_lead_idle_less_than_restart_stales_window_waits(self):
        c = self.lead(1)
        c.idle_s = restart.IDLE_S - 1
        c.set("idle")
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents")), ([], []))
        self.assertIn(f"lead-1: waits: idle {restart.IDLE_S - 1} s of {restart.IDLE_S}", out)
        self.t += 1
        self.run_main("--auto")
        self.assertEqual(len(self.calls("rex-agents")), 1)

    def test_a_lead_whose_registry_says_idle_but_not_since_when_waits(self):
        c = self.lead(1)
        path = self.config("default") / "sessions" / f"{c.pid}.json"
        path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text()).items() if k != "statusUpdatedAt"}))
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents")), ([], []))
        self.assertIn("lead-1: waits: its registry says idle but not since when", out)

    def test_a_draft_or_a_continue_in_its_prompt_holds_back_its_stop_with_one_pop_up_naming_its_pane(self):
        a, b = self.lead(1), self.lead(2)
        a.composer = "a reply half written"
        b.composer = "continue"  # as Claude Code may leave it once its usage-cap dialog closes
        _, out = self.run_main("--auto")
        self.assertEqual((a.keys, b.keys, self.calls("rex-agents"), self.state_file()["moved"]), ([], [], [], {}))
        self.assertIn("lead-1: waits: its prompt holds text, which its SIGTERM would lose", out)
        self.assertIn("lead-2: waits: its prompt holds text, which its SIGTERM would lose", out)
        self.assertEqual(len(self.popups), 2)
        for c, text in zip((a, b), self.popups):
            self.assertIn(f"{c.name} hit default's usage cap", text)
            self.assertIn(f"send or clear what its prompt holds, in its pane {c.pane['block']}", text)
        self.run_main("--auto")
        self.assertEqual((a.keys, b.keys, len(self.popups)), ([], [], 2), "one pop-up per cap")
        a.composer = b.composer = ""
        _, out = self.run_main("--auto")
        self.assertEqual(([c.keys for c in (a, b)], len(self.calls("rex-agents"))), ([[("signal", "SIGTERM")]] * 2, 2))

    def test_a_draft_shows_in_no_line_of_the_pass_and_no_pop_up_which_name_its_pane_and_what_to_do(self):
        c = self.lead(1)
        c.composer = "my password is hunter2"
        _, out = self.run_main("--auto")
        real = revive.os.replace

        def replace(src, dst):  # the human types once cos read its prompt
            real(src, dst)
            if Path(dst).name == "failover.json" and c.sid in json.loads(Path(dst).read_text())["moved"]:
                c.composer = "my password is hunter3"
        c.composer = ""
        with mock.patch.object(revive.os, "replace", replace):
            more = self.run_main("--auto")[1]
        self.assertEqual((c.keys, self.calls("rex-agents")), ([], []))
        for text in [out, more, *self.popups]:
            self.assertNotIn("hunter", text)
        (text,) = self.popups
        self.assertIn(f"send or clear what its prompt holds, in its pane {c.pane['block']}", text)

    def test_a_lead_whose_footer_holds_a_numbered_status_line_has_an_empty_prompt_and_moves(self):
        c = self.lead(1)
        real = c.screen
        c.screen = lambda: real().replace("  ⚠ Usage limit reached · limit resets 2:34pm\n", "  1. Review queue · idle\n")
        _, out = self.run_main("--auto")
        self.assertEqual(c.keys, [("signal", "SIGTERM")])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)

    def test_a_lead_whose_footer_holds_a_cursorless_usage_menu_gets_no_signal(self):
        c = self.lead(1)
        real = c.screen
        c.screen = lambda: real().replace("  ⚠ Usage limit reached · limit resets 2:34pm\n", MENU)
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents")), ([], []))
        self.assertIn("lead-1: waits: cos cannot read its prompt, which may hold a draft its SIGTERM would lose", out)

    def test_a_prompt_cos_cannot_read_holds_back_its_stop_and_so_does_a_draft_typed_while_its_move_is_saved(self):
        c = self.lead(1)
        with mock.patch.object(restart, "vt", lambda p: ""):  # Rex captures nothing; its process reads as before
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: cos cannot read its prompt, which may hold a draft its SIGTERM would lose", out)
        self.assertEqual((c.keys, self.calls("rex-agents"), len(self.popups)), ([], [], 1))
        real = revive.os.replace

        def replace(src, dst):  # the human types once cos read its prompt
            real(src, dst)
            if Path(dst).name == "failover.json" and c.sid in json.loads(Path(dst).read_text())["moved"]:
                c.composer = "wait,"
        with mock.patch.object(revive.os, "replace", replace):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: no SIGTERM went: its prompt holds text, which its SIGTERM would lose", out)
        self.assertEqual((c.keys, self.calls("rex-agents"), self.state_file()["moved"]), ([], [], {}))

    def test_a_lead_on_its_usage_cap_dialog_gets_esc_alone_then_moves_once_idle_again(self):
        c = self.lead(1)
        c.dialog = "usage-cap-dialog"
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked, c.dialog), ([("key", "escape")], [], None))
        self.assertIn("lead-1: waits: answered its usage-cap dialog with Esc (stop and wait)", out)
        self.assertEqual((self.calls("rex-agents"), self.state_file()["moved"]), ([], {}))
        self.t += restart.IDLE_S - 1
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: waits: idle {restart.IDLE_S - 1} s of {restart.IDLE_S}", out)
        self.t += 1
        _, out = self.run_main("--auto")
        self.assertEqual(c.keys[1:], [("signal", "SIGTERM")])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)

    def test_a_usage_cap_dialog_whose_cursor_is_on_2_or_3_gets_esc_alone_and_never_add_funds(self):
        for at in (1, 2):
            with self.subTest(cursor=at):
                c = self.lead(at)
                c.dialog, c.cursor = "usage-cap-dialog", at
                _, out = self.run_main("--auto")
                self.assertEqual((c.keys, c.picked, c.dialog), ([("key", "escape")], [], None))
                self.assertIn(f"lead-{at}: waits: answered its usage-cap dialog with Esc (stop and wait)", out)
        self.assertEqual(self.calls("rex-agents"), [])

    def test_a_cursor_moved_to_add_funds_while_cos_checks_its_process_still_gets_esc_alone(self):
        c = self.lead(1)
        c.dialog = "usage-cap-dialog"
        read, front = [False], restart.front

        def moved(pane):  # the human presses Down twice between a screen read and the next process check
            if read[0]:
                c.cursor, read[0] = 2, False
            return front(pane)
        with mock.patch.object(restart, "vt", lambda p: (read.__setitem__(0, True), c.screen())[1]), \
                mock.patch.object(restart, "front", moved):
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked, c.dialog), ([("key", "escape")], [], None))
        self.assertIn("lead-1: waits: answered its usage-cap dialog with Esc (stop and wait)", out)

    def test_a_usage_cap_dialog_still_shown_after_its_esc_gets_no_further_key(self):
        c = self.lead(1)
        c.dialog, c.cursor = "usage-cap-dialog", 2
        c.key = lambda name: c.keys.append(("key", name))  # a frame Claude Code does not redraw
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked, self.calls("rex-agents")), ([("key", "escape")], [], []))
        self.assertIn(f"lead-1: waits: its usage-cap dialog still shows {restart.START_S} s after its Esc; no further "
                      "key", out)

    def test_a_usage_cap_dialog_whose_pane_cannot_be_read_after_its_esc_is_not_said_answered(self):
        c = self.lead(1)
        c.dialog = "usage-cap-dialog"
        c.key = lambda name: c.keys.append(("key", name))  # its menu stays open after the Esc
        vt = restart.vt
        with mock.patch.object(restart, "vt", lambda p: "" if c.keys else vt(p)):  # no capture reads from then on
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents")), ([("key", "escape")], []))
        self.assertNotIn("answered its usage-cap dialog", out)
        self.assertIn(f"lead-1: waits: its pane cannot be read {restart.START_S} s after its Esc; no further key", out)

    def test_a_usage_cap_frame_gets_no_key_while_its_process_registers_a_permission_prompt_or_another_conversation(
            self):
        c = self.lead(1)
        c.dialog = "usage-cap-dialog"  # a frame its pane still shows after Claude Code moved on to a permission prompt
        path = self.config("default") / "sessions" / f"{c.pid}.json"
        reg = dict(json.loads(path.read_text()), status="waiting", waitingFor="permission prompt")
        path.write_text(json.dumps(reg))
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked), ([], []))
        self.assertIn("lead-1: waits: Claude Code registers its process as waiting for a permission prompt, which "
                      "a key would answer; no key", out)
        c.set("idle")
        vt = restart.vt

        def resumed(pane):  # a /resume in its pane as cos reads it: its process registers another conversation
            c.registered = sid(77)
            c.set("idle")
            return vt(pane)
        with mock.patch.object(restart, "vt", resumed):
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked), ([], []))
        self.assertIn(f"lead-1: waits: its Claude Code (pid {c.pid}) runs another conversation now, {sid(77)}, not "
                      f"{c.sid}; no key", out)

    def test_a_lead_whose_process_resumes_another_conversation_while_its_move_is_saved_gets_no_signal(self):
        c = self.lead(1)
        real = revive.os.replace

        def replace(src, dst):  # a /resume in its pane once cos checked it: its process registers another conversation
            real(src, dst)
            if Path(dst).name == "failover.json" and c.sid in json.loads(Path(dst).read_text())["moved"]:
                c.registered = sid(77)
                c.set("idle")
        with mock.patch.object(revive.os, "replace", replace):
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents"), self.state_file()["moved"]), ([], [], {}))
        self.assertIn(f"lead-1: waits: no SIGTERM went: its Claude Code (pid {c.pid}) runs another conversation now, "
                      f"{sid(77)}, not {c.sid}", out)

    def test_a_lead_whose_process_turns_to_a_busy_conversation_while_cos_reads_its_prompt_gets_no_signal(self):
        c = self.lead(1)
        real = restart.vt

        def vt(pane):  # its last prompt read: a /resume of a busy conversation lands in its process meanwhile
            if c.sid in (self.state_file() or {}).get("moved", {}):
                c.registered = sid(77)
                c.set("busy")
            return real(pane)
        with mock.patch.object(restart, "vt", vt):
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents"), self.state_file()["moved"], self.handed), ([], [], {}, []))
        self.assertFalse(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), "no end mark")
        self.assertIn(f"lead-1: waits: no SIGTERM went: its Claude Code (pid {c.pid}) runs another conversation now, "
                      f"{sid(77)}, not {c.sid}", out)

    def test_an_earlier_usage_menu_above_its_copy_dialog_gets_no_enter(self):
        c = self.lead(1)
        c.dialog, c.cursor = "copy-dialog", 1  # on Change login
        c.above = ["❯ 1. Stop and wait for limit to reset" if line.startswith("❯") else line
                   for line in DIALOGS["usage-cap-dialog"]]
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked), ([], []), "no key and no signal: no prompt cos can read shows")
        self.assertIn("lead-1: waits: cos cannot read its prompt", out)
        self.assertNotIn("answered its usage-cap dialog", out)

    def test_a_wrapped_usage_heading_below_an_earlier_menu_gets_no_key(self):
        c = self.lead(1)
        c.dialog, c.cursor = "usage-cap-dialog", 2  # on Add funds
        c.above = list(DIALOGS["usage-cap-dialog"])  # an earlier menu, its cursor drawn on 1
        c.heading = ["What do you want", "to do?"]
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked), ([], []), "no key and no signal: no prompt cos can read shows")
        self.assertIn("lead-1: waits: cos cannot read its prompt", out)
        self.assertNotIn("answered its usage-cap dialog", out)

    def test_only_a_complete_menu_the_screen_ends_with_is_read_and_one_with_two_cursors_is_none(self):
        c = self.lead(1)
        c.dialog = "copy-dialog"
        self.assertEqual(failover.dialog(c.pane), "copy")
        screen = c.screen
        c.screen = lambda: screen().replace("  Change login", "❯ Change login")
        self.assertIsNone(failover.dialog(c.pane), "two cursor rows")
        c.screen = lambda: screen() + "something else\n"
        self.assertIsNone(failover.dialog(c.pane), "more after its rows")
        c.screen = lambda: screen().replace("  Change login\n", "")
        self.assertIsNone(failover.dialog(c.pane), "a row missing")
        c.screen = lambda: screen().replace("This session belongs to another account", "This session belongs")
        self.assertIsNone(failover.dialog(c.pane), "its heading wrapped")

    def test_transient_errors_move_nothing(self):
        a, b = self.lead(1, transcript="rate"), self.lead(2, transcript="overloaded")
        _, out = self.run_main("--auto")
        self.assertEqual((a.keys, b.keys, self.calls("rex-agents"), self.popups), ([], [], [], []))
        self.assertEqual(self.state_file()["caps"], {})

    def test_a_lead_the_resume_guard_refuses_is_not_moved(self):
        c = self.lead(1)
        self.refused = ("failed", "t1's PR https://github.com/o/r/pull/7 is merged: cos close t1, never resume it")
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents")), ([], []))
        self.assertIn("cos close t1", out)

    def test_a_fork_left_on_the_capped_account_with_the_cap_another_moved_for_still_moves(self):
        self.lead(1)
        self.lead(2).set("busy")  # its transcript ends with the same cap record, inherited
        self.run_main("--auto")
        self.claudes[1].set("idle")
        _, out = self.run_main("--auto")
        self.assertEqual([x["argv"][3] for x in self.calls("rex-agents")], ["lead-1", "lead-2"])
        self.assertIn("lead-2: moved from default to ~/.claude-work", out)

    def test_a_receipt_that_names_no_account_holds_back_its_own_session_alone(self):
        a, b = self.lead(1), self.lead(2)  # b's transcript ends with the same cap record, a fork's
        path = self.state / ".sessions" / "failover.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"moved": {a.sid: [CAP, RESET]}}))  # as cos wrote it before it kept the account
        _, out = self.run_main("--auto")
        self.assertEqual(([x["argv"][3] for x in self.calls("rex-agents")], a.keys), (["lead-2"], []))
        self.assertIn("lead-2: moved from default to ~/.claude-work", out)

    def test_many_capped_at_once_each_move_once_to_the_same_account_across_two_passes(self):
        self.lead(1)
        self.with_reset(self.lead(2), uuid="cap-2")
        self.with_reset(self.lead(3), uuid="cap-3")
        self.claudes[2].set("busy")
        self.run_main("--auto")
        self.assertEqual([x["argv"][3] for x in self.calls("rex-agents")], ["lead-1", "lead-2"])
        self.resumed()  # their copied transcripts still end with the cap they left
        self.claudes[2].set("idle")
        self.run_main("--auto")
        self.resumed()
        self.run_main("--auto")
        calls = self.calls("rex-agents")
        self.assertEqual([x["argv"][3] for x in calls], ["lead-1", "lead-2", "lead-3"])
        self.assertEqual({x["argv"][-1] for x in calls}, {f"CLAUDE_CONFIG_DIR={self.work}"})
        self.assertEqual(self.state_file()["caps"], {"default": RESET}, "the cap they carried is not ~/.claude-work's")
        self.assertEqual(self.popups, [])

    def test_every_account_capped_pops_up_once_with_the_earliest_reset_and_moves_nothing(self):
        a, b = self.lead(1), self.lead(2, account=self.work)
        early = RESET - 1800
        self.with_reset(b, early)
        _, out = self.run_main("--auto")
        self.assertEqual((a.keys, b.keys, self.calls("rex-agents")), ([], [], []))
        (text,) = self.popups
        self.assertIn("every Claude account is capped", text)
        self.assertIn(time.strftime("%H:%M", time.localtime(early)), text)
        self.assertIn("on ~/.claude-work", text)
        self.assertIn("2 sessions wait", text)
        self.assertEqual(self.state_file()["alerted"], early)
        self.run_main("--auto")
        self.assertEqual((len(self.popups), a.keys, b.keys), (1, [], []), "one pop-up per earliest reset")

    def test_a_fresh_cap_on_the_new_account_with_the_same_reset_counts_where_the_copied_one_does_not(self):
        c = self.lead(1)
        self.run_main("--auto")
        self.resumed()
        new = next(x for x in self.claudes if x.name == "lead-1")
        self.run_main("--auto")
        self.assertEqual((self.state_file()["caps"], self.popups), ({"default": RESET}, []), "the copied cap")
        with new.log.open("a") as f:
            fresh = json.loads((FIX / "cap.jsonl").read_text().splitlines()[0])
            f.write(json.dumps(dict(fresh, uuid="fresh-cap", sessionId=c.sid)) + "\n")
        self.run_main("--auto")
        self.assertEqual(self.state_file()["caps"], {"default": RESET, self.work: RESET})
        (text,) = self.popups
        self.assertIn("every Claude account is capped", text)
        self.assertEqual(len(self.calls("rex-agents")), 1, "nowhere left to move it")

    def test_a_fresh_cap_a_copied_branch_hits_before_its_move_is_confirmed_counts_for_its_new_account(self):
        self.on_resume = "copy-dialog"
        self.lead(1)
        self.run_main("--auto")
        new = next(x for x in self.claudes if x.name == "lead-1")
        real = new.choose

        def choose():  # its branch hits a cap of its own as soon as it runs
            real()
            if new.picked[-1] == "Continue":
                with new.log.open("a") as f:
                    fresh = json.loads((FIX / "cap.jsonl").read_text().splitlines()[0])
                    f.write(json.dumps(dict(fresh, uuid="fresh-cap", sessionId=new.sid)) + "\n")
        new.choose = choose
        new.by_hand("Copy to", "Continue")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.run_main("--auto")
        self.assertEqual(self.state_file()["caps"], {"default": RESET, self.work: RESET})

    def test_a_cap_whose_reset_passed_is_dropped_and_that_account_takes_sessions_again(self):
        self.lead(1)
        b = self.lead(2, account=self.work)
        early = RESET - 1800
        self.with_reset(b, early)
        self.run_main("--auto")
        self.t = early + 1
        self.run_main("--auto")
        self.assertEqual(self.state_file()["caps"], {"default": RESET})
        (call,) = self.calls("rex-agents")
        self.assertEqual((call["argv"][3], call["argv"][-1]), ("lead-1", f"CLAUDE_CONFIG_DIR={self.work}"))
        self.assertEqual(b.keys, [], "past its reset, ~/.claude-work's own lead stays")

    def test_a_projects_directory_on_the_next_account_cos_cannot_list_holds_back_its_move(self):
        c = self.lead(1)
        hidden = Path(self.work) / "projects" / SLUG
        hidden.mkdir(parents=True)
        hidden.chmod(0o300)  # entered by name, never listed: an earlier copy there would go unseen
        self.addCleanup(hidden.chmod, 0o700)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: cos cannot list the conversations on ~/.claude-work, which no copy of it may take "
                      "for its own: ", out)
        self.assertIn(str(hidden), out)
        self.assertEqual((c.keys, self.calls("rex-agents"), self.state_file()["moved"]), ([], [], {}))
        hidden.chmod(0o700)
        _, out = self.run_main("--auto")
        self.assertEqual(c.keys, [("signal", "SIGTERM")])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)

    def test_a_lead_that_does_not_exit_pops_up_the_human_and_is_not_tried_again(self):
        c = self.lead(1)
        c.on_exit = "claude"  # it outlives its SIGTERM
        _, out = self.run_main("--auto")
        self.assertEqual(self.calls("rex-agents"), [])
        (text,) = self.popups
        self.assertIn("lead-1", text)
        self.assertIn(f"lead-1: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
        self.run_main("--auto")
        self.assertEqual((len(self.popups), c.keys), (1, [("signal", "SIGTERM")]))

    def test_a_sigterm_s_end_shows_by_ps_or_with_ps_unread_by_its_registry_entry_and_its_pane_together(self):
        by_ps, by_both, entry_only, pane_only, in_front = (self.lead(n) for n in range(1, 6))

        def term(c, pane, entry=True, ps=True):  # SIGTERM leaves its pane as said, its registry entry unless entry
            def go():  # is false, and ps reading nothing for its pid unless ps is true
                c.keys.append(("signal", "SIGTERM"))
                c.state = pane
                if not entry:
                    (self.config("default") / "sessions" / f"{c.pid}.json").unlink()
                if not ps:
                    c.start = self.reused[c.pid] = None
            c.term = go
        term(by_ps, "gone")  # ps reads its pid gone; its registry entry stays
        term(by_both, "gone", entry=False, ps=False)  # Rex closes its pane and its registry entry goes
        term(entry_only, "frozen", entry=False, ps=False)  # its registry entry goes; its pane stays open, no shell
        term(pane_only, "gone", ps=False)  # Rex closes its pane; its registry entry stays
        term(in_front, "claude", entry=False, ps=False)  # its registry entry goes; its process runs on in its pane
        code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        copied = lambda c: (Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl").exists()
        for c in (by_ps, by_both):
            self.assertIn(f"{c.name}: moved from default to ~/.claude-work", out)
            self.assertTrue(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), c.name)
        self.assertEqual(sorted(x["argv"][3] for x in self.calls("rex-agents")), ["lead-1", "lead-2"])
        stuck = (entry_only, pane_only, in_front)
        for c in stuck:
            self.assertIn(f"{c.name}: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
            self.assertEqual((failover.claim.end_mark(f"claude-code:{c.sid}").exists(), copied(c)), (False, False),
                             f"{c.name}: no end mark, nothing copied")
        self.assertEqual([c.name in text for c, text in zip(stuck, self.popups)], [True] * 3)
        self.assertEqual((in_front.keys, in_front.state), ([("signal", "SIGTERM")], "claude"))
        state = self.state_file()
        self.assertEqual(({c.sid for c in stuck} <= set(state["moved"]), state["pending"]), (True, {}),
                         "their caps kept, none pending")
        _, out = self.run_main("--dry-run")
        self.assertNotIn("lead-5: would move", out)
        self.run_main("--auto")
        self.assertEqual((in_front.keys, len(self.popups)), ([("signal", "SIGTERM")], 3), "no second signal, no pop-up")

    def test_ps_reading_its_process_after_its_sigterm_outweighs_a_registry_entry_gone_or_a_pane_missing_once(self):
        omitted, unregistered, unread = (self.lead(n) for n in range(1, 4))

        def outlives(c, then):  # it outlives its SIGTERM, which then does what then does
            def term():
                c.keys.append(("signal", "SIGTERM"))
                then()
            c.term = term

        def turn():  # its next turn starts with a draft in its prompt, and one listing misses its pane
            omitted.composer, omitted.listed = "half a thought", False
            omitted.set("busy")
        outlives(omitted, turn)
        outlives(unregistered, (self.config("default") / "sessions" / f"{unregistered.pid}.json").unlink)
        outlives(unread, lambda: setattr(unread, "start", None) or setattr(unread, "listed", False))  # ps reads nothing
        listed = effects.live_workers

        def listing(env=None, timeout=None):  # a pane one listing missed is in the next, as Rex never closed it
            got = listed(env=env, timeout=timeout)
            omitted.listed = unread.listed = True
            return got
        with mock.patch.object(effects, "live_workers", listing):
            _, out = self.run_main("--auto")
        for c in (omitted, unregistered, unread):
            self.assertIn(f"{c.name}: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
            self.assertFalse(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), c.name)
        self.assertEqual((self.calls("rex"), self.calls("rex-agents")), ([], []), "no pane closed, nothing resumed")
        self.assertEqual((len(self.popups), omitted.composer), (3, "half a thought"))

    def test_a_registry_entry_cos_cannot_look_up_after_its_sigterm_shows_nothing_though_rex_closed_its_pane(self):
        sessions = self.config("default") / "sessions"
        self.addCleanup(sessions.chmod, 0o700)

        def looped(c):  # its entry a link to itself: stat raises ELOOP, which Path.exists() reads as no file
            entry = sessions / f"{c.pid}.json"
            entry.unlink()
            entry.symlink_to(entry.name)
        for n, lost in enumerate((lambda c: sessions.chmod(0o000), looped), 1):
            c = self.lead(n)

            def term(c=c, lost=lost):  # Rex closes its pane, ps reads nothing for its pid, and its entry is lost
                c.keys.append(("signal", "SIGTERM"))
                c.state, self.reused[c.pid] = "gone", None
                lost(c)
            c.term = term
            _, out = self.run_main("--auto")
            sessions.chmod(0o700)
            self.assertIn(f"{c.name}: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
            self.assertFalse(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), c.name)
            self.assertFalse((Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl").exists(), "nothing copied")
        self.assertEqual((self.calls("rex-agents"), len(self.popups)), ([], 2), "nothing resumed, a pop-up each")

    def test_ps_reading_its_process_again_once_its_end_showed_while_ps_could_not_be_read_vetoes_the_move(self):
        c = self.lead(1)

        def term():  # its registry entry goes and its pane shows its shell while ps reads nothing for its pid
            c.keys.append(("signal", "SIGTERM"))
            (self.config("default") / "sessions" / f"{c.pid}.json").unlink()
            c.state, self.reused[c.pid] = "shell", None
        c.term = term
        husk = effects.husk

        def recovers(pane):  # ps reads the process cos found again, its start unchanged, while Rex reads its pane
            self.reused[c.pid] = c.start
            return husk(pane)
        with mock.patch.object(effects, "husk", recovers):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: failed: ps reads it running after its SIGTERM", out)
        self.assertFalse(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), "no end mark")
        self.assertFalse((Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl").exists(), "nothing copied")
        self.assertEqual((self.calls("rex"), self.calls("rex-agents")), ([], []), "no pane closed, nothing resumed")
        (text,) = self.popups
        self.assertIn("lead-1", text)
        self.assertEqual((c.sid in self.state_file()["moved"], self.state_file()["pending"]), (True, {}),
                         "its cap kept, nothing pending")

    def test_an_end_whose_read_answers_after_the_exit_window_shows_nothing_and_each_read_asks_only_the_time_left(self):
        c = self.lead(1)
        signalled, reads = [], []

        def term():  # Rex closes its pane, ps reads nothing for its pid, and its registry entry goes
            c.keys.append(("signal", "SIGTERM"))
            c.leave()
            self.reused[c.pid] = None
            signalled.append((self.t, len(reads)))
        c.term = term
        rex, listed, ps = self.rex, effects.live_workers, identities.lstart

        def slow(*args, **kwargs):  # Rex answers an inspect 40 s late
            if args[:2] == ("session", "inspect"):
                self.t += 40
            return rex(*args, **kwargs)

        def timed(read):  # read, noting when it was asked and the time it was given
            def call(*args, timeout=None, **kwargs):
                reads.append((self.t, timeout))
                return read(*args, timeout=timeout, **kwargs)
            return call
        with mock.patch.object(leadpane, "rex", slow), mock.patch.object(effects, "live_workers", timed(listed)), \
                mock.patch.object(identities, "lstart", timed(ps)):
            _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
        self.assertFalse(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), "no end mark")
        self.assertEqual((self.calls("rex"), self.calls("rex-agents")), ([], []), "no pane closed, nothing resumed")
        ((at, first),) = signalled
        self.assertEqual([timeout is not None and t + timeout <= at + restart.EXIT_S for t, timeout in reads[first:]],
                         [True], "ps, given only the time left, and no listing")

    def test_a_last_ps_read_that_answers_past_the_exit_window_moves_nothing_and_is_given_only_the_time_left(self):
        c = self.lead(1)
        reads = []

        def term():  # Rex closes its pane and its registry entry goes, while ps reads nothing for its pid
            c.keys.append(("signal", "SIGTERM"))
            c.leave()
            self.reused[c.pid] = None
        c.term = term
        ps = identities.lstart

        def stalls(pid, timeout=None):  # the read after the one that saw its end stalls 45 s, or times out sooner
            if pid == c.pid and c.keys:
                reads.append(timeout)
                if len(reads) == 2:
                    late = timeout is None or timeout >= 45
                    self.t += 45 if late else timeout
                    return "" if late else None
            return ps(pid, timeout=timeout)
        with mock.patch.object(identities, "lstart", stalls):
            _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
        self.assertFalse(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), "no end mark")
        self.assertFalse((Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl").exists(), "nothing copied")
        self.assertEqual((self.calls("rex"), self.calls("rex-agents")), ([], []), "no pane closed, nothing resumed")
        self.assertEqual((len(self.popups), reads[1]), (1, restart.EXIT_S), "the last read given what was left")

    def test_with_ps_unread_a_block_rex_itself_finds_no_more_shows_a_lead_or_chief_ended_whatever_a_listing_says(self):
        stale, unread, chief = self.lead(1), self.lead(2), self.chief()
        for c in (stale, unread, chief):  # Rex closes its block, its registry entry goes, and ps reads nothing for it
            c.on_exit, self.reused[c.pid] = "gone", None
        listed, rex = effects.live_workers, self.rex

        def lagging(env=None, timeout=None):  # a listing that still names stale's block once Rex closed it
            got = listed(env=env, timeout=timeout)
            return got if stale.pane in got else got + [stale.pane]

        def failing(*args, **kwargs):  # Rex fails to read unread's block
            if args[:3] == ("session", "inspect", unread.pane["block"]):
                raise leadpane.Error("rex session inspect: connection refused")
            return rex(*args, **kwargs)
        with mock.patch.object(effects, "live_workers", lagging), mock.patch.object(leadpane, "rex", failing):
            _, out = self.run_main("--auto")
        for c in (stale, chief):
            self.assertIn(f"{c.name}: moved from default to ~/.claude-work", out)
            self.assertTrue(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), c.name)
        self.assertIn(f"lead-2: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
        self.assertFalse(failover.claim.end_mark(f"claude-code:{unread.sid}").exists(), "a Rex error shows nothing")
        self.assertEqual([x["argv"][3] for x in self.calls("rex-agents")], ["lead-1"])
        (text,) = self.popups
        self.assertIn("lead-2", text)

    def test_with_ps_unread_only_rex_s_not_found_naming_its_block_shows_a_running_lead_s_pane_gone(self):
        other, null = self.lead(1), self.lead(2)
        for c in (other, null):  # it outlives its SIGTERM in its listed block, its registry entry gone, ps unread

            def term(c=c):
                c.keys.append(("signal", "SIGTERM"))
                (self.config("default") / "sessions" / f"{c.pid}.json").unlink()
                c.start = None
            c.term = term
        rex = self.rex

        def answers(*args, **kwargs):  # Rex names another target for one block, and answers null for the other
            if args[:3] == ("session", "inspect", other.pane["block"]):
                raise leadpane.Error('Error: session target "session:other" not found')
            if args[:3] == ("session", "inspect", null.pane["block"]):
                return None
            return rex(*args, **kwargs)
        with mock.patch.object(leadpane, "rex", answers):
            _, out = self.run_main("--auto")
        for c in (other, null):
            self.assertIn(f"{c.name}: failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM", out)
            self.assertFalse(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), c.name)
            self.assertFalse((Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl").exists(), "nothing copied")
        self.assertEqual((self.calls("rex-agents"), len(self.popups)), ([], 2), "nothing resumed, one pop-up each")

    def test_a_lead_its_sigterm_ended_tells_its_prs_nothing_so_a_wake_it_holds_waits_for_its_resume(self):
        moved, failed = self.lead(1), self.lead(2)
        self.subscribers = {f"https://github.com/o/r/pull/{c.pid}": [{"conv": f"claude-code:{c.sid}",
                                                                     "status": "active"}] for c in (moved, failed)}
        os.environ["STUB_FAIL"] = "lead-2"  # its resume fails
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn("lead-2: failed:", out)
        for c in (moved, failed):
            self.assertTrue(failover.claim.end_mark(f"claude-code:{c.sid}").exists(), c.name)
        self.assertEqual(self.handed, [], "no PR.session(live=False), as after an unclean exit")

    def test_a_failed_copy_pops_up_the_line_to_resume_it_and_the_pass_goes_on(self):
        a, b = self.lead(1), self.lead(2)
        real = shutil.copyfile

        def full(src, dst, **kwargs):
            if a.sid in str(src):
                raise OSError(28, "No space left on device")
            return real(src, dst, **kwargs)
        with mock.patch.object(shutil, "copyfile", full):
            code, out = self.run_main()
        self.assertEqual(code, 1, out)
        self.assertIn("lead-1: failed: copying its transcript", out)
        (text,) = self.popups
        self.assertIn("No space left on device", text)
        self.assertIn("rex-agents resume --name lead-1", text)
        self.assertEqual([x["argv"][3] for x in self.calls("rex-agents")], ["lead-2"], "lead-2 still moves")

    def test_the_by_hand_line_runs_what_the_failed_resume_ran(self):
        self.lead(1)
        os.environ["STUB_EXIT"] = "1"
        self.run_main("--auto")
        del os.environ["STUB_EXIT"]
        (text,) = self.popups
        line = text.split("By hand: ", 1)[1]
        subprocess.run(shlex.split(line), check=True)
        ran, by_hand = [dict(c, seen=None) for c in self.calls("rex-agents")]
        self.assertEqual(by_hand, ran)
        self.assertEqual(ran["as"], CHIEF.split(":", 1)[1], "as its task's owner")

    def test_a_lead_s_pane_rex_still_has_once_it_ended_is_never_closed_and_a_pop_up_names_it(self):
        frozen, taken = self.lead(1), self.lead(2)
        frozen.on_exit = "frozen"  # Rex leaves its pane open with no shell
        other = Claude(self, 999, 99, "default", "other", transcript=None)  # a process that then runs in taken's pane,
        other.pane, other.composer, other.listed, other.state = dict(taken.pane), "a draft", False, "gone"  # unlisted
        self.claudes.append(other)

        def term():  # taken exits, and other takes its block
            taken.keys.append(("signal", "SIGTERM"))
            taken.leave()
            other.state = "claude"
        taken.term = term
        _, out = self.run_main("--auto")
        self.assertEqual(self.calls("rex"), [], "no rex block close")
        self.assertEqual((other.keys, other.composer), ([], "a draft"))
        self.assertEqual(sorted(x["argv"][3] for x in self.calls("rex-agents")), ["lead-1", "lead-2"],
                         "each resumed as one with no pane")
        self.assertEqual([c.pane["block"] in text for c, text in zip((frozen, taken), self.popups)], [True, True])
        for c in (frozen, taken):
            self.assertIn(f"{c.name}: its old pane {c.pane['block']} is still open, and cos closes no pane", out)

    def test_a_lead_whose_pane_is_a_husk_once_it_ended_has_it_closed_and_resumes_as_cos_revive_does(self):
        c = self.lead(1)
        c.on_exit = "shell"  # Rex leaves its pane a husk: a bare shell with no agent status records
        _, out = self.run_main("--auto")
        close = ["rex", "--autostart=false", "block", "close", "-s", c.pane["session"], c.pane["block"]]
        self.assertEqual([x["argv"] for x in self.calls("rex")], [close])
        self.assertEqual([x["argv"][3] for x in self.calls("rex-agents")], ["lead-1"])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertNotIn("is still open", out)
        self.assertEqual(self.popups, [])

    def test_the_old_pane_a_lead_s_pop_up_names_is_the_one_rex_itself_reads_still_open_or_cannot_read(self):
        taken, closed, unread = self.lead(1), self.lead(2), self.lead(3)
        taken.on_exit, closed.on_exit, unread.on_exit = "shell", "gone", "frozen"  # a husk; closed by Rex; kept open
        husk, listed, rex = effects.husk, effects.live_workers, self.rex

        def occupied(pane):  # a program takes taken's shell right after a read that saw it a husk
            got = husk(pane)
            if got and pane["block"] == taken.pane["block"]:
                taken.state = "frozen"
            return got

        def lagging(env=None, timeout=None):  # a listing that still names closed's block once Rex closed it
            got = listed(env=env, timeout=timeout)
            return got if closed.pane in got else got + [closed.pane]

        def failing(*args, **kwargs):  # Rex fails to read unread's block
            if args[:3] == ("session", "inspect", unread.pane["block"]):
                raise leadpane.Error("rex session inspect: connection refused")
            return rex(*args, **kwargs)
        with mock.patch.object(effects, "husk", occupied), mock.patch.object(effects, "live_workers", lagging), \
                mock.patch.object(leadpane, "rex", failing):
            _, out = self.run_main("--auto")
        self.assertEqual(self.calls("rex"), [], "no rex block close")
        self.assertIn("lead-1: its old pane block:101 is still open, and cos closes no pane but a husk", out)
        self.assertIn("lead-3: Rex cannot read whether its old pane block:103 is still open (rex session inspect: "
                      "connection refused), and cos closes no pane but a husk", out)
        self.assertNotIn("lead-2: its old pane", out)
        first, second = self.popups
        self.assertIn("Its old pane block:101 is still open", first)
        self.assertIn("Rex cannot read whether its old pane block:103 is still open", second)
        self.assertEqual([x["argv"][3] for x in self.calls("rex-agents")], ["lead-1", "lead-2", "lead-3"])

    def test_the_pane_a_lead_left_is_never_taken_for_the_one_it_resumed_in(self):
        c = self.lead(1)
        c.on_exit = "frozen"  # Rex keeps its pane, labelled with its worker, with no shell
        os.environ["STUB_FAIL"] = "lead-1"  # rex-agents refuses its resume beside that label
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn("lead-1: failed: rex-agents refused it, and cos could not verify the pane it resumed in on "
                      "~/.claude-work; it stays pending", out)
        (text,) = self.popups
        self.assertIn("its resume failed", text)
        self.assertIn("Its old pane block:101 is still open", text)
        self.assertEqual([self.state_file()["pending"][c.sid][k] for k in ("pane", "old")], [None, "block:101"])
        there = Claude(self, 999, 1, self.work, "lead-1", transcript=None)  # runs the conversation moved, idle, in
        there.pane, c.state = dict(c.pane), "gone"  # that block, on the account it moved to
        self.claudes.append(there)
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertEqual((self.calls("ledger"), there.keys), ([], []), "no account=, nothing typed")
        self.assertIsNone(self.state_file()["pending"][c.sid]["pane"])
        there.state = "gone"  # the human closes that block and resumes it, which opens its own pane
        self.claudes.append(Claude(self, 1101, 1, self.work, "lead-1", transcript=None))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_the_old_pane_a_lead_s_receipt_names_is_read_once_its_resume_ran_whether_that_failed_or_not(self):
        frozen, husk = self.lead(1), self.lead(2)
        frozen.on_exit, husk.on_exit = "frozen", "shell"  # kept open with no shell; a husk

        def place(ledger, command, execute, owner=None, ignore=None):
            if "lead-2" in command:  # placement fails before it closes the husk
                raise leadpane.Error("no room in its owner's playground")
            frozen.state = "gone"  # Rex closes lead-1's old pane during placement
            return self.place(ledger, command, execute, owner, ignore)
        with mock.patch.object(leadpane, "run", place):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertNotIn("lead-1: its old pane", out)
        self.assertIn("lead-2: failed: failed: no place in the playground", out)
        (text,) = self.popups
        self.assertIn("lead-2", text)
        self.assertIn("its resume failed", text)
        self.assertIn("Its old pane block:102 is still open: look at it.", text)
        self.assertEqual(self.calls("rex"), [], "no rex block close")

    def test_a_resume_rex_agents_reads_live_whose_new_pane_the_next_listing_cannot_show_fails_and_moves_later(self):
        c = self.lead(1)
        placed, listed = [], effects.live_workers

        def lost(ledger, command, execute, owner=None, ignore=None):  # it launched, but rex-agents' reply timed out
            self.place(ledger, command, execute, owner, ignore)
            placed.append("placed")
            return False, "Command '[rex-agents resume ...]' timed out after 120 seconds"

        def flaky(env=None, timeout=None):  # the listing after the one that read its new pane live fails that pass
            if placed:
                placed.append("listed")
                if len(placed) > 2:
                    return None
            return listed(env=env, timeout=timeout)
        with mock.patch.object(leadpane, "run", lost), mock.patch.object(effects, "live_workers", flaky):
            code, out = self.run_main()
        self.assertEqual(code, 1)
        (text,) = self.popups
        self.assertIn("its resume failed: rex-agents refused it, and cos could not verify the pane it resumed in", text)
        self.assertNotIn("block:101", text, "the block it left is named as no pane the lead runs in")
        self.assertNotIn("moved", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)

    def test_a_refused_resume_beside_a_lagging_listing_of_the_pane_it_left_and_a_worker_sharing_its_label_fails(self):
        c = self.lead(1)
        old = dict(c.pane)
        other = Claude(self, 777, 77, self.work, "lead-1", transcript=None)  # another worker with its label and owner
        self.claudes.append(other)
        listed = effects.live_workers

        def lagging(env=None, timeout=None):  # the listing names the pane it left once Rex closed it
            return listed(env=env, timeout=timeout) + ([old] if c.state == "gone" else [])
        os.environ["STUB_FAIL"] = "resume --name lead-1"  # rex-agents refuses its resume
        with mock.patch.object(effects, "live_workers", lagging):
            code, out = self.run_main()
        del os.environ["STUB_FAIL"]
        self.assertEqual(code, 1)
        (text,) = self.popups
        self.assertIn("its resume failed", text)
        self.assertIn("By hand: env -u CLAUDE_CONFIG_DIR", text)
        self.assertIn("rex-agents resume --name lead-1", text)
        self.assertEqual(self.state_file()["pending"][c.sid]["pane"], None)
        self.assertEqual(other.keys, [])

    def test_a_worker_that_only_shares_a_lead_s_label_and_owner_is_never_taken_for_the_pane_it_resumed_in(self):
        self.listed_late = True  # rex-agents lists each resumed pane only once the test says so
        self.lead(1), self.lead(2)
        twins = []
        (self.config(self.work) / "projects" / SLUG).mkdir(parents=True)
        for n, name in ((91, "lead-1"), (92, "lead-2")):  # an unrelated worker with that label and owner, idle on
            twin = Claude(self, 900 + n, n, self.work, name, transcript=None)  # the next account with a conversation
            twin.resume(sid(n))  # of its own that was there before the move
            self.claudes.append(twin)
            twins.append(twin)
        unread = self.config(self.work) / "sessions" / f"{twins[0].pid}.json"
        unread.unlink()  # lead-1's twin's registry cannot be read on the first pass
        _, first = self.run_main("--auto")
        twins[0].set("idle")
        _, second = self.run_main("--auto")
        for out in (first, second):
            self.assertNotIn("moved", out)
            self.assertNotIn("left alone", out)
            for name in ("lead-1", "lead-2"):
                self.assertIn(f"{name}: waits: cos has found no pane where Claude Code on ~/.claude-work runs it yet",
                              out)
        self.assertEqual((self.calls("ledger"), [t.keys for t in twins]), ([], [[], []]), "no account=, no key")
        self.assertEqual({sid: p["pane"] for sid, p in self.state_file()["pending"].items()},
                         {sid(1): None, sid(2): None})
        for name in ("lead-1", "lead-2"):  # rex-agents lists the pane it resumed in
            self.now_on(name).listed = True
        _, out = self.run_main("--auto")
        for name in ("lead-1", "lead-2"):
            self.assertIn(f"{name}: moved from default to ~/.claude-work", out)
        self.assertEqual([x["argv"][2] for x in self.calls("ledger") if x["argv"][1] == "set"], ["t1", "t2"])

    def test_cos_takes_no_step_on_a_pending_entry_an_earlier_cos_wrote_until_the_day_s_pop_up_lets_it_go(self):
        self.listed_late = True
        c, _ = self.lead(1), self.lead(2)
        self.run_main("--auto")
        self.edit_pending(lambda pending: pending[c.sid].pop("old"))  # written before cos recorded the pane it left
        saved = self.state_file()["pending"][c.sid]
        for name in ("lead-1", "lead-2"):
            self.now_on(name).listed = True
        _, first = self.run_main("--auto")
        _, second = self.run_main("--auto")
        self.assertIn("lead-2: moved from default to ~/.claude-work", first)
        self.assertNotIn("lead-1: moved", first + second)
        self.assertEqual([x["argv"][2] for x in self.calls("ledger") if x["argv"][1] == "set"], ["t2"], "none for t1")
        self.assertEqual((self.now_on("lead-1").keys, self.state_file()["pending"]), ([], {c.sid: saved}))
        for out in (first, second):
            self.assertEqual(out.count("lead-1: its pending entry is from an earlier cos, so cos takes no step"), 1)
        self.t += failover.PENDING_S + 1
        self.run_main("--auto")
        (text,) = self.popups
        self.assertIn("lead-1 in cos-x still waits on ~/.claude-work", text)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_pid_reused_after_exit_reads_as_exited(self):
        c = self.lead(1, pid=os.getpid())  # a pid that is alive throughout
        self.reused[c.pid] = "a later start"
        _, out = self.run_main("--auto")
        self.assertEqual(self.popups, [])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)

    def test_a_lead_whose_process_ps_cannot_read_gets_no_key(self):
        c = self.lead(1)
        with mock.patch.object(identities, "lstart", lambda pid: None):
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.calls("rex-agents")), ([], []))
        self.assertIn("lead-1: waits: ps cannot read its process", out)

    def test_dry_run_reads_the_record_and_writes_nothing(self):
        c = self.lead(1)
        path = self.state / ".sessions" / "failover.json"
        path.parent.mkdir(parents=True)
        for recs, want in (({"moved": {c.sid: [CAP, RESET]}}, ""), ({"caps": {self.work: RESET}}, "would pop up")):
            path.write_text(json.dumps(recs))
            _, out = self.run_main("--dry-run")
            self.assertNotIn("would move", out, recs)
            self.assertIn(want, out)
            self.assertEqual(json.loads(path.read_text()), recs)
            self.assertEqual(os.listdir(path.parent), ["failover.json"], "no lock either")
        self.assertEqual(c.keys, [])

    def test_dry_run_prints_and_changes_nothing(self):
        c = self.lead(1)
        code, out = self.run_main("--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("lead-1: would move from default to ~/.claude-work", out)
        self.assertEqual((c.keys, self.calls("rex-agents"), self.state_file()), ([], [], None))

    def test_bad_usage(self):
        for argv in (["--auto", "--dry-run"], ["--bogus"], ["x"]):
            with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()) as err:
                self.assertEqual(failover.main(argv), 2, argv)
            self.assertIn("usage: cos failover", err.getvalue())


class Chiefs(World):
    def line(self, c, to, text):
        config = ["-u", "CLAUDE_CONFIG_DIR"] if to == "default" else [f"CLAUDE_CONFIG_DIR={to}"]
        return f"cd {shlex.quote(str(self.tmp / 'repo'))} && " + shlex.join(
            ["env", *config, f"COS_CHIEF_PROMPT={text}", f"LEDGER_DIR={self.ledger}", "cos", "chief", "--resume",
             c.sid])

    def prompt(self, line):
        """The text the reopen line gives the chief as its first prompt, in COS_CHIEF_PROMPT."""
        return next(a.split("=", 1)[1] for a in shlex.split(line) if a.startswith("COS_CHIEF_PROMPT="))

    def test_a_capped_chief_stops_by_sigterm_and_comes_back_on_the_next_account_in_a_rex_session_of_its_own(self):
        c = self.chief()
        code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        self.assertEqual(c.keys, [("signal", "SIGTERM")], "SIGTERM, and no key")
        (args,) = self.launched
        text = self.prompt(args[-1])
        self.assertEqual(args, ("new", "cos-x", "--interactive", "--keep-open", "-c", str(self.tmp / "repo"), "--json",
                                "--", "env", "COS_CHIEF_REVIVE=1", "zsh", "-c", self.line(c, self.work, text)))
        self.assertIn("usage cap", text)
        new = self.now_on("chief")
        self.assertEqual((new.keys, new.account, c.shell), ([], self.work, ""), "nothing typed anywhere")
        self.assertTrue((Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl").exists())
        self.assertEqual((self.calls("rex-agents"), self.popups), ([], []))
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)

    def test_a_chief_that_comes_back_on_a_usage_menu_on_add_funds_gets_no_key(self):
        self.on_resume = "usage-cap-dialog"
        self.chief()
        back = self.back

        def on_funds(account):  # its new pane's foreground opens on the usage menu, its cursor on Add funds
            new = back(account)
            new.cursor = 2
            return new
        self.back = on_funds
        _, out = self.run_main("--auto")
        new = self.now_on("chief")
        self.assertEqual((new.keys, new.picked, new.dialog), ([], [], "usage-cap-dialog"))
        self.assertIn("cos-x chief: waits: its pane shows its usage-cap dialog", out)
        self.assertNotIn("moved", out)

    def test_a_chief_keeps_its_own_flags_on_the_next_account_but_not_the_ones_naming_its_conversation(self):
        settings = '{"model": "opus", "env": {"A": "b c"}}'
        c = self.chief(args=["--session-id", "s-1", "--model", "opus", "--settings", settings, "--resume", "--continue",
                             "--permission-mode", "plan"])
        self.run_main("--auto")
        (args,) = self.launched
        argv = shlex.split(args[-1].split(" && ", 1)[1])
        self.assertEqual(argv[argv.index("chief") + 1:], ["--model", "opus", "--settings", settings,
                                                            "--permission-mode", "plan", "--resume", c.sid])

    def test_a_chief_on_its_usage_cap_dialog_gets_esc_alone_then_moves_once_idle_again(self):
        c = self.chief()
        c.dialog = "usage-cap-dialog"
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked, c.dialog), ([("key", "escape")], [], None))
        self.assertIn("cos-x chief: waits: answered its usage-cap dialog with Esc (stop and wait)", out)
        self.t += restart.IDLE_S
        _, out = self.run_main("--auto")
        self.assertEqual((c.keys[1:], len(self.launched)), ([("signal", "SIGTERM")], 1))
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)

    def test_a_chief_whose_footer_is_its_status_line_and_its_mode_moves(self):
        self.chief()
        back = self.back

        def footer(account):  # its footer: a status line, then the mode, each indented as Claude Code draws them
            new = back(account)
            real = new.screen
            new.screen = lambda: real().replace("  ⚠ Usage limit reached · limit resets 2:34pm\n    Continuing "
                                                "automatically at 2:34pm · Esc to cancel", "  Haiku 5.5 (low) cos "
                                                "[feat/x] 5306168  personal\n  -- INSERT -- ⏵⏵ bypass permissions on")
            self.assertIn(f"{RULE}\n  Haiku 5.5", new.screen())
            return new
        self.back = footer
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)

    def test_a_chief_whose_footer_holds_a_numbered_status_line_moves(self):
        self.chief()
        back = self.back

        def footer(account):  # a status line that starts with a number, as a count of queued reviews might
            new = back(account)
            real = new.screen
            new.screen = lambda: real().replace("  ⚠ Usage limit reached · limit resets 2:34pm\n",
                                                "  1. Review queue · idle\n")
            self.assertIn(f"{RULE}\n  1. Review queue · idle", new.screen())
            return new
        self.back = footer
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)

    def test_a_chief_whose_pane_has_another_process_in_front_than_the_one_chief_json_records_is_not_moved(self):
        self.chief()
        back = self.back

        def recorded_behind(account):  # chief.json records a live pid 1149 in the new pane, whose foreground is 1109
            new = back(account)
            rec = json.loads((self.ledger / "chief.json").read_text())
            (self.ledger / "chief.json").write_text(json.dumps(dict(rec, procs=[dict(rec["procs"][0], pid=1149)])))
            self.reused[1149] = "s"
            reg = {"pid": 1149, "sessionId": new.sid, "status": "idle"}  # Claude Code registers it with the chief's
            (self.config(account) / "sessions" / "1149.json").write_text(json.dumps(reg))
            return new
        self.back = recorded_behind
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"cos-x chief: left alone: its pane runs another Claude Code (pid {self.now_on('chief').pid}) "
                      "than the one cos resumed", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_reopened_chief_is_read_only_once_its_process_registers_the_conversation_moved(self):
        c = self.chief()
        back = self.back

        def elsewhere(account):  # the process chief.json records registers another conversation from the first read
            new = back(account)
            new.registered = sid(77)
            new.set("idle")
            return new
        self.back = elsewhere
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIsNone(self.state_file()["pending"][c.sid]["pane"], "its pane is not read")
        new = self.now_on("chief")
        new.registered = None  # it registers the conversation moved
        new.set("idle")
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_chief_whose_footer_holds_a_cursorless_usage_menu_or_a_menu_footer_is_not_moved(self):
        self.chief()
        back, footer = self.back, [MENU]

        def below(account):  # what its new Claude Code draws below its composer, its registry idle
            new = back(account)
            real = new.screen
            new.screen = lambda: real().replace("  ⚠ Usage limit reached · limit resets 2:34pm\n", footer[0])
            return new
        self.back = below
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn("cos-x chief: waits: its pane shows neither its prompt nor a dialog cos knows", out)
        footer[0] = "  1. Review queue · idle\n  Enter to confirm · Esc to cancel\n"  # a menu's footer
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn("cos-x chief: waits: its pane shows neither its prompt nor a dialog cos knows", out)

    def test_a_chief_with_a_draft_in_its_prompt_gets_no_signal_and_no_rex_session_and_one_pop_up(self):
        c = self.chief()
        c.composer = "a reply half written"
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits: its prompt holds text, which its SIGTERM would lose", out)
        self.assertEqual((c.keys, self.launched, len(self.popups)), ([], [], 1))
        self.assertIn(f"in its pane {c.pane['block']}", self.popups[0])
        c.composer = ""
        self.run_main("--auto")
        self.assertEqual((c.keys, len(self.launched)), ([("signal", "SIGTERM")], 1))

    def test_a_chief_whose_pane_has_another_program_in_front_gets_no_key_on_its_usage_cap_dialog(self):
        c = self.chief()
        c.dialog = "usage-cap-dialog"
        with mock.patch.object(restart, "front", lambda p: (True, 999)):
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, c.picked), ([], []))
        self.assertIn(f"cos-x chief: waits: its pane's foreground is not its Claude Code (pid {c.pid}); no key", out)

    def test_a_chief_whose_process_resumes_another_conversation_while_its_move_is_saved_gets_no_signal(self):
        c = self.chief()
        real = revive.os.replace

        def replace(src, dst):  # a /resume in its pane once cos checked it: its process registers another conversation
            real(src, dst)
            if Path(dst).name == "failover.json" and c.sid in json.loads(Path(dst).read_text())["moved"]:
                c.registered = sid(77)
                c.set("idle")
        with mock.patch.object(revive.os, "replace", replace):
            _, out = self.run_main("--auto")
        self.assertEqual((c.keys, self.launched, self.state_file()["moved"]), ([], [], {}))
        self.assertIn(f"cos-x chief: waits: no SIGTERM went: its Claude Code (pid {c.pid}) runs another conversation "
                      f"now, {sid(77)}, not {c.sid}", out)

    def test_a_chief_conversation_whose_other_pane_is_not_capped_still_moves_nowhere(self):
        a = self.chief()
        # The same conversation, joined in a second pane on ~/.claude-work, its transcript there not capped.
        b = Claude(self, 110, 9, self.work, "chief", kind="chief", transcript="rate")
        self.claudes.append(b)
        rec = json.loads((self.ledger / "chief.json").read_text())
        rec["procs"].append(dict(rec["procs"][0], pid=110, pane=b.pane["block"], config=self.work))
        (self.ledger / "chief.json").write_text(json.dumps(rec))
        before = sha(b.log)
        _, out = self.run_main("--auto")
        self.assertEqual((a.keys, b.keys, self.launched, sha(b.log)), ([], [], [], before))
        self.assertIn("cos-x chief: waits: its conversation runs in 2 panes (block:109, block:110)", out)

    def test_a_chief_whose_other_pane_closed_on_its_pop_up_keeps_the_turns_only_that_pane_had(self):
        a = self.chief()
        b = Claude(self, 110, 9, self.work, "chief", kind="chief", transcript=None)  # joined on ~/.claude-work
        self.claudes.append(b)
        b.log.parent.mkdir(parents=True)
        b.log.write_bytes(a.log.read_bytes() + json.dumps({"type": "assistant", "message": {
            "role": "assistant", "content": [{"type": "text", "text": "a turn only this pane had"}]}}).encode() + b"\n")
        rec = json.loads((self.ledger / "chief.json").read_text())
        rec["procs"].append(dict(rec["procs"][0], pid=110, pane=b.pane["block"], config=self.work))
        (self.ledger / "chief.json").write_text(json.dumps(rec))
        before = sha(b.log)
        self.run_main("--auto")
        self.assertEqual(len(self.popups), 1, "the pop-up naming its two panes")
        b.state = "gone"  # the human closes that pane, as the pop-up asks
        _, out = self.run_main("--auto")
        self.assertEqual((a.keys, self.launched, sha(b.log)), ([], [], before))
        self.assertIn(f"cos-x chief: waits: {b.log} holds what {a.log} does not", out)
        self.assertIn(f"{b.log} holds what {a.log} does not, so cos moves it nowhere", self.popups[1])

    def test_a_chief_found_through_its_ledger_and_a_link_to_it_runs_in_one_pane_and_moves(self):
        self.chief()
        (self.state / "cos-x-link").symlink_to(self.ledger)
        with mock.patch.object(effects, "ledgers", lambda: (str(self.state), [str(self.ledger),
                                                                              str(self.state / "cos-x-link")])):
            _, out = self.run_main("--auto")
        self.assertNotIn("panes", out)
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)

    def test_a_chief_conversation_in_two_panes_moves_nowhere_and_pops_up_once(self):
        a = self.chief()
        b = Claude(self, 110, 9, "default", "chief", kind="chief", transcript=None)  # joined to the same conversation
        self.claudes.append(b)
        rec = json.loads((self.ledger / "chief.json").read_text())
        rec["procs"].append(dict(rec["procs"][0], pid=110, pane=b.pane["block"]))
        (self.ledger / "chief.json").write_text(json.dumps(rec))
        _, out = self.run_main("--auto")
        self.assertEqual((a.keys, b.keys, self.launched), ([], [], []))
        self.assertIn("cos-x chief: waits: its conversation runs in 2 panes (block:109, block:110)", out)
        (text,) = self.popups
        self.assertIn("runs in 2 panes (block:109, block:110), so cos moves it nowhere", text)
        self.run_main("--auto")
        self.assertEqual((len(self.popups), a.keys, b.keys), (1, [], []))

    def test_a_chief_on_remote_control_moves_and_nothing_pops_up(self):
        c = self.chief()
        c.rc = True  # it comes back by itself after --resume, on the same link
        c.set("idle")
        self.run_main("--auto")
        self.run_main("--auto")
        self.assertEqual((len(self.launched), self.popups), (1, []))

    def test_a_chief_that_does_not_come_back_pops_up_the_line_to_resume_it_and_stays_pending(self):
        c = self.chief()
        self.records = False  # its Rex session opens, and cos chief in it brings nothing back
        code, out = self.run_main()
        self.assertEqual(code, 1, out)
        (text,) = self.popups
        self.assertIn(f"cos chief did not bring it back in {restart.START_S} s. By hand: cd ", text)
        self.assertIn(f"cos chief --resume {c.sid}", text)
        self.assertIn("cos-x chief: failed: cos chief did not bring it back in 30 s; it stays pending", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])

    def test_a_chief_whose_rex_session_does_not_open_pops_up_the_exact_line_and_stays_pending(self):
        c = self.chief()
        self.refuses = "rex new failed: connection refused"
        code, out = self.run_main()
        self.assertEqual(code, 1, out)
        (text,) = self.popups
        self.assertIn("Rex did not open a session for it (rex new failed: connection refused). By hand: cd ", text)
        self.assertIn(f"CLAUDE_CONFIG_DIR={self.work}", text)
        self.assertIn(f"cos chief --resume {c.sid}", text)
        self.assertIn("cos-x chief: failed: Rex did not open a session for it", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])

    def test_a_chief_whose_transcript_copy_fails_pops_up_the_line_to_reopen_it_and_opens_nothing(self):
        c = self.chief()
        with mock.patch.object(shutil, "copyfile", mock.Mock(side_effect=OSError(28, "No space left on device"))):
            code, out = self.run_main()
        self.assertEqual(code, 1, out)
        self.assertEqual((self.launched, c.state), ([], "shell"))
        (text,) = self.popups
        self.assertIn("No space left on device", text)
        self.assertIn(f"By hand: cd {shlex.quote(str(self.tmp / 'repo'))} && ", text)
        self.assertIn(f"cos chief --resume {c.sid}", text)
        self.assertIn("cos-x chief: failed: copying its transcript there failed", out)
        # Marked as a clean exit marks it, as /exit left it: cos revive --auto does not reopen it on the capped account.
        self.assertEqual(revive.end_mark(f"claude-code:{c.sid}").read_text(), "failover")

    def test_a_chief_another_pass_is_reopening_waits_with_no_signal_and_moves_on_the_next_pass(self):
        c = self.chief()
        with open(self.ledger / "chief.reopen.lock", "a") as held:  # cos restart-stale reopening it
            fcntl.flock(held, fcntl.LOCK_EX)
            _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits: another pass is reopening it", out)
        self.assertEqual((c.keys, self.popups, self.state_file()["moved"]), ([], [], {}))
        self.assertFalse(revive.end_mark(f"claude-code:{c.sid}").exists(), "no signal, no end mark")
        self.run_main("--auto")
        self.assertEqual(len(self.launched), 1)

    def test_a_chief_moving_to_the_default_account_drops_claude_config_dir(self):
        c = self.chief(account=self.work)
        self.run_main("--auto")
        (args,) = self.launched
        self.assertEqual(args[-1], self.line(c, "default", self.prompt(args[-1])))

    def test_a_chief_with_no_cwd_recorded_reopens_in_home(self):
        self.chief()
        rec = json.loads((self.ledger / "chief.json").read_text())
        del rec["cwd"]
        (self.ledger / "chief.json").write_text(json.dumps(rec))
        self.run_main("--auto")
        (args,) = self.launched
        self.assertEqual(args[5], str(self.home))
        self.assertTrue(args[-1].startswith(f"cd {shlex.quote(str(self.home))} && "), args[-1])


class Copy(World):
    """A session that comes back on its new account to Claude Code's account-copy dialog: one ask per ledger to the
    human, the keys their decision gives, and the hold a wait leaves for cos revive."""

    def setUp(self):
        super().setUp()
        self.on_resume = "copy-dialog"

    def decide(self, verdict, reason, n=41):
        """The human's decision on ask #n, as ledger decide writes it: the decision, then its answer."""
        with (self.ledger / "events.jsonl").open("a") as f:
            for e in ({"seq": 50, "kind": "decision", "by": "human", "n": n, "verdict": verdict, "reason": reason},
                      {"seq": 51, "kind": "answer", "item": n, "text": f"{verdict}: {reason}"}):
                f.write(json.dumps(e) + "\n")

    def copy(self, name="lead-1"):
        """The human copies name in its pane: the Copy row, then Continue on its confirmation."""
        self.now_on(name).by_hand("Copy to", "Continue")

    def ledger_calls(self):
        return [c["argv"] for c in self.calls("ledger")]

    def test_a_lead_on_the_copy_dialog_waits_on_one_ask_and_moves_once_the_human_copies_it(self):
        c = self.lead(1)
        _, out = self.run_main("--auto")
        new = self.now_on("lead-1")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        self.assertNotIn("moved", out)
        (ask,) = self.ledger_calls()
        covers = f"{c.sid} default {self.work} {CAP}"  # its id, its accounts and the cap it moved for
        key = "failover-copy:" + hashlib.sha256(covers.encode()).hexdigest()[:16]
        self.assertEqual(ask[:3] + ask[4:], ["ledger", "ask", "-", "--to", "human", "--as", "failover", "--json",
                                             "--key", key, "--option", failover.OPTIONS[0], "--option",
                                             failover.OPTIONS[1]])
        self.assertIn("lead-1 (task t1), from default, capped until ", ask[3])
        self.assertIn("to ~/.claude-work. Copying a session there shares", ask[3])
        self.assertIn("including the files Claude read", ask[3])
        self.assertIn("cos copies nothing: on copy, it pops you up with each one's pane and the keys to press there",
                      ask[3])
        self.assertNotIn("moved", ask[3] + self.popups[0])
        self.assertEqual((new.keys, new.picked, self.state_file()["pending"][c.sid]["n"]), ([], [], 41))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        self.assertEqual((new.keys, len(self.ledger_calls())), ([], 1), "no decision: no key, and no second ask")
        self.decide("approve", "copy")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: the human chose to copy it (ask #41)", out)
        self.assertEqual(new.keys, [], "cos presses no key for a copy")
        self.copy()
        _, out = self.run_main("--auto")
        self.assertEqual(new.keys, [])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        ledger = self.ledger_calls()[1:]
        self.assertEqual(ledger[0], ["ledger", "set", "t1", "--as", "failover", "--if", "lead=lead-1", "--if",
                                     f"owner={CHIEF}", f"account={self.work}"])
        self.assertEqual(ledger[1][:5], ["ledger", "say", "t1", "--as", "failover"])
        self.assertEqual(len(ledger), 2, "ledger decide answered the ask with the decision")
        self.assertEqual(self.state_file()["pending"], {})
        self.assertEqual(len(self.popups), 2, "the asker's, then the one to copy it")
        # The copy runs as a new conversation whose transcript still ends with the cap it left: no cap here.
        self.assertNotEqual(new.sid, c.sid)
        self.run_main("--auto")
        self.assertEqual((self.state_file()["caps"], len(self.calls("rex-agents"))), ({"default": RESET}, 1))

    def test_on_copy_the_human_is_popped_up_once_with_its_pane_and_keys_and_it_moves_on_their_copy(self):
        self.lead(1)
        self.tasks[0]["fields"]["pr"] = "https://github.com/o/r/pull/7"
        self.run_main("--auto")
        new = self.now_on("lead-1")
        popped = len(self.popups)  # the asker's
        self.decide("approve", "copy")
        _, out = self.run_main("--auto")
        (text,) = self.popups[popped:]
        self.assertIn("lead-1 (task t1, https://github.com/o/r/pull/7)", text)
        self.assertIn(f"its pane {new.pane['block']}", text)
        self.assertIn('pick "Copy to ... and continue", then "Continue"', text)
        self.assertIn("lead-1: waits: the human chose to copy it (ask #41); cos presses no key for a copy", out)
        self.assertNotIn("moved", out)
        new.by_hand("Copy to")  # the human opens its confirmation
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits for the human to copy it in its pane (ask #41)", out)
        self.assertNotIn("moved", out)
        new.by_hand("Continue")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual((new.keys, len(self.popups)), ([], popped + 1), "no key, and one pop-up")

    def test_a_copy_pop_up_that_fails_is_tried_again_on_the_next_pass(self):
        self.lead(1)
        self.run_main("--auto")
        self.decide("approve", "copy")
        with mock.patch.object(failover, "popup", lambda text: False):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: the human chose to copy it (ask #41), and the pop-up telling them to copy it in "
                      "its pane failed; the next pass tries again", out)
        popped = len(self.popups)
        self.run_main("--auto")
        self.run_main("--auto")
        self.assertEqual(len(self.popups), popped + 1)

    def test_the_copy_pop_up_waits_for_the_copy_dialog_of_the_conversation_asked_about(self):
        c = self.lead(1)
        self.run_main("--auto")
        new, popped = self.now_on("lead-1"), len(self.popups)
        self.decide("approve", "copy")
        new.dialog = "usage-cap-dialog"  # a usage-cap menu over its copy dialog
        _, out = self.run_main("--auto")
        self.assertEqual((len(self.popups), self.state_file()["pending"][c.sid]["told"]), (popped, False))
        self.assertIn("lead-1: waits: its pane shows its usage-cap dialog", out)
        new.resume(sid(77))  # its process resumes another conversation, which opens its own copy dialog
        new.show("copy-dialog")
        _, out = self.run_main("--auto")
        self.assertEqual(len(self.popups), popped, "no pop-up to copy another conversation")
        self.assertIn(f"lead-1: waits: the human chose to copy it (ask #41), but Claude Code on ~/.claude-work "
                      f"registers its process as {sid(77)}, not {c.sid}, the conversation moved, so cos pops up no one "
                      "yet", out)
        new.resume(c.sid)  # the conversation asked about, back on its copy dialog
        new.show("copy-dialog")
        self.run_main("--auto")
        self.run_main("--auto")
        (text,) = self.popups[popped:]
        self.assertIn("you chose to copy lead-1 (task t1)", text)

    def test_a_usage_cap_menu_drawn_while_cos_reads_the_decision_gets_no_copy_pop_up(self):
        c = self.lead(1)
        self.run_main("--auto")
        new, popped = self.now_on("lead-1"), len(self.popups)
        self.decide("approve", "copy")
        real = failover.decided

        def decided(ledger, n):  # a usage-cap menu over its copy dialog once cos read its screen
            new.dialog = "usage-cap-dialog"
            return real(ledger, n)
        with mock.patch.object(failover, "decided", decided):
            _, out = self.run_main("--auto")
        self.assertEqual((len(self.popups), self.state_file()["pending"][c.sid]["told"]), (popped, False))
        self.assertIn("lead-1: waits: the human chose to copy it (ask #41), but its pane no longer shows its copy dialog, "
                      "so cos pops up no one yet", out)

    def test_the_copy_pop_up_and_its_expectation_wait_for_its_process_and_its_copy_dialog_read_together(self):
        c = self.lead(1)
        self.run_main("--auto")
        new, popped = self.now_on("lead-1"), len(self.popups)
        self.decide("approve", "copy")
        state = self.state_file()
        state["pending"][c.sid]["expect"] = False  # as a branch pin consumes it
        (self.state / ".sessions" / "failover.json").write_text(json.dumps(state))
        real_entry, reads = failover.entry, []

        def entry(p):  # its first registry read fails; by the second its pane shows a usage-cap menu instead
            reads.append(p["pid"])
            if len(reads) == 2:
                new.dialog = "usage-cap-dialog"
            return {} if len(reads) == 1 else real_entry(p)
        with mock.patch.object(failover, "entry", entry):
            _, out = self.run_main("--auto")
        self.assertEqual((len(self.popups), self.state_file()["pending"][c.sid]["expect"]), (popped, False),
                         "no pop-up, and no copy expected")
        self.assertIn("lead-1: waits: the human chose to copy it (ask #41), but its pane no longer shows its copy dialog",
                      out)
        new.show("copy-dialog")
        real, switched = revive.os.replace, []

        def replace(src, dst):  # another process takes its pane, on a copy dialog of its own, while cos saves
            real(src, dst)
            pending = json.loads(Path(dst).read_text()).get("pending", {}) if Path(dst).name == "failover.json" else {}
            if not switched and pending.get(c.sid, {}).get("expect"):
                switched.append(new.pid)
                new.pid += 1
                new.set(new.status)
        with mock.patch.object(revive.os, "replace", replace):
            _, out = self.run_main("--auto")
        self.assertEqual((len(switched), len(self.popups), self.state_file()["pending"][c.sid]["told"]),
                         (1, popped, False), "no pop-up for another process's copy dialog")
        self.assertIn("lead-1: waits: the human chose to copy it (ask #41), but its pane may run another process than "
                      "the one the human was asked about", out)

    def test_the_copy_pop_up_names_the_pr_the_ask_named(self):
        self.lead(1)
        self.tasks[0]["fields"]["pr"] = "https://github.com/o/r/pull/7"
        self.run_main("--auto")
        self.tasks[0]["fields"]["pr"] = "https://github.com/o/r/pull/8"  # the task's PR, read again, is another now
        popped = len(self.popups)
        self.decide("approve", "copy")
        self.run_main("--auto")
        (text,) = self.popups[popped:]
        self.assertIn("lead-1 (task t1, https://github.com/o/r/pull/7)", text)

    @contextmanager
    def keyed(self, new):
        """new's pane read and keyed: each read joins read as the name of the capture it is (PROBES), None for a screen
        no capture holds, and each key joins seen with the name of the read before it."""
        names = {(FIX / f"{name}.probe-2.1.337.txt").read_text(): name for name in PROBES}
        seen, read = [], []

        def vt(pane):
            text = new.screen()
            read.append(names.get(text))
            return text

        def key(pane, name):
            seen.append((read[-1], name))
            new.key(name)
        with mock.patch.object(restart, "vt", vt), mock.patch.object(restart, "rex_key", key):
            yield seen, read

    def test_the_pane_model_draws_each_screen_claude_code_drew(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        probe = {name: (FIX / f"{name}.probe-2.1.337.txt").read_text() for name in PROBES}
        self.assertEqual(new.screen(), probe["copy-dialog"])
        new.cursor = 2
        self.assertEqual(new.screen(), probe["copy-dialog-on-copy"])
        new.choose()
        self.assertEqual(new.screen(), probe["copy-confirm-unarmed"], "just opened: no cursor row")
        self.t += self.arm_s
        self.assertEqual(new.screen(), probe["copy-confirm"], "armed on Go Back")
        new.choose()
        self.assertEqual(new.screen(), probe["copy-dialog"], "Go Back: the capture after it is copy-dialog's, byte for "
                                                             "byte")

    def test_the_pane_model_takes_keys_as_claude_code_did(self):
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        probe = {name: (FIX / f"{name}.probe-2.1.337.txt").read_text() for name in PROBES}
        new.cursor = 2
        new.send("1")  # it numbers no row: the cursor back on Exit Claude Code, nothing confirmed
        self.assertEqual(new.screen(), probe["copy-dialog"])
        new.by_hand("Copy to")
        new.key("escape")  # unarmed: back to the copy dialog
        self.assertEqual(new.screen(), probe["copy-dialog"])
        new.by_hand("Copy to")
        self.t += self.arm_s
        new.key("up")
        new.send("x")  # from Continue back to Go Back
        self.assertEqual(new.screen(), probe["copy-confirm"])
        new.key("escape")  # armed: back to the copy dialog
        self.assertEqual(new.screen(), probe["copy-dialog"])
        new.cursor = 2
        new.key("escape")  # from its Copy row: Claude Code exits, copying nothing
        self.assertEqual((new.state, new.sid), ("gone", c.sid))
        self.assertEqual(new.picked, ["Copy to juan@corgea.com and continue"] * 2, "the human's, by hand")
        self.assertEqual(sorted(p.name for p in (Path(self.work) / "projects" / SLUG).iterdir()), [f"{c.sid}.jsonl"])
        self.assertFalse((self.config(self.work) / "sessions" / f"{new.pid}.json").exists())

    def close(self, n=41):
        """Ask #n answered by someone other than the human, the driver here: an answer and no decision."""
        with (self.ledger / "events.jsonl").open("a") as f:
            answer = {"seq": 60 + n, "kind": "answer", "item": n, "text": "duplicate", "by": "driver"}
            f.write(json.dumps(answer) + "\n")

    def test_a_resume_whose_reply_is_lost_stays_pending_and_is_asked_about_once_its_pane_shows(self):
        c = self.lead(1)
        self.listed_late = True

        def lost(ledger, command, execute, owner=None, ignore=None):  # it launched, but rex-agents' reply timed out
            self.place(ledger, command, execute, owner, ignore)
            return False, "Command '[rex-agents resume ...]' timed out after 120 seconds"
        with mock.patch.object(leadpane, "run", lost):
            self.run_main("--auto")
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        self.now_on("lead-1").listed = True
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)

    def test_a_session_pending_on_its_move_is_not_moved_again_until_that_resolves(self):
        zed = self.home / ".claude-zed"  # a third account
        zed.mkdir()
        (zed / ".claude.json").write_text("{}")
        self.lag = True
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.by_hand("Copy to", "Continue")  # it runs under the id it was copied from
        with (Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl").open("a") as f:  # and hits a cap of its own
            fresh = json.loads((FIX / "cap.jsonl").read_text().splitlines()[0])
            f.write(json.dumps(dict(fresh, uuid="fresh-cap", sessionId=c.sid)) + "\n")
        _, out = self.run_main("--auto")
        self.assertEqual(len(self.calls("rex-agents")), 1, "no move to ~/.claude-zed while its move here is pending")
        self.assertEqual((new.keys, self.state_file()["pending"][c.sid]["to"]), ([], self.work))
        self.assertEqual(self.state_file()["caps"], {"default": RESET, self.work: RESET})

    def test_a_pass_that_dies_just_after_the_resume_leaves_the_lead_to_the_next_pass(self):
        c = self.lead(1)

        def dies(ledger, command, execute, owner=None, ignore=None):
            self.place(ledger, command, execute, owner, ignore)
            raise KeyboardInterrupt
        with mock.patch.object(leadpane, "run", dies), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        self.assertEqual(self.now_on("lead-1").keys, [])

    def test_a_chief_whose_dialog_shows_after_its_reopen_deadline_is_asked_about_on_a_later_pass(self):
        self.chief()
        self.records = False  # cos chief brings nothing back within the pass
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: failed: cos chief did not bring it back in 30 s; it stays pending", out)
        self.back(self.work)  # it came back late
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits on the human's copy decision (ask #41)", out)

    def test_a_chief_another_restart_records_on_the_account_it_left_meanwhile_is_never_read_as_the_one_reopened(self):
        old = self.chief()
        self.records = False  # cos chief brings nothing back within the pass
        self.run_main("--auto")
        there = Claude(self, 300, 9, "default", "chief", kind="chief", transcript=None)  # restarted by hand, say
        self.claudes.append(there)
        rec = json.loads((self.ledger / "chief.json").read_text())
        proc = {"pid": there.pid, "start": "s", "pane": there.pane["block"], "session": None, "config": None}
        (self.ledger / "chief.json").write_text(json.dumps(dict(rec, procs=[proc], pane=proc["pane"], config=None)))
        _, out = self.run_main("--auto")
        self.assertIsNone(self.state_file()["pending"][old.sid]["pane"], "its pane is not the one cos reopened")
        self.back(self.work)  # the chief cos reopened comes back late, on its copy dialog
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits on the human's copy decision (ask #41)", out)
        self.assertEqual(self.state_file()["pending"][old.sid]["pane"]["session"], "session:new")

    def joined(self, unseen):
        """cos chief brings back the chief cos reopened, on its copy dialog, and a second chief process joined in that
        Rex session runs its conversation idle there, chief.json recording both; unseen(the one reopened) hides it from
        one read."""
        back = self.back

        def join(account):
            new = back(account)
            unseen(new)
            other = Claude(self, new.pid + 1, int(new.sid[-12:]), account, "chief", kind="chief", transcript=None)
            other.pane["session"] = "session:new"
            self.claudes.append(other)
            rec = json.loads((self.ledger / "chief.json").read_text())
            proc = {"pid": other.pid, "start": "s", "pane": other.pane["block"], "session": None, "config": account}
            (self.ledger / "chief.json").write_text(json.dumps(dict(rec, procs=rec["procs"] + [proc])))
            return new
        self.back = join

    def test_a_chief_joined_in_the_rex_session_it_was_reopened_in_is_never_read_as_the_one_reopened(self):
        old = self.chief()
        self.joined(lambda new: (self.config(new.account) / "sessions" / f"{new.pid}.json").unlink())  # unregistered
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn("cos-x chief: failed: cos chief did not bring it back in 30 s; it stays pending", out)
        self.assertIsNone(self.state_file()["pending"][old.sid]["pane"], "neither pane is read as the one reopened")

    def test_a_chief_joined_beside_one_ps_cannot_read_in_its_rex_session_is_never_read_as_the_one_reopened(self):
        old = self.chief()
        self.joined(lambda new: setattr(new, "start", None))  # ps cannot read the one cos reopened
        _, out = self.run_main("--auto")
        _, again = self.run_main("--auto")
        self.assertNotIn("moved", out + again)
        self.assertIsNone(self.state_file()["pending"][old.sid]["pane"], "neither pane is read as the one reopened")

    def test_a_chief_joined_beside_one_ps_reads_running_that_chief_json_records_with_no_start_is_never_adopted(self):
        old = self.chief()

        def unseen(new):  # ps cannot read the one cos reopened yet, and cos chief recorded it with no start
            new.start = None
            rec = json.loads((self.ledger / "chief.json").read_text())
            rec["procs"][0]["start"] = ""
            (self.ledger / "chief.json").write_text(json.dumps(rec))
        self.joined(unseen)
        _, out = self.run_main("--auto")
        self.now_on("chief").start = "s"  # ps reads it running now
        _, again = self.run_main("--auto")
        self.assertNotIn("moved", out + again)
        self.assertEqual(self.ledger_calls(), [], "no ask filed")
        self.assertIsNone(self.state_file()["pending"][old.sid]["pane"], "neither pane is read as the one reopened")

    def test_a_process_chief_json_records_with_no_start_that_ps_reads_gone_holds_back_nothing_beside_the_one_reopened(
            self):
        old = self.chief()
        back = self.back

        def ended(account):  # chief.json also records, in that pane, an earlier process with no start that ended
            new = back(account)
            rec = json.loads((self.ledger / "chief.json").read_text())
            proc = {"pid": 4242, "start": "", "pane": new.pane["block"], "session": None, "config": account}
            (self.ledger / "chief.json").write_text(json.dumps(dict(rec, procs=[proc] + rec["procs"])))
            return new
        self.back = ended
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits on the human's copy decision (ask #41)", out)
        self.assertEqual([self.state_file()["pending"][old.sid][k] for k in ("pid", "start")], [1109, "s"])

    def test_an_incomplete_inspection_of_a_reopened_chief_s_rex_session_keeps_it_pending_and_the_pass_goes_on(self):
        self.lead(1)
        old = self.chief()
        rex = self.rex

        def incomplete(*args, **kwargs):  # Rex's inspection of the session it reopened the chief in lists no layers
            if args[:3] == ("session", "inspect", "session:new"):
                return {"session_id": "session:new", "windows": [{"layers": None}]}
            return rex(*args, **kwargs)
        with mock.patch.object(leadpane, "rex", incomplete):
            _, first = self.run_main("--auto")
            _, second = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", first)
        self.assertNotIn("cos-x chief: waits on", first + second)
        self.assertIsNone(self.state_file()["pending"][old.sid]["pane"])
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits on the human's copy decision (ask #42)", out)

    def test_a_partly_malformed_inspection_hiding_the_reopened_chief_never_gets_its_joined_chief_a_key(self):
        old = self.chief()
        back, rex, joins = self.back, self.rex, []

        def join(account):  # a second chief process joined there runs its conversation on its copy dialog too
            new = back(account)
            other = Claude(self, new.pid + 1, int(new.sid[-12:]), account, "chief", kind="chief", transcript=None)
            other.pane["session"] = "session:new"
            other.show("copy-dialog")
            self.claudes.append(other)
            joins.append(other)
            rec = json.loads((self.ledger / "chief.json").read_text())
            procs = [{"pid": 4242, "start": "", "pane": "block:4242", "session": None, "config": account}] + \
                rec["procs"] + [{"pid": other.pid, "start": "s", "pane": other.pane["block"], "session": None,
                                 "config": account}]  # first, a row with no start whose pid is gone
            (self.ledger / "chief.json").write_text(json.dumps(dict(rec, procs=procs)))
            return new
        self.back = join
        shapes = iter([{"layers": {}}, {"layers": ""}, {"layers": [{"blocks": {}}]}, {"layers": [{"blocks": ""}]},
                       {"layers": [{"blocks": [{"block_id": ""}]}]}, {"layers": [{"blocks": [{"block_id": None}]}]}])
        shape = next(shapes)

        def partial(*args, **kwargs):  # the join's window, then one whose shape hides the chief cos reopened
            if args[:3] == ("session", "inspect", "session:new"):
                return {"session_id": "session:new", "windows": [
                    {"layers": [{"blocks": [{"block_id": joins[0].pane["block"]}]}]}, shape]}
            return rex(*args, **kwargs)
        with mock.patch.object(leadpane, "rex", partial):
            self.run_main("--auto")
            self.decide("approve", "wait")
            for shape in [shape, *shapes]:
                with self.subTest(window=shape):
                    _, out = self.run_main("--auto")
                    self.assertNotIn(("key", "escape"), joins[0].keys)
                    self.assertNotEqual(joins[0].state, "gone")
                    self.assertIsNone(self.state_file()["pending"][old.sid]["pane"])
                    self.assertNotIn("moved", out)
        self.assertEqual(self.ledger_calls(), [], "no ask about either")

    def test_a_chief_recorded_outside_the_rex_session_it_was_reopened_in_holds_back_nothing_though_rex_fails_on_it(
            self):
        old = self.chief()
        back, rex = self.back, self.rex

        def outside(account):  # chief.json also records a live chief process whose block is in no pane of that session
            new = back(account)
            self.reused[777] = "s"
            rec = json.loads((self.ledger / "chief.json").read_text())
            proc = {"pid": 777, "start": "s", "pane": "block:777", "session": None, "config": account}
            (self.ledger / "chief.json").write_text(json.dumps(dict(rec, procs=rec["procs"] + [proc])))
            return new
        self.back = outside

        def failing(*args, **kwargs):  # Rex fails to read that block
            if args[:3] == ("session", "inspect", "block:777"):
                raise leadpane.Error("rex session inspect: connection reset")
            return rex(*args, **kwargs)
        with mock.patch.object(leadpane, "rex", failing):
            _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits on the human's copy decision (ask #41)", out)
        self.assertEqual(self.state_file()["pending"][old.sid]["pane"], {"session": "session:new",
                                                                        "block": "block:1109"})

    def test_an_ask_closed_by_anyone_but_the_human_sends_no_key_and_is_asked_once_more(self):
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        self.close(41)
        _, out = self.run_main("--auto")
        self.assertEqual((new.keys, new.picked), ([], []))
        self.assertIn("lead-1: waits: its ask #41 was closed with no decision of the human's, so cos asks once more",
                      out)
        self.assertIn("lead-1: waits on the human's copy decision (ask #42)", out)
        self.assertNotIn("held_until", str(self.ledger_calls()))
        self.close(42)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: its ask #42 was closed again with no decision of the human's, so cos asks no "
                      "more",
                      out)
        self.assertEqual(([c[1] for c in self.ledger_calls()], new.keys), (["ask", "ask"], []))
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])

    def test_a_composer_left_above_a_confirmation_cos_cannot_read_is_not_moved(self):
        self.on_resume = "copy-confirm"
        c = self.lead(1)
        resumed = self.resumed

        def drawn():  # the confirmation's heading wraps, below the composer an earlier screen left
            resumed()
            new = self.now_on("lead-1")
            new.heading, new.above = ["  Copy this session to", "  juan@corgea.com?"], [RULE, "❯\xa0", RULE]
        self.resumed = drawn
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn("lead-1: waits: its pane shows neither its prompt nor a dialog cos knows", out)
        self.assertEqual((list(self.state_file()["pending"]), self.ledger_calls()), ([c.sid], []))

    def test_a_session_first_seen_on_its_confirmation_is_asked_about_and_moved_once_continued(self):
        self.on_resume = "copy-confirm"
        self.lead(1)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        (ask,) = self.ledger_calls()
        self.assertIn("lead-1 (task t1), from default", ask[3])
        new = self.now_on("lead-1")
        new.by_hand("Continue")
        _, out = self.run_main("--auto")
        self.assertEqual(new.keys, [])
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)

    def test_a_wait_on_its_confirmation_gets_esc_there_then_esc_on_its_copy_dialog(self):
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.by_hand("Copy to")  # the human opens its confirmation
        self.decide("approve", "wait")
        with self.keyed(new) as (seen, read):
            _, out = self.run_main("--auto")
        self.assertEqual(seen, [("copy-confirm-unarmed", "escape"), ("copy-dialog", "escape")])
        self.assertEqual((new.picked, new.state), (["Copy to juan@corgea.com and continue"], "gone"))
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        self.assertIn(f"held_until={RESET}", self.ledger_calls()[-1])
        self.assertNotIn(c.sid, self.state_file()["pending"])

    def test_a_wait_behind_a_stale_frame_of_go_back_with_the_cursor_on_continue_sends_only_esc_and_never_copies(self):
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.by_hand("Copy to")
        self.t += self.arm_s
        frame = new.screen()  # armed on Go Back, the frame Rex gives until cos's first key
        new.cursor = 0  # the human moved it to Continue
        self.decide("approve", "wait")
        with mock.patch.object(restart, "vt", lambda p: new.screen() if new.keys else frame):
            _, out = self.run_main("--auto")
        self.assertEqual((new.picked, new.sid), (["Copy to juan@corgea.com and continue"], c.sid))
        self.assertEqual(sorted(p.name for p in (Path(self.work) / "projects" / SLUG).iterdir()), [f"{c.sid}.jsonl"])
        self.assertEqual(new.keys, [("key", "escape"), ("key", "escape")])
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)

    def test_a_hold_the_ledger_refuses_keeps_it_pending_and_the_next_pass_writes_it(self):
        c = self.lead(1)
        self.run_main("--auto")
        self.decide("approve", "wait")
        os.environ["STUB_FAIL"] = "held_until="
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: it closed on the human's choice to wait (ask #41), but ledger set failed", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        del os.environ["STUB_FAIL"]
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        holds = [x for x in self.ledger_calls() if f"held_until={RESET}" in x]
        self.assertEqual((len(holds), self.state_file()["pending"]), (2, {}))

    def test_an_account_write_the_ledger_refuses_says_no_move_and_the_next_pass_moves_it(self):
        c = self.lead(1)
        self.run_main("--auto")
        self.copy()
        os.environ["STUB_FAIL"] = "account="
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"lead-1: waits: it runs on ~/.claude-work, but ledger set account={self.work} failed", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        del os.environ["STUB_FAIL"]
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_failover_line_the_ledger_refuses_is_said_again_and_one_it_took_is_never_said_twice(self):
        self.lead(1)
        self.run_main("--auto")
        self.copy()
        os.environ["STUB_FAIL"] = "hit its usage cap"  # the ledger refuses the failover: line
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn("cos failover: ledger say on t1 in cos-x failed; the next pass tries again", out)
        self.assertEqual((self.state_file()["pending"], len(self.state_file()["notices"])), ({}, 1))
        run = effects.run

        def dies(*argv, **kwargs):  # the ledger takes the line, and the pass dies right after
            got = run(*argv, **kwargs)
            if argv[:2] == ("ledger", "say"):
                with (self.ledger / "events.jsonl").open("a") as f:
                    f.write(json.dumps({"seq": 90, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.t)),
                                        "actor": "failover", "kind": "say", "task": argv[2], "text": argv[5]}) + "\n")
                raise KeyboardInterrupt
            return got
        with mock.patch.object(effects, "run", dies), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")
        self.run_main("--auto")
        says = [x for x in self.ledger_calls() if x[1] == "say"]
        self.assertEqual(len(says), 2, "the one refused, then the one taken")
        self.assertTrue(says[0][5].startswith("failover: default hit its usage cap, resets "), says[0])
        self.assertEqual(self.state_file()["notices"], [])

    def test_a_move_whose_last_read_fails_twice_writes_its_failover_line_once_after_the_read_that_finds_it(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        self.copy()
        run, waits = effects.run, [2]

        def prompted(*argv, **kwargs):  # twice, a prompt opens in its pane while account= is written
            got = run(*argv, **kwargs)
            if waits[0] and any(str(a).startswith("account=") for a in argv):
                waits[0] -= 1
                new.set("waiting")
            return got
        with mock.patch.object(effects, "run", prompted):
            for _ in range(3):
                _, out = self.run_main("--auto")
                new.set("idle")  # the human answered it
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        writes = [x[1] if x[1] == "say" else "account" for x in self.ledger_calls()
                  if x[1] == "say" or any(a.startswith("account=") for a in x)]
        self.assertEqual(writes, ["account"] * 3 + ["say"])

    def test_an_answer_the_ledger_refuses_is_kept_and_sent_again_on_the_next_pass(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.by_hand("Copy to", "Continue")
        os.environ["STUB_FAIL"] = "answer"
        _, out = self.run_main("--auto")
        self.assertIn("cos failover: ledger answer 41 in cos-x failed; the next pass tries again", out)
        self.assertEqual([a["n"] for a in self.state_file()["answers"]], [41])
        del os.environ["STUB_FAIL"]
        self.run_main("--auto")
        self.assertEqual(([c[1] for c in self.ledger_calls()].count("answer"), self.state_file()["answers"]), (2, []))

    def test_a_pop_up_that_fails_is_tried_again_and_one_that_went_is_not(self):
        tries = []
        with mock.patch.object(failover, "popup", lambda text: (tries.append(text), len(tries) > 1)[1]):
            self.lead(1)
            for _ in range(3):
                self.run_main("--auto")
        self.assertEqual(len(tries), 2)
        self.assertTrue(all("(ask #41); its asker is down" in t for t in tries))

    def test_an_asker_that_goes_down_after_the_ask_pops_up_the_human_once(self):
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 777, "start": "a"}], "conv": "q",
                                                            "pane": None, "cwd": "/repo", "config": self.work}))
        start = ["a"]
        with mock.patch.object(failover.asker, "lstart", lambda pid, timeout=None: start[0]):
            self.lead(1)
            self.run_main("--auto")
            self.assertEqual(self.popups, [])
            start[0] = ""  # it exited
            self.run_main("--auto")
            self.run_main("--auto")
        (text,) = self.popups
        self.assertIn("(ask #41); its asker is down", text)

    def test_a_wait_with_the_cursor_on_copy_sends_esc_alone_and_holds_the_lead_until_its_accounts_reset(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.cursor = 2  # on Copy to ... and continue
        self.decide("approve", "wait")
        _, out = self.run_main("--auto")
        self.assertEqual((new.keys, new.picked, new.state), ([("key", "escape")], [], "gone"))
        self.assertIn("lead-1: closed: the human chose to wait (ask #41); cos revive resumes it on default at its "
                      "reset", out)
        self.assertNotIn("moved", out)
        self.assertEqual(self.ledger_calls()[1:], [["ledger", "set", "t1", "--as", "failover", "--if", "lead=lead-1",
                                                    "--if", f"owner={CHIEF}", f"held_until={RESET}",
                                                    "account=default"]])
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_wait_on_a_task_that_changed_hands_since_its_move_holds_nothing(self):
        self.lead(1)
        self.run_main("--auto")
        self.tasks[0]["lead"] = "lead-9"  # the chief gave the task to another lead meanwhile
        self.decide("approve", "wait")
        _, out = self.run_main("--auto")
        self.assertEqual(self.now_on("lead-1").keys, [("key", "escape")])
        self.assertIn("lead-1: closed: the human chose to wait (ask #41), but its task t1 changed hands since its "
                      "move, so cos holds nothing", out)
        self.assertEqual((self.ledger_calls()[1:], self.state_file()["pending"]), ([], {}))

    def test_two_leads_on_the_dialog_in_one_pass_share_one_ask_naming_both(self):
        self.lead(1)
        self.lead(2)
        self.tasks[1]["fields"]["pr"] = "https://github.com/o/r/pull/7"
        _, out = self.run_main("--auto")
        (ask,) = self.ledger_calls()
        self.assertIn("lead-1 (task t1), from default", ask[3])
        self.assertIn("lead-2 (task t2, https://github.com/o/r/pull/7), from default", ask[3])
        both = hashlib.sha256("\n".join(sorted(f"{sid(n)} default {self.work} {CAP}"
                                                for n in (1, 2))).encode())
        both = both.hexdigest()[:16]
        self.assertEqual(ask[ask.index("--key") + 1], f"failover-copy:{both}")
        for name in ("lead-1", "lead-2"):
            self.assertIn(f"{name}: waits on the human's copy decision (ask #41)", out)
        self.copy("lead-1")
        self.copy("lead-2")
        _, out = self.run_main("--auto")
        for name in ("lead-1", "lead-2"):
            self.assertIn(f"{name}: moved from default to ~/.claude-work", out)

    def test_dry_run_predicts_no_answer_to_an_ask_another_of_its_sessions_still_waits_on(self):
        self.lead(1)
        self.lead(2)
        self.run_main("--auto")  # one ask, #41, naming both
        self.now_on("lead-1").by_hand("Copy to", "Continue")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(([a["n"] for a in self.state_file()["answers"]], [x[1] for x in self.ledger_calls()]),
                         ([41], ["ask", "set", "say"]), "lead-2 still waits on it: no answer yet")
        _, out = self.run_main("--dry-run")
        self.assertIn("lead-2: waits on the human's copy decision (ask #41)", out)
        self.assertNotIn("would answer ask #41", out)

    def test_the_human_is_popped_up_about_the_ask_while_the_ledgers_asker_is_down(self):
        self.lead(1)
        self.run_main("--auto")
        (text,) = self.popups
        self.assertIn("in cos-x", text)
        self.assertIn("(ask #41); its asker is down", text)

    def test_an_asker_on_an_uncapped_account_puts_the_ask_alone_and_one_on_a_capped_account_does_not(self):
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 777, "start": "a"}], "conv": "q",
                                                            "pane": None, "cwd": "/repo", "config": self.work}))
        with mock.patch.object(failover.asker, "lstart", lambda pid, timeout=None: "a"):
            self.lead(1)
            self.run_main("--auto")
            self.assertEqual(self.popups, [])
            record = json.loads((self.ledger / "asker.json").read_text())
            (self.ledger / "asker.json").write_text(json.dumps(dict(record, config=None)))
            self.lead(2)  # its own move, and its own ask, #42
            self.run_main("--auto")
        self.assertEqual([("(ask #41); its asker is capped too" in t, "(ask #42); its asker is capped too" in t)
                          for t in self.popups], [(True, False), (False, True)])

    def test_a_session_the_human_copied_in_its_pane_is_moved_and_the_open_ask_answered(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.by_hand("Copy to", "Continue")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        answer = self.ledger_calls()[-1]
        self.assertEqual(answer[:3] + answer[4:], ["ledger", "answer", "41", "--as", "failover"])
        self.assertIn("lead-1 runs on ~/.claude-work", answer[3])
        self.assertEqual(new.keys, [])
        # Its branch ends with the cap it copied, which marks no account capped and pops up no one.
        self.assertEqual((self.state_file()["caps"], self.popups[1:]), ({"default": RESET}, []))

    def test_a_process_that_replaced_the_one_asked_about_is_left_alone_after_one_pop_up(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        popped = len(self.popups)  # the asker's
        # Another Claude Code in its pane: another start, another conversation, on its copy dialog.
        new.start, new.sid = "a later start", sid(77)
        new.set("idle")
        self.decide("approve", "copy")
        _, out = self.run_main("--auto")
        self.assertEqual((new.keys, new.picked), ([], []))
        self.assertIn(f"lead-1: left alone: its pane runs another Claude Code (pid {new.pid}) than the one cos resumed",
                      out)
        self.assertEqual(([x[1] for x in self.ledger_calls()], self.state_file()["pending"]), (["ask"], {}),
                         "no second ask about it")
        (text,) = self.popups[popped:]
        self.assertIn(f"lead-1 in cos-x: its pane {new.pane['block']} runs another Claude Code", text)
        self.run_main("--auto")
        self.assertEqual((new.keys, len(self.popups[popped:]), len(self.ledger_calls())), ([], 1, 1))

    def test_a_shell_in_front_of_the_process_asked_about_is_no_exit_until_ps_says_it_ended(self):
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        self.decide("approve", "wait")
        new.state, self.reused[new.pid] = "shell", new.start  # suspended: a shell in front, Claude Code behind it
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: another program is in front of the Claude Code cos resumed", out)
        self.reused[new.pid] = None  # ps cannot be read
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: ps cannot read whether the Claude Code cos resumed still runs", out)
        self.assertEqual((new.keys, self.ledger_calls()[1:], list(self.state_file()["pending"])), ([], [], [c.sid]),
                         "no key, no hold")
        self.reused[new.pid] = ""  # it ended
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_wait_whose_pid_another_process_registers_another_conversation_under_once_closed_is_held(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        self.decide("approve", "wait")
        new.leave()  # its Claude Code exits and its pane closes
        self.reused[new.pid] = "a later start"  # another Claude Code there takes its pid, on another conversation
        reg = {"pid": new.pid, "sessionId": sid(77), "status": "idle"}
        (self.config(self.work) / "sessions" / f"{new.pid}.json").write_text(json.dumps(reg))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        self.assertEqual(self.ledger_calls()[-1][-2:], [f"held_until={RESET}", "account=default"])
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_process_that_replaces_the_one_asked_about_between_keys_gets_no_further_key(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.by_hand("Copy to")  # the human opens its confirmation
        real = new.key

        def key(name):  # its pid runs another process from the first key on
            real(name)
            new.start = "a later start"
        new.key = key
        self.decide("approve", "wait")
        _, out = self.run_main("--auto")
        self.assertEqual((new.keys, new.picked), ([("key", "escape")], ["Copy to juan@corgea.com and continue"]))
        self.assertIn("lead-1: waits: its pane may run another process than the one the human was asked about", out)

    def test_a_copy_dialog_whose_process_claude_code_does_not_register_gets_no_ask_and_no_key(self):
        self.lead(1)
        resumed = self.resumed

        def unregistered():  # Claude Code on ~/.claude-work registers the process it resumed only later
            resumed()
            (self.config(self.work) / "sessions" / f"{self.now_on('lead-1').pid}.json").unlink()
        self.resumed = unregistered
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: cos has found no pane where Claude Code on ~/.claude-work runs it yet", out)
        self.assertEqual(self.ledger_calls(), [])
        new = self.now_on("lead-1")
        new.set("idle")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        (self.config(self.work) / "sessions" / f"{new.pid}.json").unlink()
        self.decide("approve", "wait")
        _, out = self.run_main("--auto")
        self.assertEqual((new.keys, new.picked), ([], []))
        self.assertIn("lead-1: waits: Claude Code on ~/.claude-work registers no conversation for its process; no key",
                      out)

    def test_another_process_at_its_prompt_after_the_ask_is_not_moved_but_left_alone(self):
        self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.dialog, new.start = None, "a later start"  # another Claude Code there, past the dialog
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"lead-1: left alone: its pane runs another Claude Code (pid {new.pid}) than the one cos resumed",
                      out)
        self.assertEqual((self.state_file()["pending"], [x[1] for x in self.ledger_calls()]), ({}, ["ask", "answer"]),
                         "its open ask answered with what cos did")
        self.assertIn("lead-1 left alone", self.ledger_calls()[1][3])

    def test_a_chief_on_the_copy_dialog_is_asked_about_by_its_ledgers_name_and_moves_once_copied(self):
        c = self.chief()
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits on the human's copy decision (ask #41)", out)
        (ask,) = self.ledger_calls()
        self.assertIn("cos-x chief, from default", ask[3])
        self.assertEqual(len(self.popups), 1, "the asker's, and no reopen failure")
        self.decide("approve", "copy: go ahead")
        self.copy("chief")
        _, out = self.run_main("--auto")
        self.assertEqual(self.now_on("chief").keys, [], "cos presses no key for a copy")
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)

    def test_a_chief_whose_claude_code_registers_a_permission_prompt_below_its_old_composer_is_not_moved(self):
        first = self.chief().sid
        self.run_main("--auto")
        c = self.now_on("chief")
        choose = c.choose

        def prompted():  # its copy continues, and its first turn waits on a permission prompt the pane has not drawn
            choose()
            if c.dialog is None:
                path = self.config(self.work) / "sessions" / f"{c.pid}.json"
                reg = dict(json.loads(path.read_text()), status="waiting", waitingFor="permission prompt")
                path.write_text(json.dumps(reg))
        c.choose = prompted
        self.copy("chief")
        _, out = self.run_main("--auto")
        self.assertEqual(c.picked, ["Copy to juan@corgea.com and continue", "Continue"])
        self.assertNotIn("moved", out)
        self.assertIn("cos-x chief: waits: its pane shows neither its prompt nor a dialog cos knows", out)
        self.assertEqual(list(self.state_file()["pending"]), [first])
        c.set("idle")  # the human answered it
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: moved from default to ~/.claude-work", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_lead_whose_process_reopens_the_conversation_moved_during_its_account_write_is_not_moved(self):
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        self.copy()
        run = effects.run

        def reopened(*argv, **kwargs):  # /resume of the conversation moved in that process while account= is written
            got = run(*argv, **kwargs)
            if argv[:2] == ("ledger", "set") and any(a.startswith("account=") for a in argv):
                new.sid, new.log = c.sid, Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"
                new.show("copy-dialog")
            return got
        with mock.patch.object(effects, "run", reopened):
            _, out = self.run_main("--auto")
        self.assertEqual(new.picked, ["Copy to juan@corgea.com and continue", "Continue"])
        self.assertNotIn("moved", out)
        self.assertIn("lead-1: waits: read again, its pane no longer shows it running on ~/.claude-work; the next pass "
                      "reads it again", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)

    def test_a_wait_on_an_entry_an_earlier_cos_wrote_sends_no_key_to_its_conversation_in_the_pane_it_left(self):
        c = self.lead(1)
        self.run_main("--auto")  # on its copy dialog: ask #41
        self.decide("approve", "wait")
        self.now_on("lead-1").state = "gone"  # the Claude Code cos resumed closed with its pane
        other = Claude(self, 777, 1, self.work, "lead-1", transcript=None)  # its conversation on ~/.claude-work in
        other.pane = dict(c.pane)  # the pane it left, another process, on its copy dialog
        other.show("copy-dialog")
        self.claudes.append(other)
        self.edit_pending(lambda pending: pending[c.sid].pop("old"))  # written before cos recorded the pane it left
        _, out = self.run_main("--auto")
        self.assertEqual((other.keys, other.state), ([], "claude"), "no Esc")
        self.assertEqual([x for x in self.ledger_calls() if x[1] == "set"], [], "no hold")
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        self.assertIn("lead-1: its pending entry is from an earlier cos, so cos takes no step on it", out)

    def test_an_entry_an_earlier_cos_wrote_keeps_the_copy_it_pinned_as_saved_until_the_day_s_pop_up(self):
        c = self.wired(self.restate([]))
        self.worker(sid(1))  # rex-agents has not rewritten its record
        self.copy()
        os.environ["STUB_FAIL"] = "account="  # the copy is pinned, and its account= fails
        self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.edit_pending(lambda pending: pending[c.sid].pop("old"))  # written before cos recorded the pane it left
        saved, calls = self.state_file()["pending"][c.sid], len(self.ledger_calls())
        self.assertEqual(saved["conv"], self.NEW)
        _, out = self.run_main("--auto")
        self.assertEqual([x for x in self.ledger_calls()[calls:] if f"account={self.work}" in x], [], "no account=")
        self.assertEqual(self.state_file()["pending"][c.sid], saved, "its pane, process and copy kept as saved")
        self.assertIn("lead-1: its pending entry is from an earlier cos, so cos takes no step on it", out)
        self.t += failover.PENDING_S + 1
        self.run_main("--auto")
        self.assertEqual(len([x for x in self.popups if "lead-1 in cos-x still waits on ~/.claude-work" in x]), 1)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_chief_the_human_rejects_copying_exits_and_is_held_in_chief_json(self):
        self.chief()
        self.run_main("--auto")
        self.decide("reject", "keep it where it is")
        _, out = self.run_main("--auto")
        c = self.now_on("chief")
        self.assertEqual((c.keys, c.picked, c.state), ([("key", "escape")], [], "shell"))
        self.assertEqual(json.loads((self.ledger / "chief.json").read_text())["held"], {"until": RESET, "config": None})
        self.assertIn("cos-x chief: closed: the human chose to wait (ask #41)", out)

    def test_a_chief_wait_once_another_chief_conversation_took_its_ledger_holds_nothing(self):
        self.chief()
        self.run_main("--auto")
        rec = json.loads((self.ledger / "chief.json").read_text())
        (self.ledger / "chief.json").write_text(json.dumps(dict(rec, conv="other")))
        self.decide("reject", "keep it where it is")
        _, out = self.run_main("--auto")
        self.assertEqual(self.now_on("chief").keys, [("key", "escape")])
        self.assertNotIn("held", json.loads((self.ledger / "chief.json").read_text()))
        self.assertIn("cos-x chief: closed: the human chose to wait (ask #41), but cos-x's chief.json names another "
                      "conversation, other, so cos holds nothing", out)

    def test_the_ask_offers_wait_first_so_the_queue_recommends_it(self):
        self.lead(1)
        self.run_main("--auto")
        (ask,) = self.ledger_calls()
        options = [ask[i + 1] for i, a in enumerate(ask) if a == "--option"]
        self.assertEqual([o.split(":")[0] for o in options], ["wait", "copy"])
        # The asker's question, cos queue --next's Enter and cos side's star each take the first option.
        self.assertEqual([c[0] for c in review_queue.choices({"options": options})],
                         ["wait" + review_queue.RECOMMENDED, "copy"])
        self.assertIn("Any other answer, a bare approve or a reject included, closes them until the account each "
                      "left resets", ask[3])

    def test_a_bare_approve_is_a_wait(self):
        self.lead(1)
        self.run_main("--auto")
        self.decide("approve", "")
        self.run_main("--auto")
        self.assertEqual(self.now_on("lead-1").keys, [("key", "escape")])

    def test_a_pending_lead_whose_pane_rex_cannot_read_stays_pending_with_no_hold_and_no_answer(self):
        c = self.lead(1)
        self.run_main("--auto")
        self.unread = True
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: Rex cannot read its pane", out)
        self.decide("approve", "wait")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: Rex cannot read its pane", out)
        self.assertEqual((len(self.ledger_calls()), list(self.state_file()["pending"])), (1, [c.sid]),
                         "the ask alone: no hold and no answer")
        self.unread = False
        _, out = self.run_main("--auto")
        self.assertEqual(self.now_on("lead-1").keys, [("key", "escape")])
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)

    def test_a_pending_chief_whose_pane_rex_cannot_read_is_not_held_in_its_chief_json(self):
        c = self.chief()
        self.run_main("--auto")
        self.decide("reject", "keep it where it is")
        self.unread = True
        _, out = self.run_main("--auto")
        self.assertIn("cos-x chief: waits: Rex cannot read its pane", out)
        self.assertNotIn("held", json.loads((self.ledger / "chief.json").read_text()))
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])

    def test_a_lead_whose_pane_rex_agents_listed_after_its_resume_gets_no_key_once_another_process_runs_there(self):
        self.lead(1)
        self.listed_late = True
        self.run_main("--auto")
        self.assertEqual(self.ledger_calls(), [], "no pane to read, so no ask")
        new = self.now_on("lead-1")
        new.listed = True
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        new.start = "a later start"  # its pid now runs another process
        self.decide("approve", "copy")
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: left alone: its pane runs another Claude Code (pid {new.pid}) than the one cos resumed",
                      out)
        self.assertEqual((new.keys, new.picked), ([], []))

    def test_a_lead_whose_process_ps_cannot_read_is_asked_about_only_once_it_can(self):
        self.lead(1)
        self.listed_late = True
        self.run_main("--auto")
        new = self.now_on("lead-1")
        new.listed, new.start = True, None
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: cos has found no pane where Claude Code on ~/.claude-work runs it yet", out)
        self.assertEqual(self.ledger_calls(), [])
        new.start = "s"
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)

    def test_a_session_still_pending_a_day_after_its_resume_pops_up_the_human_once_and_is_dropped(self):
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        popped = len(self.popups)  # the asker's
        self.t = self.state_file()["pending"][c.sid]["since"] + failover.PENDING_S
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        self.assertEqual(len(self.popups), popped)
        self.t += 1
        _, out = self.run_main("--auto")
        (text,) = self.popups[popped:]
        self.assertIn("lead-1 in cos-x", text)
        self.assertIn("ask #41", text)
        self.assertEqual(self.state_file()["pending"], {})
        answer = self.ledger_calls()[-1]
        self.assertEqual(answer[:3] + answer[4:], ["ledger", "answer", "41", "--as", "failover"])
        self.run_main("--auto")
        self.assertEqual((len(self.popups[popped:]), len(self.ledger_calls()), new.keys), (1, 2, []))

    def test_a_hold_that_fails_after_the_day_is_kept_and_written_on_the_next_pass(self):
        c = self.lead(1)
        self.run_main("--auto")
        popped = len(self.popups)  # the asker's
        self.t = self.state_file()["pending"][c.sid]["since"] + failover.PENDING_S + 1
        self.decide("approve", "wait")
        os.environ["STUB_FAIL"] = "held_until="
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn("lead-1: waits: it closed on the human's choice to wait (ask #41), but ledger set failed", out)
        self.assertEqual((list(self.state_file()["pending"]), self.popups[popped:]), ([c.sid], []))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_copy_the_human_makes_after_cos_asks_no_more_is_still_moved(self):
        c = self.lead(1)
        self.run_main("--auto")
        self.close(41)
        self.run_main("--auto")
        self.close(42)
        _, out = self.run_main("--auto")
        self.assertIn("so cos asks no more", out)
        new = self.now_on("lead-1")
        new.by_hand("Copy to", "Continue")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertNotIn(c.sid, self.state_file()["pending"])

    def test_a_refile_names_only_the_sessions_of_the_ask_that_was_closed(self):
        self.lead(1)
        self.run_main("--auto")
        self.close(41)
        self.with_reset(self.lead(2), uuid="cap-2")  # another lead hits the cap, and the dialog, in the same pass
        _, out = self.run_main("--auto")
        first, again, other = [c for c in self.ledger_calls() if c[1] == "ask"]
        self.assertIn("lead-1 (task t1)", again[3])
        self.assertNotIn("lead-2", again[3])
        self.assertIn("lead-2 (task t2)", other[3])
        self.assertNotIn("lead-1", other[3])
        self.assertIn("lead-1: waits on the human's copy decision (ask #42)", out)
        self.assertIn("lead-2: waits on the human's copy decision (ask #43)", out)

    def test_a_pr_that_cannot_be_read_holds_back_the_ask_until_it_can(self):
        self.lead(1)
        self.prs["t1"] = (None, None)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: its PR cannot be read, so cos asks the human nothing yet", out)
        self.assertEqual(self.ledger_calls(), [])
        self.prs["t1"] = (self.PR, "OPEN")
        _, out = self.run_main("--auto")
        (ask,) = self.ledger_calls()
        self.assertIn(f"lead-1 (task t1, {self.PR}), from default", ask[3])

    def test_a_task_that_changes_hands_while_its_pr_is_looked_up_gets_no_ask_and_is_dropped(self):
        self.lead(1)
        self.prs["t1"] = (None, None)
        self.run_main("--auto")  # its PR cannot be read, so no ask yet

        def lookup(t, timeout=30):  # the chief gives the task, and its PR, to another lead while GitHub answers
            self.tasks[0]["lead"], self.tasks[0]["fields"]["pr"] = "lead-9", "https://github.com/o/r/pull/8"
            return "https://github.com/o/r/pull/8", "OPEN"
        with mock.patch.object(effects, "lead_pr", lookup):
            _, out = self.run_main("--auto")
        self.assertEqual((self.ledger_calls(), self.state_file()["pending"]), ([], {}))
        self.assertIn("lead-1: dropped: its task t1 changed hands since its move, so cos asks the human nothing", out)
        self.assertEqual(self.now_on("lead-1").keys, [])

    def test_saved_state_work_runs_while_rex_agents_cannot_be_read(self):
        tries = []
        with mock.patch.object(failover, "popup", lambda text: (tries.append(text), len(tries) > 1)[1]):
            self.lead(1)
            self.run_main("--auto")  # its pop-up about ask #41 fails
            recs = self.state_file()
            recs["answers"] = [{"ledger": str(self.ledger), "n": 7, "did": ["lead-0 runs"]}]
            (self.state / ".sessions" / "failover.json").write_text(json.dumps(recs))
            with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: None):
                code, out = self.run_main("--dry-run")
                self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
                self.assertIn("would answer ask #7 in cos-x", out)
                code, out = self.run_main("--auto")
        self.assertEqual(code, 1)
        self.assertEqual(len(tries), 2, "the pop-up about ask #41 went again")
        self.assertIn(["ledger", "answer", "7", "cos failover: lead-0 runs.", "--as", "failover"], self.ledger_calls())
        self.assertEqual(self.state_file()["answers"], [])

    def test_an_asker_ps_cannot_read_is_named_so_in_the_pop_up(self):
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 777, "start": "a"}], "conv": "q",
                                                            "pane": None, "cwd": "/repo", "config": self.work}))
        with mock.patch.object(failover.asker, "lstart", lambda pid, timeout=None: None):
            self.lead(1)
            self.run_main("--auto")
        (text,) = self.popups
        self.assertIn("(ask #41); its asker cannot be read", text)

    def test_an_asker_that_records_no_account_runs_on_its_chiefs_and_pops_up_no_one(self):
        self.chief(account=self.work, transcript=None)
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 777, "start": "a"}], "conv": "q",
                                                            "pane": None, "cwd": "/repo"}))
        with mock.patch.object(failover.asker, "lstart", lambda pid, timeout=None: "a"):
            self.lead(1)
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        self.assertEqual(self.popups, [])

    OLD, NEW, PR = f"claude-code:{sid(1)}", f"claude-code:{sid(501)}", "https://github.com/o/r/pull/7"

    def worker(self, native):
        """lead-1's rex-agents record, naming the conversation native."""
        record = self.tmp / "xdg" / "rex-agents" / "workers" / identities.owner_hash(CHIEF) / "lead-1.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"kind": "claude", "id": native, "cwd": str(self.tmp / "wt"),
                                      "env": [f"LEDGER_DIR={self.ledger}", "LEDGER_AS=t1"]}))

    def restate(self, sent, takes=True):
        """ingress.call as the PR object answers it, each call joining sent: a take makes its conversation the owner
        (unless takes is false, as the handler that ignored a take for an entry there), and get reads the owner."""
        state = {"owner": self.OLD}

        def call(obj, key, handler, arg=None, **k):
            sent.append((obj, key, handler, arg))
            if handler == "subscribe" and arg["take"] and takes:
                state["owner"] = arg["sub"]["conv"]
            return dict(state) if handler == "get" else {"changed": takes}
        return call

    def wired(self, call, recorded=True):
        """lead-1, whose task has a worktree and a PR (recorded on it, unless recorded is false), on the copy dialog
        and asked about; ingress.call is self.call, call to start with, and every ingress.send joins self.sent."""
        (self.tmp / "wt").mkdir()
        c = self.lead(1)
        self.tasks[0]["fields"].update(worktree=str(self.tmp / "wt"), **({"pr": self.PR} if recorded else {}))
        self.call, self.sent = call, []
        for p in (mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.tmp / "xdg")}),
                  mock.patch.object(effects, "conversation_address", lambda conv: f"lp/s-{conv}"),
                  mock.patch.object(failover.watchdog, "person", lambda: "juan"),
                  mock.patch.object(failover.ingress, "call", lambda *a, **k: self.call(*a, **k)),
                  mock.patch.object(failover.ingress, "send", lambda *a, **k: self.sent.append(a))):
            p.start()
            self.addCleanup(p.stop)
        self.run_main("--auto")
        return c

    def copied(self, call, rewritten=True, recorded=True):
        """wired()'s lead-1 copied by the human in its pane, Continue branching it into NEW. Its rex-agents record names
        NEW once the copy runs, as rex-agents rewrites it, or, unless rewritten, still OLD. The confirming pass's
        output."""
        self.wired(call, recorded)
        self.worker(sid(501) if rewritten else sid(1))
        self.copy()
        _, out = self.run_main("--auto")
        self.assertEqual(f"claude-code:{self.now_on('lead-1').sid}", self.NEW)
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        return out

    def rebound(self):
        """Each `ledger set` of lead_conversation=NEW."""
        return [c for c in self.ledger_calls() if f"lead_conversation={self.NEW}" in c]

    def test_a_copied_lead_s_task_and_pr_wakes_follow_its_branched_conversation(self):
        sent = []
        out = self.copied(self.restate(sent))
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual(self.rebound(), [
            ["ledger", "set", "t1", "--as", "directory", "--if", "lead=lead-1", "--if", f"owner={CHIEF}", "--if",
             f"lead_conversation={self.OLD}", "--if", f"worktree={self.tmp / 'wt'}", f"lead_conversation={self.NEW}",
             "lead_profile="]])
        self.assertEqual([a[:3] for a in sent], [("PR", self.PR, "subscribe"), ("PR", self.PR, "get")])
        subscribe = sent[0][3]
        self.assertEqual((subscribe["take"], subscribe["sub"]["conv"], subscribe["sub"]["address"]),
                         (True, self.NEW, f"lp/s-{self.NEW}"))
        self.assertEqual(self.sent, [], "no PR.decline: the take made the copy its owner")
        self.assertEqual([a for c in self.ledger_calls() for i, a in enumerate(c)
                          if a.startswith("owner=") and c[i - 1] != "--if"], [], "its owner stays")
        self.assertEqual(self.state_file()["rebind"], {})

    def test_the_pr_s_wakes_go_to_the_new_conversation_before_the_task_names_it(self):
        sent = []
        take = self.restate([])
        self.copied(lambda *a, **k: (sent.append((a[2], len(self.rebound()))), take(*a, **k))[1])
        self.assertEqual(sent, [("subscribe", 0), ("get", 0)])
        self.assertEqual(len(self.rebound()), 1)

    def test_a_take_restate_does_not_apply_keeps_the_rebind_and_declines_no_one(self):
        sent = []
        out = self.copied(self.restate(sent, takes=False))
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: {self.PR}'s wakes go to {self.OLD}, not "
                      f"{self.NEW}, after its take", out)
        self.assertEqual((self.sent, list(self.state_file()["rebind"])), ([], [sid(1)]))
        _, out = self.run_main("--auto")
        self.assertEqual([a[2] for a in sent], ["subscribe", "get"] * 2, "the next pass takes it again")

    def test_a_record_rex_agents_has_not_rewritten_yet_holds_back_the_wakes_and_the_task_until_it_has(self):
        sent = []
        out = self.copied(self.restate(sent), rewritten=False)
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: its rex-agents record names {self.OLD}", out)
        self.assertNotIn("wakes follow it", out)
        self.assertEqual((sent, self.rebound()), ([], []), "no PR take and no task write before its record names it")
        (kept,) = self.state_file()["rebind"].items()
        self.assertEqual((kept[0], kept[1]["task"], kept[1]["conv"], kept[1]["took"]), (sid(1), "t1", self.NEW, None))
        _, out = self.run_main("--auto")
        self.assertIn(f"record names {self.OLD}", out)
        self.assertEqual((self.rebound(), sent, len(self.state_file()["rebind"])), ([], [], 1))
        self.worker(sid(501))
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual((len(self.rebound()), [a[2] for a in sent], self.state_file()["rebind"]),
                         (1, ["subscribe", "get"], {}))
        _, out = self.run_main("--auto")
        self.assertEqual((len(sent), len(self.rebound())), (2, 1))
        self.assertNotIn("follow it", out)

    def test_a_fork_sharing_the_lead_s_label_takes_no_pr_while_its_rex_agents_record_names_another_conversation(self):
        sent = []
        self.listed_late = True  # the lead cos resumed stays unlisted on its copy dialog
        self.wired(self.restate(sent))
        self.worker(sid(1))  # lead-1's rex-agents record names the conversation moved
        fork = Claude(self, 888, 888, self.work, "lead-1", transcript=None)  # a fork made after the move's inventory,
        shutil.copyfile(self.now_on("lead-1").log, fork.log)  # its history holding the cap record the move was for
        self.claudes.append(fork)
        _, out = self.run_main("--auto")
        fork_conv = f"claude-code:{fork.sid}"
        self.assertEqual([a for a in sent if a[2] == "subscribe"], [], "no PR take for the fork")
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation={fork_conv}" in x], [])
        self.assertIn(f"lead-1: its task waits to follow it to {fork_conv}: its rex-agents record names {self.OLD}",
                      out)

    def test_a_resume_while_a_rebind_looks_up_its_pr_takes_no_pr_for_the_copy_its_process_left(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))  # rex-agents names the copy's conversation
        self.copy()
        new, real = self.now_on("lead-1"), effects.lead_pr

        def lookup(t, timeout=30):  # a /resume of another task's conversation lands in that process meanwhile
            new.resume(sid(77))
            return real(t, timeout=timeout)
        with mock.patch.object(effects, "lead_pr", lookup):
            _, out = self.run_main("--auto")
        self.assertEqual(([a for a in sent if a[2] == "subscribe"], self.rebound()), ([], []), "no take, no task write")
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: its process runs claude-code:{sid(77)} now",
                      out)

    def test_a_copy_that_exits_before_its_record_names_it_takes_no_pr_and_gets_no_task_write(self):
        sent = []
        self.copied(self.restate(sent), rewritten=False)
        self.now_on("lead-1").leave()  # the copy exits: ps reads its pid gone and its registry entry goes
        self.worker(sid(501))  # rex-agents' record names the copy only now
        _, out = self.run_main("--auto")
        self.assertEqual((sent, self.rebound()), ([], []), "no PR take and no task write for a copy cos sees no more")
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: cos reads no registry entry of its process "
                      f"running {self.NEW} just before it writes", out)
        self.assertEqual(list(self.state_file()["rebind"]), [sid(1)], "the rebind stays")

    def test_a_restate_that_refuses_the_handover_keeps_the_rebind_and_the_next_pass_retries_it(self):
        def refuse(*a, **k):
            raise failover.ingress.Error("POST http://localhost:8080: refused")
        out = self.copied(refuse)
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: {self.PR}'s wakes may still go to "
                      f"{self.OLD}: POST http://localhost:8080: refused", out)
        self.assertEqual(list(self.state_file()["rebind"]), [sid(1)])
        self.assertEqual(len(self.rebound()), 1, "its task names the conversation it runs meanwhile")
        self.tasks[0]["fields"]["lead_conversation"] = self.NEW  # the board after that ledger set
        sent = []
        self.call = self.restate(sent)
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual([(a[2], (a[3] or {}).get("sub", {}).get("conv")) for a in sent],
                         [("subscribe", self.NEW), ("get", None)])
        self.assertEqual((len(self.rebound()), self.state_file()["rebind"]), (1, {}))

    def test_a_second_transcript_of_a_pinned_copy_s_id_holds_back_the_pr_take_and_the_task_write_it_retries(self):
        def refuse(*a, **k):
            raise failover.ingress.Error("POST http://localhost:8080: refused")
        self.copied(refuse, rewritten=False)  # pinned while its transcript is unique; no take and no task write yet
        self.assertEqual(self.rebound(), [])
        other = Path(self.work) / "projects" / "-tmp-aaa" / self.now_on("lead-1").log.name  # another history of it
        other.parent.mkdir()
        other.write_text(json.dumps({"type": "user", "uuid": "turn-1", "sessionId": sid(501),
                                     "message": {"role": "user", "content": "hi"}}) + "\n")
        sent = []
        self.call = self.restate(sent)
        self.worker(sid(501))
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: the transcript of {self.NEW} does not show "
                      f"it is a copy of {self.OLD} now, so cos writes nothing for it", out)
        self.assertEqual((sent, self.rebound()), ([], []), "no PR take, no task write")
        other.unlink()
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual((self.takes(sent), len(self.rebound())), ([self.NEW], 1))

    def test_a_record_that_vanishes_before_the_task_write_keeps_the_rebind(self):
        self.copied(self.restate([]), rewritten=False)
        self.worker(sid(501))
        with mock.patch.object(identities, "task_worker", side_effect=[(self.NEW, None, None), (None, None, None)]):
            _, out = self.run_main("--auto")
        self.assertIn(f"its rex-agents record no longer names {self.NEW}", out)
        self.assertEqual((self.rebound(), list(self.state_file()["rebind"])), ([], [sid(1)]))

    def test_a_pr_its_lead_opened_but_did_not_record_is_named_in_the_ask_and_handed_over(self):
        sent = []
        self.prs["t1"] = (self.PR, "OPEN")
        out = self.copied(self.restate(sent), recorded=False)
        self.assertIn(f"lead-1 (task t1, {self.PR}), from default", self.ledger_calls()[0][3])
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual([a[:3] for a in sent], [("PR", self.PR, "subscribe"), ("PR", self.PR, "get")])

    def test_a_pr_that_cannot_be_read_keeps_the_rebind_while_the_task_follows(self):
        self.wired(self.restate([]), recorded=False)
        self.worker(sid(501))
        self.prs["t1"] = (None, None)  # GitHub cannot be read once the human decided
        self.copy()
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: its PR cannot be read", out)
        self.assertEqual((len(self.rebound()), list(self.state_file()["rebind"])), (1, [sid(1)]))

    def test_a_copy_registered_late_stays_pending_until_its_id_is_the_copy_s(self):
        self.lag = True
        c = self.wired(self.restate([]))
        self.worker(sid(501))
        self.copy()
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: it runs on ~/.claude-work, but Claude Code still registers it as the "
                      "conversation it copied, so cos waits for the copy's id", out)
        self.assertNotIn("moved", out)
        self.assertEqual((list(self.state_file()["pending"]), self.state_file()["rebind"]), ([c.sid], {}))
        new = self.now_on("lead-1")
        new.registered = None
        new.set("idle")
        self.t += 60
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)

    def test_a_copy_that_keeps_its_id_past_the_settling_time_is_moved_with_no_rebind(self):
        self.lag = True
        self.lead(1)
        self.run_main("--auto")
        self.copy()
        _, out = self.run_main("--auto")
        self.assertIn("Claude Code still registers it as the conversation it copied", out)
        self.t += failover.SAME_S
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual((self.state_file()["pending"], self.state_file()["rebind"]), ({}, {}))

    def test_a_second_copy_registered_late_waits_for_its_own_id_past_the_first_copy_s_settling_time(self):
        self.lag = True
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        self.copy()
        _, out = self.run_main("--auto")
        self.assertIn("Claude Code still registers it as the conversation it copied", out)
        new.registered, new.sid = None, c.sid  # /resume of the one moved, in the same process: its copy dialog again
        new.log = Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"
        new.show("copy-dialog")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits on the human's copy decision (ask #41)", out)
        self.t += failover.SAME_S
        self.copy()
        _, out = self.run_main("--auto")
        self.assertEqual(new.picked.count("Continue"), 2)
        self.assertNotIn("moved", out)
        self.assertIn("lead-1: waits: it runs on ~/.claude-work, but Claude Code still registers it as the conversation "
                      "it copied, so cos waits for the copy's id", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])

    def test_a_second_copy_made_by_hand_while_its_ledger_cannot_be_read_waits_for_its_own_id_too(self):
        self.lag = True
        c = self.lead(1)
        self.run_main("--auto")
        new = self.now_on("lead-1")
        self.copy()
        self.run_main("--auto")  # it waits for the first copy's id
        new.registered, new.sid = None, c.sid  # /resume of the one moved, in the same process: its copy dialog again
        new.log = Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"
        new.show("copy-dialog")
        with mock.patch.object(effects, "read_board", return_value=None):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: its ledger cannot be read", out)
        new.by_hand("Copy to", "Continue")  # the human copies it again in its pane
        self.t += failover.SAME_S
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn("so cos waits for the copy's id", out)

    def test_a_rebind_still_stale_a_day_after_the_move_pops_up_the_human_once_and_is_tried_on(self):
        self.copied(self.restate([]), rewritten=False)
        popped = len(self.popups)
        since = self.state_file()["rebind"][sid(1)]["since"]
        self.t = since + failover.REBIND_S
        self.run_main("--auto")
        self.assertEqual((len(self.popups), len(self.state_file()["rebind"])), (popped, 1))
        self.t += 1
        _, out = self.run_main("--auto")
        (text,) = self.popups[popped:]
        self.assertIn("t1 in cos-x", text)
        self.assertIn(f"its rex-agents record names {self.OLD}", text)
        self.assertIn("cos keeps trying each pass", text)
        self.run_main("--auto")
        self.assertEqual((len(self.popups[popped:]), self.rebound(), len(self.state_file()["rebind"])), (1, [], 1))
        self.worker(sid(501))
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual((len(self.rebound()), self.state_file()["rebind"]), (1, {}))

    def test_dry_run_previews_an_approved_copy_and_a_rebind_from_the_record_and_does_neither(self):
        sent = []
        self.copied(self.restate(sent), rewritten=False)
        self.with_reset(self.lead(2), uuid="cap-2")  # its own cap record, not the one lead-1 moved for
        self.run_main("--auto")
        self.decide("approve", "copy", n=42)
        before = (self.state_file(), len(self.ledger_calls()), len(sent))
        code, out = self.run_main("--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("lead-2: would pop up the human to copy it in its pane (ask #42), and would move it to "
                      "~/.claude-work once it runs there", out)
        self.assertIn(f"lead-1: would have task t1 and the wakes of any PR its lead has follow it to {self.NEW}", out)
        self.assertEqual(self.now_on("lead-2").keys, [])
        self.assertEqual((self.state_file(), len(self.ledger_calls()), len(sent)), before)

    def test_a_task_given_to_another_lead_while_its_ask_was_open_keeps_its_account_and_its_pr(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.tasks[0]["lead"] = "lead-9"  # the chief gave the task, and a new PR, to another lead meanwhile
        self.tasks[0]["fields"]["pr"] = "https://github.com/o/r/pull/8"
        self.copy()
        _, out = self.run_main("--auto")
        self.assertEqual(self.now_on("lead-1").picked, ["Copy to juan@corgea.com and continue", "Continue"])
        self.assertIn("lead-1: moved from default to ~/.claude-work, but its task t1 changed hands since its move, so "
                      "its task stays as it was", out)
        self.assertEqual(([x[1] for x in self.ledger_calls()], sent, self.state_file()["rebind"]),
                         (["ask", "answer"], [], {}), "no account=, no take, no rebind")

    def test_a_rebind_whose_task_changed_hands_takes_no_pr_and_is_dropped(self):
        def refuse(*a, **k):
            raise failover.ingress.Error("POST http://localhost:8080: refused")
        self.copied(refuse)
        self.assertEqual(list(self.state_file()["rebind"]), [sid(1)])
        self.tasks[0]["lead"] = "lead-9"
        sent = []
        self.call = self.restate(sent)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: its task no longer follows it: its task t1 changed hands since its move", out)
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}))

    def test_a_task_that_changes_hands_while_its_pr_is_looked_up_for_a_take_gets_no_take_and_is_dropped(self):
        def refuse(*a, **k):
            raise failover.ingress.Error("POST http://localhost:8080: refused")
        self.copied(refuse)
        sent = []
        self.call = self.restate(sent)

        def lookup(t, timeout=30):  # the chief gives the task to another lead while GitHub answers
            self.tasks[0]["lead"] = "lead-9"
            return self.PR, "OPEN"
        with mock.patch.object(effects, "lead_pr", lookup):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: its task no longer follows it: its task t1 changed hands since its move", out)
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}))

    def test_a_copy_registered_late_past_the_settling_time_is_moved_and_its_task_follows_once_registered(self):
        self.lag = True
        sent = []
        c = self.wired(self.restate(sent))
        self.worker(sid(501))  # rex-agents names the copy's conversation already
        self.copy()
        self.run_main("--auto")
        self.t += failover.SAME_S
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task waits to follow it to {self.OLD}: Claude Code still registers it as "
                      f"{self.OLD}, the conversation it ran before its move", out)
        self.assertEqual((sent, self.rebound(), list(self.state_file()["rebind"])), ([], [], [c.sid]))
        new = self.now_on("lead-1")
        new.registered = None  # Claude Code registers the copy's conversation at last
        new.set("idle")
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual(([a[2] for a in sent], len(self.rebound()), self.state_file()["rebind"]),
                         (["subscribe", "get"], 1, {}))

    def test_an_account_write_that_fails_holds_back_neither_the_rebind_nor_the_pr_take(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        os.environ["STUB_FAIL"] = "account="
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn(f"lead-1: waits: it runs on ~/.claude-work, but ledger set account={self.work} failed", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual(([a[2] for a in sent], len(self.rebound())), (["subscribe", "get"], 1))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual((self.state_file()["pending"], self.state_file()["rebind"]), ({}, {}))

    def test_an_account_write_retried_once_its_process_resumed_another_task_s_conversation_rebinds_nothing_to_it(self):
        sent = []
        c = self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        os.environ["STUB_FAIL"] = "account="
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual((self.state_file()["rebind"], list(self.state_file()["pending"])), ({}, [c.sid]))
        other = f"claude-code:{sid(77)}"
        new = self.now_on("lead-1")
        new.resume(sid(77))  # /resume of another task's conversation in that process, which rex-agents records
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual([c for c in self.ledger_calls() if f"lead_conversation={other}" in c], [])
        self.assertEqual((len(sent), self.state_file()["rebind"]), (2, {}), "no take for it, and no rebind")

    def test_a_pass_that_dies_once_it_saved_a_copy_s_branch_has_saved_it_so_the_next_rebinds_nothing_else(self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.now_on("lead-1")
        new.by_hand("Copy to", "Continue")  # the human copies it in its pane, ask #41 still open
        real = revive.records

        @contextmanager
        def dies(name):  # the pass dies right after the save that pins the copy's branch
            with real(name) as (recs, save):
                def save_then_die():
                    save()
                    if recs["pending"][c.sid]["conv"] == self.NEW:
                        raise KeyboardInterrupt
                yield recs, save_then_die
        with mock.patch.object(revive, "records", dies), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")
        saved = self.state_file()
        self.assertEqual((saved["pending"][c.sid]["conv"], {k: r["conv"] for k, r in saved["rebind"].items()}),
                         (self.NEW, {c.sid: self.NEW}))
        other = f"claude-code:{sid(77)}"
        new.resume(sid(77))  # /resume of another task's conversation in that process, which rex-agents records
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual([c for c in self.ledger_calls() if f"lead_conversation={other}" in c], [])
        self.assertEqual([a for a in sent if a[2] == "subscribe"], [], "no take for it")
        (answer,) = [x for x in self.ledger_calls() if x[1] == "answer"]
        self.assertEqual(answer[:3], ["ledger", "answer", "41"])
        self.assertIn("lead-1 runs on ~/.claude-work", answer[3])

    def test_a_copy_seen_running_while_its_board_cannot_be_read_pins_that_branch_so_a_later_conversation_takes_nothing(
            self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.now_on("lead-1")
        new.by_hand("Copy to", "Continue")  # the human copies it in its pane, ask #41 still open
        with mock.patch.object(effects, "read_board", lambda env=None: None):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: its ledger cannot be read", out)
        saved = self.state_file()
        self.assertEqual((saved["pending"][c.sid]["n"], saved["pending"][c.sid]["conv"]), (41, self.NEW))
        self.assertEqual(({k: r["conv"] for k, r in saved["rebind"].items()}, sent), ({c.sid: self.NEW}, []))
        other = f"claude-code:{sid(77)}"
        new.resume(sid(77))  # /resume of another task's conversation in that process, which rex-agents records
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task no longer follows it: its process runs {other} now, not {self.NEW}", out)
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation={other}" in x], [])
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}), "no take for it")

    def test_an_unrelated_conversation_resumed_while_its_ask_is_open_takes_neither_its_task_nor_its_pr(self):
        sent = []
        self.wired(self.restate(sent))
        other = f"claude-code:{sid(77)}"
        self.now_on("lead-1").resume(sid(77))  # another task's conversation in that process: no copy of this move
        self.worker(sid(77))
        reads, real = [], effects.read_board

        def board(env=None):  # its board fails step's read, then reads for follow's
            reads.append(env)
            return None if len(reads) == 1 else real(env)
        with mock.patch.object(effects, "read_board", board):
            self.run_main("--auto")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation={other}" in x], [])
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}), "no take for it, and no rebind")

    def test_a_conversation_resumed_once_a_late_registered_copy_moved_takes_neither_its_task_nor_its_pr(self):
        self.lag = True
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))  # rex-agents names the copy's conversation: a rebind waits for its id
        self.copy()
        self.run_main("--auto")
        self.t += failover.SAME_S
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        other = f"claude-code:{sid(77)}"
        self.now_on("lead-1").resume(sid(77))  # another task's conversation, before Claude Code registers the copy's
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task no longer follows it: its process runs {other} now, which is no copy of "
                      f"{self.OLD}", out)
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation={other}" in x], [])
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}), "no take for it, and the rebind stops")

    def test_a_conversation_that_only_quotes_the_cap_record_s_uuid_is_no_copy_and_takes_nothing(self):
        sent = []
        self.wired(self.restate(sent))
        other = f"claude-code:{sid(77)}"
        self.now_on("lead-1").resume(sid(77), says=f"what was {CAP}?")  # another task's, quoting the cap's uuid
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation={other}" in x], [])
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}), "no take for it, and no rebind")

    def test_a_resume_of_the_first_copy_after_a_second_takes_back_neither_the_task_nor_the_pr(self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.reopened(c)
        self.run_main("--auto")  # its copy dialog again: one copy expected
        new.by_hand("Copy to", "Continue")  # the human copies it again in its pane
        second = f"claude-code:{new.sid}"
        os.environ["STUB_FAIL"] = "account="
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn(f"lead-1: its task waits to follow it to {second}: its rex-agents record names {self.OLD}", out)
        new.sid, new.log = sid(501), Path(self.work) / "projects" / SLUG / f"{sid(501)}.jsonl"  # /resume of the first
        new.set("idle")
        self.worker(sid(501))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task no longer follows it: its process runs {self.NEW} now, not {second}", out)
        self.assertEqual(self.takes(sent), [], "neither copy's rex-agents record named it")
        self.assertEqual(self.rebound(), [])

    def test_a_pass_that_dies_once_account_is_written_has_saved_its_branch_so_the_next_rebinds_nothing_else(self):
        sent = []
        c = self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        run = effects.run

        def dies(*argv, **kwargs):  # the pass dies right after the ledger takes account=
            got = run(*argv, **kwargs)
            if any(str(a).startswith("account=") for a in argv):
                raise KeyboardInterrupt
            return got
        with mock.patch.object(effects, "run", dies), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")
        saved = self.state_file()
        self.assertEqual((saved["pending"][c.sid]["conv"], {k: r["conv"] for k, r in saved["rebind"].items()}),
                         (self.NEW, {c.sid: self.NEW}))
        other = f"claude-code:{sid(77)}"
        new = self.now_on("lead-1")
        new.resume(sid(77))  # /resume of another task's conversation in that process, which rex-agents records
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual([c for c in self.ledger_calls() if f"lead_conversation={other}" in c], [])
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}), "no take for it, and no rebind")

    def test_a_second_copy_made_after_an_account_write_failed_takes_the_task_and_pr_to_its_own_branch(self):
        sent = []
        c = self.wired(self.restate(sent))
        self.worker(sid(1))  # rex-agents has not rewritten its record: the first copy's rebind waits on it
        self.copy()
        os.environ["STUB_FAIL"] = "account="
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: its rex-agents record names {self.OLD}", out)
        new = self.now_on("lead-1")
        new.sid, new.log = c.sid, Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"  # /resume of the one moved
        new.show("copy-dialog")  # in the same process: its copy dialog again
        with mock.patch.object(failover, "follow", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")  # it waits on ask #41, then dies before it reads the first copy's rebind
        self.assertEqual((self.state_file()["pending"][c.sid]["n"], list(self.state_file()["rebind"])), (41, [c.sid]))
        second = f"claude-code:{sid(1001)}"
        self.worker(sid(1001))
        self.copy()
        _, out = self.run_main("--auto")
        self.assertEqual(f"claude-code:{new.sid}", second)
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual([a for c in self.ledger_calls() for i, a in enumerate(c)
                          if a.startswith("lead_conversation=") and c[i - 1] != "--if"],
                         [f"lead_conversation={second}"], "never the first copy's")
        self.assertEqual(self.takes(sent), [second], "none for the first copy, its record never naming it")
        self.assertEqual((self.state_file()["pending"], self.state_file()["rebind"]), ({}, {}))

    def reopened(self, c):
        """wired()'s lead-1 copied by the human into NEW, its rebind waiting on rex-agents and its account=
        refused, then its process reopening the conversation moved onto its copy dialog."""
        self.worker(sid(1))  # rex-agents has not rewritten its record: the first copy's rebind waits on it
        self.copy()
        os.environ["STUB_FAIL"] = "account="
        _, out = self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: its rex-agents record names {self.OLD}", out)
        new = self.now_on("lead-1")
        new.sid, new.log = c.sid, Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"  # /resume of the one moved
        new.show("copy-dialog")  # in the same process: its copy dialog again
        return new

    def test_a_wait_whose_esc_never_goes_keeps_the_first_copy_s_branch_so_a_later_conversation_takes_nothing(self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.reopened(c)
        self.run_main("--auto")  # ask #41 still open
        self.decide("approve", "wait")
        reads = []

        def vt(pane):  # Rex captures its pane for the pass's first read, then nothing
            reads.append(pane)
            return new.screen() if len(reads) == 1 else ""
        with mock.patch.object(restart, "vt", vt):
            _, out = self.run_main("--auto")
        self.assertNotIn(("key", "escape"), new.keys)
        self.assertIn(f"lead-1: waits: its pane does not show its copy dialog within {restart.START_S} s; no further "
                      "key; the next pass tries again", out)
        self.assertEqual(self.state_file()["pending"][c.sid]["conv"], self.NEW)
        other = f"claude-code:{sid(77)}"
        new.resume(sid(77))  # /resume of another task's conversation, which rex-agents records
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation={other}" in x], [])
        self.assertEqual(self.takes(sent), [], "none for it, and none for the first copy its record never named")

    def test_a_second_copy_the_human_makes_in_its_pane_takes_the_task_and_pr_to_its_own_branch(self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.reopened(c)
        self.run_main("--auto")  # its copy dialog again, ask #41 still open
        new.by_hand("Copy to", "Continue")  # the human copies it again in its pane
        second = f"claude-code:{new.sid}"
        self.worker(new.sid)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual([a for x in self.ledger_calls() for i, a in enumerate(x)
                          if a.startswith("lead_conversation=") and x[i - 1] != "--if"], [f"lead_conversation={second}"])
        self.assertEqual(self.takes(sent), [second], "none for the first copy, its record never naming it")

    def test_the_copy_pop_up_goes_once_its_opening_is_saved_so_the_copy_it_asks_for_takes_the_task_and_pr(self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.reopened(c)
        self.decide("approve", "copy")
        real_entry, reads, real_popup, expected = failover.entry, [], failover.popup, []

        def entry(p):  # the pass's first registry read of its process fails
            reads.append(p["pid"])
            return {} if len(reads) == 1 else real_entry(p)

        def popup(text):  # what failover.json holds as the human is sent to copy it
            expected.append(self.state_file()["pending"][c.sid]["expect"])
            return real_popup(text)
        with mock.patch.object(failover, "entry", entry), mock.patch.object(failover, "popup", popup):
            self.run_main("--auto")
        self.assertEqual(expected, [True], "saved before the pop-up")
        new.by_hand("Copy to", "Continue")  # the human copies it as the pop-up says
        second = f"claude-code:{new.sid}"
        self.worker(new.sid)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual(self.takes(sent), [second], "none for the first copy, its record never naming it")

    def test_a_rebind_takes_nothing_while_its_pending_move_expects_a_copy_and_its_registry_cannot_be_read(self):
        c = self.wired(self.restate([]))
        new = self.reopened(c)
        self.run_main("--auto")  # its copy dialog again: its pending move expects a copy
        self.assertTrue(self.state_file()["pending"][c.sid]["expect"])
        self.worker(sid(501))  # rex-agents names the first copy now
        (Path(self.work) / "sessions" / f"{new.pid}.json").unlink()  # no registry entry of its process reads
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: cos reads no registry entry of its process, "
                      "so the copy it expects is not known yet", out)
        self.assertEqual((self.rebound(), list(self.state_file()["rebind"])), ([], [sid(1)]))

    def test_a_second_copy_whose_transcript_shows_a_pass_late_takes_the_task_and_pr_once_it_does(self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.reopened(c)
        self.run_main("--auto")  # its copy dialog again
        new.by_hand("Copy to", "Continue")  # the human copies it again in its pane
        second, later = f"claude-code:{new.sid}", new.log.with_suffix(".later")
        new.log.rename(later)  # Claude Code writes the copy's transcript only after the next read
        self.worker(new.sid)
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"lead-1: waits: it runs {second} on ~/.claude-work, whose transcript does not tell cos yet",
                      out)
        self.assertEqual((list(self.state_file()["pending"]), self.state_file()["rebind"][c.sid]["conv"]),
                         ([c.sid], self.NEW))
        later.rename(new.log)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual(self.takes(sent), [second], "none for the first copy, its record never naming it")

    def second(self, c):
        """wired()'s lead-1 copied into NEW, which its task and PR follow, its account= refused; then its process
        reopens the conversation moved on its copy dialog, and the human copies it again, Claude Code registering that
        copy as the conversation it copied until the test says. The second copy's conversation."""
        self.worker(sid(501))
        self.copy()
        os.environ["STUB_FAIL"] = "account="
        self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        self.assertEqual(self.rebound()[-1][-2], f"lead_conversation={self.NEW}")
        new = self.now_on("lead-1")
        new.sid, new.log = c.sid, Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"  # /resume of the one moved
        new.show("copy-dialog")  # in the same process: its copy dialog again
        self.run_main("--auto")
        self.lag = True
        self.copy()
        self.run_main("--auto")
        self.t += failover.SAME_S
        self.worker(new.sid)
        return f"claude-code:{new.sid}"

    def test_a_second_copy_registered_past_its_settling_time_takes_the_task_and_pr_once_registered(self):
        sent = []
        c = self.wired(self.restate(sent))
        second = self.second(c)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: Claude Code still registers it as "
                      f"{self.OLD}", out)
        new = self.now_on("lead-1")
        new.registered = None  # Claude Code registers the second copy's conversation at last
        new.set("idle")
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual([a[3]["sub"]["conv"] for a in sent if a[2] == "subscribe"], [self.NEW, second])
        self.assertEqual(self.state_file()["rebind"], {})

    def test_a_second_copy_registered_while_account_is_written_takes_the_task_and_pr(self):
        sent = []
        c = self.wired(self.restate(sent))
        second = self.second(c)
        new, run = self.now_on("lead-1"), effects.run

        def registers(*argv, **kwargs):  # Claude Code registers the second copy's conversation during that write
            if argv[:2] == ("ledger", "set") and any(a.startswith("account=") for a in argv):
                new.registered = None
                new.set("idle")
            return run(*argv, **kwargs)
        with mock.patch.object(effects, "run", registers):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual([a[3]["sub"]["conv"] for a in sent if a[2] == "subscribe"], [self.NEW, second])
        self.assertEqual(self.state_file()["rebind"], {})

    def test_a_wait_whose_esc_went_stops_the_first_copy_s_rebind_so_nothing_moves_its_task_after_the_hold(self):
        c = self.wired(self.restate([]))
        self.reopened(c)
        with mock.patch.object(failover, "follow", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")  # it waits on ask #41, then dies before it reads the first copy's rebind
        self.worker(sid(501))  # rex-agents names the first copy's conversation now
        self.decide("approve", "wait")
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        self.assertEqual(self.ledger_calls()[-1][-2:], [f"held_until={RESET}", "account=default"])
        self.assertEqual((self.rebound(), self.state_file()["rebind"]), ([], {}))

    def test_a_wait_whose_pass_dies_once_its_esc_went_stops_the_first_copy_s_rebind_before_the_next_pass_holds_it(self):
        c = self.wired(self.restate([]))
        new = self.reopened(c)
        with mock.patch.object(failover, "follow", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")  # it waits on ask #41, then dies before it reads the first copy's rebind
        self.decide("approve", "wait")
        real = restart.rex_key

        def dies(pane, name):  # the pass dies right after Esc closes the session
            real(pane, name)
            raise KeyboardInterrupt
        with mock.patch.object(restart, "rex_key", dies), self.assertRaises(KeyboardInterrupt):
            self.run_main("--auto")
        self.assertEqual((new.keys[-1], new.state), (("key", "escape"), "gone"))
        self.worker(sid(501))  # rex-agents names the first copy's conversation now
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        self.assertEqual(self.ledger_calls()[-1][-2:], [f"held_until={RESET}", "account=default"])
        self.assertEqual((self.rebound(), self.state_file()["rebind"]), ([], {}))

    def test_a_moved_lead_s_rebind_lets_its_pr_s_end_close_its_task(self):
        """failover's rebind chained into deliver's close path: the PR's end notice goes to its owner, and cos close
        runs only for a close from the conversation the task and its rex-agents record both name."""
        (self.bin / "cos-close").write_text(STUB)
        (self.bin / "cos-close").chmod(0o755)
        self.wired(self.restate([]))
        with mock.patch.object(deliver, "CLOSE", self.bin / "cos-close"):
            owner = self.call("PR", self.PR, "get")["owner"]
            self.worker(sid(501))  # the copy runs as NEW, which rex-agents records, before failover follows it
            self.assertEqual(deliver.closing(self.PR, owner, "delivered", None)[0], "failed", "OLD may not close it")
            self.copy()
            _, out = self.run_main("--auto")
            self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
            (written,) = self.rebound()  # the ledger applies what remember_worker set
            self.tasks[0]["fields"].update(a.split("=", 1) for i, a in enumerate(written)
                                           if "=" in a and written[i - 1] not in ("--if", "--as"))
            owner = self.call("PR", self.PR, "get")["owner"]
            self.assertEqual(owner, self.NEW)
            result, why, item = deliver.closing(self.PR, owner, "delivered", None)
        self.assertEqual((result, item), ("delivered", None), why)
        (close,) = self.calls("cos-close")
        self.assertEqual((close["argv"], close["ledger"]), (["cos-close", "t1"], str(self.ledger)))

    def test_a_rebind_whose_task_closed_is_dropped(self):
        self.copied(self.restate([]), rewritten=False)
        self.tasks[0]["state"] = "done"
        self.worker(sid(501))
        _, out = self.run_main("--auto")
        self.assertEqual((self.state_file()["rebind"], self.rebound()), ({}, []))
        self.assertNotIn("follow it", out)


    def test_a_rebind_whose_process_then_runs_another_conversation_writes_nothing_and_pops_up_once(self):
        sent = []
        self.copied(self.restate(sent), rewritten=False)  # its PR take and its task wait on rex-agents
        self.assertEqual((sent, self.state_file()["rebind"][sid(1)]["took"]), ([], None))
        popped, other = len(self.popups), f"claude-code:{sid(77)}"
        new = self.now_on("lead-1")
        new.resume(sid(77))  # /resume of another task's conversation in that process, which rex-agents records
        self.worker(sid(77))
        _, out = self.run_main("--auto")
        self.assertEqual([c for c in self.ledger_calls() if f"lead_conversation={other}" in c], [])
        self.assertEqual((sent, self.state_file()["rebind"]), ([], {}), "no take, and the rebind stops")
        self.assertIn(f"lead-1: its task no longer follows it: its process runs {other} now, not {self.NEW}, the "
                      "conversation its copy continued in", out)
        (text,) = self.popups[popped:]
        self.assertIn("task t1 in cos-x follow neither", text)
        self.run_main("--auto")
        self.assertEqual((len(self.popups[popped:]), sent), (1, []))
        self.assertEqual([c for c in self.ledger_calls() if f"lead_conversation={other}" in c], [])


    def takes(self, sent):
        """Each conversation a PR take named, in turn."""
        return [a[3]["sub"]["conv"] for a in sent if a[2] == "subscribe"]

    def test_a_usage_cap_menu_arms_no_replacement_so_a_branch_its_process_runs_after_takes_nothing(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()  # NEW, pinned, its task and PR follow it
        os.environ["STUB_FAIL"] = "account="
        self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        new = self.now_on("lead-1")
        late = Path(self.work) / "projects" / SLUG / f"{sid(88)}.jsonl"
        shutil.copyfile(new.log, late)  # a branch of the conversation moved, made by no copy dialog cos saw
        new.show("usage-cap-dialog")
        self.run_main("--auto")
        new.dialog, new.sid, new.log = None, sid(88), late  # /resume of that branch in its process
        new.set("idle")
        self.worker(sid(88))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(self.takes(sent), [self.NEW], "none for it")
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation=claude-code:{sid(88)}" in x], [])

    def test_a_branch_that_existed_before_the_move_takes_neither_the_task_nor_the_pr(self):
        sent = []
        early = Path(self.work) / "projects" / SLUG / f"{sid(88)}.jsonl"
        early.parent.mkdir(parents=True)
        shutil.copyfile(FIX / "cap.transcript.jsonl", early)  # an earlier copy, with the cap record cos moves for
        self.on_resume = None  # it comes back on its prompt
        os.environ["STUB_FAIL"] = "account="
        self.wired(self.restate(sent))
        del os.environ["STUB_FAIL"]
        new = self.now_on("lead-1")
        new.sid, new.log = sid(88), early  # /resume of that earlier copy in its process
        new.set("idle")
        self.worker(sid(88))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(sent, [], "no take for it")
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation=claude-code:{sid(88)}" in x], [])

    def test_a_copy_claude_code_writes_in_another_projects_directory_there_takes_the_task_and_pr(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        new = self.now_on("lead-1")
        elsewhere = Path(self.work) / "projects" / "-tmp-elsewhere" / new.log.name  # its cwd's, say
        elsewhere.parent.mkdir()
        new.log = new.log.rename(elsewhere)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual(self.takes(sent), [self.NEW])

    def test_a_copy_whose_id_names_two_transcripts_waits_though_the_one_in_its_own_project_holds_the_cap(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        new = self.now_on("lead-1")
        new.cwd = "/tmp/proj"  # its project directory, SLUG, holds its transcript: the copy, with the cap record
        new.set("idle")
        other = Path(self.work) / "projects" / "-tmp-aaa" / new.log.name  # another history of that id, with no cap
        other.parent.mkdir()
        other.write_text(json.dumps({"type": "user", "uuid": "turn-1", "sessionId": new.sid,
                                     "message": {"role": "user", "content": "hi"}}) + "\n")
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"lead-1: waits: it runs {self.NEW} on ~/.claude-work, whose transcript does not tell cos yet", out)
        self.assertEqual((self.takes(sent), list(self.state_file()["pending"])), ([], [sid(1)]), "no take")
        self.assertEqual([x for x in self.ledger_calls() if "lead_conversation=" in x], [])

    def test_a_copy_whose_id_names_two_files_alike_waits(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        new = self.now_on("lead-1")  # its registry names no cwd
        other = Path(self.work) / "projects" / "-tmp-aaa" / new.log.name
        other.parent.mkdir()
        shutil.copyfile(new.log, other)
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"lead-1: waits: it runs {self.NEW} on ~/.claude-work, whose transcript does not tell cos yet", out)
        self.assertEqual((self.takes(sent), list(self.state_file()["pending"])), ([], [sid(1)]))

    def test_a_link_to_its_copy_s_project_directory_or_a_directory_named_as_its_transcript_is_no_second_file(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        projects, name = Path(self.work) / "projects", self.now_on("lead-1").log.name
        (projects / "-tmp-linked").symlink_to(projects / SLUG)  # its transcript again, under a second path
        (projects / "-tmp-aaa" / name).mkdir(parents=True)  # a directory named as its transcript
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)
        self.assertEqual(self.takes(sent), [self.NEW])

    def test_a_branch_there_before_the_move_in_another_projects_directory_takes_neither_the_task_nor_the_pr(self):
        sent = []
        early = Path(self.work) / "projects" / "-tmp-elsewhere" / f"{sid(88)}.jsonl"
        early.parent.mkdir(parents=True)
        shutil.copyfile(FIX / "cap.transcript.jsonl", early)  # an earlier copy, with the cap record cos moves for
        self.on_resume = None  # it comes back on its prompt
        os.environ["STUB_FAIL"] = "account="
        self.wired(self.restate(sent))
        del os.environ["STUB_FAIL"]
        new = self.now_on("lead-1")
        new.sid, new.log = sid(88), early  # /resume of that earlier copy in its process
        new.set("idle")
        self.worker(sid(88))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(sent, [], "no take for it")
        self.assertEqual([x for x in self.ledger_calls() if f"lead_conversation=claude-code:{sid(88)}" in x], [])

    def test_a_resume_of_a_copy_pinned_before_once_its_copy_dialog_opens_again_takes_nothing_back(self):
        sent = []
        c = self.wired(self.restate(sent))
        new = self.reopened(c)
        self.run_main("--auto")  # its copy dialog again
        new.by_hand("Copy to", "Continue")  # the second copy
        second = f"claude-code:{new.sid}"
        os.environ["STUB_FAIL"] = "account="
        self.run_main("--auto")
        new.sid, new.log = c.sid, Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"
        new.show("copy-dialog")  # its copy dialog once more
        self.run_main("--auto")
        del os.environ["STUB_FAIL"]
        new.dialog, new.sid, new.log = None, sid(501), Path(self.work) / "projects" / SLUG / f"{sid(501)}.jsonl"
        new.set("idle")  # /resume of the first copy in its process
        self.worker(sid(501))
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertEqual(self.takes(sent), [], "neither copy's rex-agents record named it")
        self.assertEqual(self.rebound(), [])

    def test_an_unreadable_registry_while_a_second_copy_is_expected_takes_nothing_and_keeps_the_rebind(self):
        sent = []
        c = self.wired(self.restate(sent))
        second = self.second(c)
        self.run_main("--auto")  # moved; its rebind expects the second copy
        self.worker(sid(501))  # rex-agents names the first copy again
        with mock.patch.object(restart, "registry", lambda pid, config=None: None):
            _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: cos reads no registry entry", out)
        self.assertEqual((self.takes(sent), self.state_file()["rebind"][c.sid]["expect"]), ([self.NEW], True))
        new = self.now_on("lead-1")
        new.registered = None  # Claude Code registers the second copy's conversation
        new.set("idle")
        self.worker(new.sid)
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual(self.takes(sent), [self.NEW, second])

    def test_a_copy_whose_transcript_is_empty_when_read_keeps_its_move_until_it_reads(self):
        sent = []
        self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        new = self.now_on("lead-1")
        written = new.log.read_bytes()
        new.log.write_bytes(b"")  # Claude Code made the copy's transcript, and has written nothing in it yet
        _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"lead-1: waits: it runs {self.NEW} on ~/.claude-work, whose transcript does not tell cos yet "
                      "whether it is a copy", out)
        new.log.write_bytes(written)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {self.NEW}", out)

    def test_a_second_copy_whose_cap_record_is_half_written_keeps_the_rebind_until_it_reads(self):
        sent = []
        c = self.wired(self.restate(sent))
        second = self.second(c)
        self.run_main("--auto")  # moved; its rebind expects the second copy
        new = self.now_on("lead-1")
        written = new.log.read_bytes()
        new.log.write_bytes(written[:written.index(b"\n", written.index(CAP.encode())) - 10])  # cut in its cap record
        new.registered = None  # Claude Code registers the second copy's conversation
        new.set("idle")
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task waits to follow it to {self.NEW}: the transcript of {second}, the "
                      "conversation its process runs now, does not tell cos yet whether it is a copy", out)
        self.assertEqual((self.takes(sent), list(self.state_file()["rebind"])), ([self.NEW], [c.sid]))
        new.log.write_bytes(written)
        _, out = self.run_main("--auto")
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)

    def test_a_copy_dialog_the_read_after_the_account_write_sees_lets_the_copy_made_there_take_the_task_and_pr(self):
        sent = []
        c = self.wired(self.restate(sent))
        self.worker(sid(501))
        self.copy()
        new, run = self.now_on("lead-1"), effects.run

        def reopened(*argv, **kwargs):  # /resume of the conversation moved in that process while account= is written
            got = run(*argv, **kwargs)
            if argv[:2] == ("ledger", "set") and any(a.startswith("account=") for a in argv):
                new.sid, new.log = c.sid, Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"
                new.show("copy-dialog")
            return got
        with mock.patch.object(effects, "run", reopened):
            _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        new.by_hand("Copy to", "Continue")  # the human copies it again before the next pass
        second = f"claude-code:{new.sid}"
        self.worker(new.sid)
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: its task and {self.PR}'s wakes follow it to {second}", out)
        self.assertEqual(self.takes(sent), [second])

    def test_a_copy_dialog_that_opens_while_cos_reads_a_branch_s_transcript_holds_back_its_move(self):
        self.lag = True
        c = self.wired(self.restate([]))
        self.worker(sid(501))
        self.copy()  # Claude Code registers the copy as the conversation moved, for now
        self.run_main("--auto")
        self.t += failover.SAME_S
        new, run, real = self.now_on("lead-1"), effects.run, failover.branch

        def registers(*argv, **kwargs):  # Claude Code registers the copy's conversation during the account write
            if argv[:2] == ("ledger", "set") and any(a.startswith("account=") for a in argv):
                new.registered = None
                new.set("idle")
            return run(*argv, **kwargs)

        def reopens(p, conv):  # its process reopens the conversation moved on its copy dialog while cos reads
            new.sid, new.log = c.sid, Path(self.work) / "projects" / SLUG / f"{c.sid}.jsonl"
            new.show("copy-dialog")
            return real(p, conv)
        with mock.patch.object(effects, "run", registers), mock.patch.object(failover, "branch", reopens):
            _, out = self.run_main("--auto")
        self.assertNotIn("moved", out)
        self.assertIn(f"lead-1: waits: read once more, its pane no longer shows it running {self.NEW} on "
                      "~/.claude-work", out)
        self.assertEqual((list(self.state_file()["pending"]), self.state_file()["notices"]), ([c.sid], []))

    def test_a_closed_session_whose_decision_cannot_be_read_stays_pending_until_its_hold_is_written(self):
        c = self.lead(1)
        self.run_main("--auto")
        self.decide("approve", "wait")
        os.environ["STUB_FAIL"] = "held_until="
        self.run_main("--auto")  # Esc closed it, and its hold failed
        del os.environ["STUB_FAIL"]
        with mock.patch.object(failover.ideas, "committed", side_effect=OSError("unreadable")):
            _, out = self.run_main("--auto")
        self.assertIn("lead-1: waits: its session closed, and the human's decision on its ask #41 cannot be read", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])
        _, out = self.run_main("--auto")
        self.assertIn("lead-1: closed: the human chose to wait (ask #41)", out)
        self.assertEqual(self.state_file()["pending"], {})

    def test_a_cap_record_whose_uuid_is_no_string_holds_back_its_own_session_and_no_other(self):
        c = self.lead(1)
        self.with_reset(c, uuid=12345)
        self.lead(2)
        self.run_main("--auto")
        self.decide("approve", "copy")
        self.run_main("--auto")
        self.copy("lead-1")
        self.copy("lead-2")
        _, out = self.run_main("--auto")
        self.assertIn("lead-2: moved from default to ~/.claude-work", out)
        self.assertIn(f"lead-1: waits: it runs claude-code:{sid(501)} on ~/.claude-work, whose transcript does not "
                      "tell cos yet whether it is a copy", out)
        self.assertEqual(list(self.state_file()["pending"]), [c.sid])


class Askers(World):
    """A ledger's asker on the capped default account, in its Rex pane beside a chief on ~/.claude-work: asker.json
    records its pid, its start, its conversation and that pane. SIGTERM ends it as Claude Code exits; asker.open_pane
    is faked, its fresh asker (pid 301) recording itself in asker.json on the config it was opened on, or on fresh_on,
    unless launches is false, and registering its conversation with Claude Code there, unless registers is false; Rex
    has every pane."""

    def setUp(self):
        super().setUp()
        self.chief(account=self.work, transcript=None)
        self.asker = Claude(self, 300, 30, "default", "asker", kind="asker")
        self.claudes.append(self.asker)
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 300, "start": "s"}], "conv": sid(30),
                                                            "pane": "block:300", "cwd": "/repo", "config": None}))
        self.signals, self.opened, self.exits, self.launches, self.fresh_on = [], [], True, True, "asked"
        self.registers = True

        def kill(pid, sig):
            if pid != 300:
                raise AssertionError(f"os.kill({pid}, {sig}): no process here but the asker's, pid 300, may be "
                                     "signalled")
            self.signals.append(sig)
            if self.exits:
                (self.config("default") / "sessions" / "300.json").unlink()
                self.asker.state = self.asker.on_exit
        def open_pane(ledger, block, cwd, config):
            self.opened.append((ledger, block, cwd, config))
            if self.launches:
                self.reused[301], on = "s", config if self.fresh_on == "asked" else self.fresh_on
                (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 301, "start": "s"}], "conv": "q2",
                                                                    "pane": "block:new", "cwd": cwd, "config": on}))
                if self.registers:
                    reg = self.config(on or "default") / "sessions" / "301.json"
                    reg.write_text(json.dumps({"pid": 301, "sessionId": "q2", "status": "idle"}))
            return "block:new", "opened"
        for p in (mock.patch.object(failover.asker, "lstart", lambda pid, timeout=None: identities.lstart(pid)),
                  mock.patch.object(os, "kill", kill),
                  mock.patch.object(failover.asker, "open_pane", open_pane),
                  mock.patch.object(failover.leadpane, "view", lambda target: {"session_id": "session:s"})):
            p.start()
            self.addCleanup(p.stop)

    def test_a_capped_asker_is_stopped_once_idle_or_shell_and_a_fresh_one_opens_on_the_next_account(self):
        self.asker.set("busy")
        _, out = self.run_main("--auto")
        self.assertEqual((self.signals, self.opened), ([], []))
        self.assertIn("cos-x asker: waits: mid-turn", out)
        self.asker.set("shell")  # its cos asker --wait runs in the background
        _, out = self.run_main("--auto")
        self.assertEqual(self.signals, [signal.SIGTERM])
        self.assertEqual(self.opened, [(str(self.ledger), "block:109", "/repo", self.work)])
        self.assertIn("cos-x asker: moved from default to ~/.claude-work: stopped it (SIGTERM) and opened a fresh one "
                      "in block:new", out)
        self.assertEqual(self.asker.keys, [], "no /exit, no key")
        self.assertEqual((self.calls("ledger"), self.calls("rex-agents"), self.popups), ([], [], []), "no ask")
        self.assertFalse((Path(self.work) / "projects").exists(), "no transcript copied")
        self.assertEqual(self.state_file()["pending"], {})

    def test_one_ended_by_its_sigterm_while_ps_cannot_be_read_gets_its_fresh_asker_once_its_entry_and_pane_show_it(
            self):
        self.asker.set("shell")
        self.reused[300] = None  # ps reads nothing for its pid once it ended
        self.asker.on_exit = "shell"  # its registry entry goes, and its pane shows its shell
        _, out = self.run_main("--auto")
        self.assertEqual(self.signals, [signal.SIGTERM], "one signal")
        self.assertEqual(self.opened, [(str(self.ledger), "block:109", "/repo", self.work)])
        self.assertIn("cos-x asker: moved from default to ~/.claude-work", out)
        self.assertNotIn("stopping", self.state_file())

    def test_one_ended_by_its_sigterm_while_ps_cannot_be_read_gets_its_fresh_asker_once_rex_finds_its_block_no_more(
            self):
        self.asker.set("shell")
        self.reused[300] = None  # ps reads nothing for its pid once it ended
        self.asker.on_exit = "gone"  # its registry entry goes, and Rex closes its block, naming it not found
        _, out = self.run_main("--auto")
        self.assertEqual(self.signals, [signal.SIGTERM], "one signal")
        self.assertEqual(self.opened, [(str(self.ledger), "block:109", "/repo", self.work)])
        self.assertIn("cos-x asker: moved from default to ~/.claude-work", out)
        self.assertEqual(self.popups, [])

    def test_one_whose_pid_another_process_takes_while_its_move_is_saved_gets_no_signal(self):
        self.asker.set("shell")
        real = revive.os.replace

        def replace(src, dst):  # the asker exits and its pid is reused while failover.json is written
            real(src, dst)
            if Path(dst).name == "failover.json" and self.asker.sid in json.loads(Path(dst).read_text())["moved"]:
                self.asker.start = "a later start"
        with mock.patch.object(revive.os, "replace", replace):
            code, out = self.run_main("--auto")
        self.assertEqual((code, self.signals, self.opened), (0, [], []))
        self.assertIn("cos-x asker: waits: no SIGTERM went: pid 300 no longer runs the process cos found", out)
        self.assertNotIn("moved", out)
        self.assertEqual(self.state_file()["moved"], {})

    def test_one_another_asker_replaced_after_cos_found_it_gets_no_signal(self):
        self.asker.set("shell")
        view = failover.leadpane.view

        def replaced(target):  # between discovery and the signal: the same pid, another start and conversation
            self.asker.start = "s2"
            (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 300, "start": "s2"}], "conv": "q-new",
                                                                "pane": "block:300", "cwd": "/repo", "config": None}))
            return view(target)
        with mock.patch.object(failover.leadpane, "view", replaced):
            _, out = self.run_main("--auto")
        self.assertEqual((self.signals, self.opened, self.state_file()["moved"]), ([], [], {}))
        self.assertIn("cos-x asker: waits: asker.json no longer records the asker cos found, pid 300", out)

    def test_one_whose_signal_fails_is_not_recorded_moved(self):
        self.asker.set("shell")

        def gone(pid, sig):
            raise ProcessLookupError(3, "No such process")
        with mock.patch.object(os, "kill", gone):
            code, out = self.run_main("--auto")
        self.assertEqual((code, self.opened, self.state_file()["moved"]), (0, [], {}))
        self.assertIn("cos-x asker: waits: no SIGTERM went: [Errno 3] No such process", out)
        self.assertNotIn("moved", out)

    def test_one_that_outlives_its_sigterm_pops_up_the_human_and_opens_nothing(self):
        self.exits = False
        code, out = self.run_main()
        self.assertEqual((code, self.signals, self.opened), (1, [signal.SIGTERM], []))
        self.assertIn("nothing shows it exited 30 s after its SIGTERM", self.popups[0])
        self.assertIn("cos-x asker: failed: nothing shows it exited 30 s after its SIGTERM", out)

    def test_one_beside_a_codex_chief_moves_beside_its_pane(self):
        self.asker.set("shell")
        self.reused[500] = "s"  # the Codex chief's process: no Claude Code registry names it
        (self.ledger / "chief.json").write_text(json.dumps({
            "procs": [{"pid": 500, "start": "s", "pane": "block:500", "session": None, "config": None}],
            "conv": "codex-thread", "harness": "codex", "pane": "block:500", "cwd": "/repo", "args": []}))
        _, out = self.run_main("--auto")
        self.assertEqual(self.opened, [(str(self.ledger), "block:500", "/repo", self.work)])
        self.assertIn("cos-x asker: moved from default to ~/.claude-work", out)

    def test_one_whose_fresh_asker_never_records_itself_is_not_said_moved(self):
        self.asker.set("shell")
        self.launches = False  # its pane opened, and cos asker failed in it
        code, out = self.run_main()
        self.assertEqual((code, self.signals), (1, [signal.SIGTERM]))
        self.assertIn("cos-x asker: failed: opened its pane block:new, but no asker on ~/.claude-work recorded itself "
                      "within 30 s", out)
        self.assertNotIn("moved", out)
        (text,) = self.popups
        self.assertIn("no asker on ~/.claude-work recorded itself in asker.json", text)

    def test_one_whose_fresh_asker_claude_code_never_registers_is_not_said_moved(self):
        self.asker.set("shell")
        self.registers = False  # asker.json records it, but its exec never ran Claude Code
        code, out = self.run_main()
        self.assertEqual((code, self.signals), (1, [signal.SIGTERM]))
        self.assertIn("no asker on ~/.claude-work recorded itself within 30 s", out)
        self.assertNotIn("moved", out)

    def test_one_whose_fresh_asker_runs_on_another_account_is_not_said_moved(self):
        self.asker.set("shell")
        self.fresh_on = None  # a reused pane's shell ran it on the default account
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("no asker on ~/.claude-work recorded itself within 30 s", out)
        self.assertNotIn("moved", out)

    def test_one_whose_fresh_asker_finds_another_running_says_so_and_opens_none(self):
        self.asker.set("shell")
        with mock.patch.object(failover.asker, "open_pane", lambda ledger, block, cwd, config: (None, "running")):
            code, out = self.run_main("--auto")
        self.assertEqual((code, self.signals), (0, [signal.SIGTERM]))
        self.assertIn("cos-x asker: stopped it (SIGTERM) on default, but asker.json records another asker that runs, so "
                      "cos opened none on ~/.claude-work", out)
        self.assertNotIn("None", out)
        self.assertNotIn("moved", out)


if __name__ == "__main__":
    unittest.main()
