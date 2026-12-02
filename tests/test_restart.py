"""`cos restart-stale` (cos/bin/restart.py): which sessions run a stale Claude Code, when one is safe to restart, and
the keys it types. Rex, the Claude session registry, Reason, the ledgers and the clock are faked; nothing real runs."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import deliver  # noqa: E402
import effects  # noqa: E402
import identities  # noqa: E402
import restart  # noqa: E402
import review_queue  # noqa: E402

REAL_REGISTRY = restart.registry
REAL_TRANSCRIPT = restart.transcript

OLD, NEW = "2.1.332", "2.1.333"
RULE = "─" * 58 + " lead-a ─"
STATUS_LINES = ["─" * 80, "  Haiku 5.5 (low) cos [feat/x] 5306168  personal", "  -- INSERT -- ⏵⏵ bypass permissions on"]
RC_REFUSAL = ("  ⎿  Can't restart while Remote Control is connected. To use the installed version, exit and start Claude "
              "Code again, then run /resume.")
# Claude Code 2.1.334's reply to /restart in a session launched with --append-system-prompt-file (2026-12-02)
PINNED = ("Can't switch to the new version from inside this session — it has restrictions a restart can't carry over "
          "(launch flags: a custom system prompt, a tool allowlist, or restricted settings). Nothing was changed; exit "
          "and start claude again for the new version (add --continue to return to this conversation).")


class Claude:
    """One Claude Code session in a Rex pane, as the experiments saw it: its registry entry, its screen, and what each
    key does to them."""

    def __init__(self, pid=101, status="idle", idle_s=600, rc=True, version=OLD, sid="5e551011-0000-4000-8000-000000000001"):
        self.pid, self.status, self.rc, self.version, self.sid = pid, status, rc, version, sid
        self.idle_since = 1_000_000.0 - idle_s
        self.composer, self.dialog, self.cursor = "", None, 2
        self.mode = "insert"  # vim insert, vim "normal" (2.1.332 draws no label for it), or "plain" (no vim)
        self.has_restart = True  # a build outside the native install root says Unknown command: /restart
        self.pinned = False  # launched with --append-system-prompt-file: /restart refused before Remote Control
        self.width = 170  # a refusal wider than this wraps
        self.rows = None  # the transcript lines the screen has room for; None: all
        self.log = None  # its transcript file, which gets each command's reply
        self.history = ["⏺ OK", "", "✻ Brewed for 1s · done 10:18 AM", ""]
        self.ghost = ""  # Claude Code's dim suggestion on an empty prompt
        self.waiting_for = None
        self.keys = []
        self.after_type = None  # a test's hook: what happens between typing and Enter
        self.restarts = 0
        self.started = 1_796_198_911_447  # the registry's startedAt (ms), which /restart rewrites larger
        self.entered = []  # each line other than a command that Enter sent: a turn's prompt

    def registry(self):
        reg = {"pid": self.pid, "sessionId": self.sid, "name": "lead-a", "startedAt": self.started,
               "version": self.version, "status": self.status, "statusUpdatedAt": int(self.idle_since * 1000),
               "kind": "interactive"}
        if self.waiting_for:
            reg["waitingFor"] = self.waiting_for
        if self.rc:
            reg["bridgeSessionId"] = "session_01abc"
        return reg

    def screen(self):
        if self.dialog == "permission":
            body = ["Bash command", "  touch /tmp/x", "Do you want to proceed?", "❯ 1. Yes", "  2. No",
                    "Esc to cancel · Tab to amend", RULE]
            return "\n".join(["⏺ working"] + body) + "\n"
        if self.dialog == "rc":
            items = ["Disconnect this session", "Show QR code   Scan with your phone to open this session", "Continue"]
            rows = [("  ❯ " if i == self.cursor else "    ") + t for i, t in enumerate(items)]
            return "\n".join(["▔" * 80, "  Remote Control", "", "  This session is available in the Claude app.", "",
                              *rows, "", "  ↑/↓ to navigate · Enter to select · Esc to close"]) + "\n"
        first, *more = (self.composer or self.ghost).split("\n")
        status = STATUS_LINES[:2] + [STATUS_LINES[2] if self.mode == "insert" else "  ⏵⏵ bypass permissions on"]
        return "\n".join([*self.history[-self.rows if self.rows else 0:], RULE, "❯\xa0" + first, *("  " + m for m in more), *status]) + "\n"

    def vt(self):
        """The VT capture: colored rules, and the suggestion drawn dim, as Claude Code 2.1.332 draws them."""
        text = self.screen()
        if self.dialog is None:
            grey = lambda line: f"\x1b[0m\x1b[38;2;136;136;136m{line}\x1b[0m"
            text = text.replace(RULE + "\n", grey(RULE) + "\n").replace("\n" + STATUS_LINES[0], "\n" + grey(STATUS_LINES[0]))
            if not self.composer and self.ghost:
                text = text.replace("❯\xa0" + self.ghost, f"❯\xa0\x1b[0m\x1b[2m{self.ghost}\x1b[0m")
        return text

    def send(self, text):
        self.keys.append(("send", text))
        if self.dialog is None and self.status in ("idle", "busy", "shell"):
            if self.mode == "normal":  # each key a vim command: o opens a line below in insert mode, the rest is lost
                text = "\n" + text.split("o", 1)[1] if "o" in text else ""
                self.mode = "insert" if text else "normal"
            self.composer += text
            self.ghost = ""
        if self.after_type:
            hook, self.after_type = self.after_type, None
            hook(self)

    def key(self, name):
        self.keys.append(("key", name))
        if self.dialog == "rc":
            if name in ("up", "down"):
                self.cursor = max(0, min(2, self.cursor + (-1 if name == "up" else 1)))
            elif name == "enter":
                self.rc = self.rc and self.cursor != 0
                self.dialog = None
            elif name == "escape":
                self.dialog = None
            return
        if self.dialog == "permission":
            self.dialog, self.status = None, "idle"  # Enter approves, Esc cancels: either answers it
            return
        if name == "backspace" and self.mode != "normal":
            self.composer = self.composer[:-1]
        if name == "enter":
            line, self.composer = self.composer, ""
            if line.startswith("/"):  # Claude Code 2.1.334 records a local command as a user line, no isMeta
                self.record({"type": "user", "timestamp": "2099-01-01T00:00:00.000Z", "message": {
                    "role": "user", "content": f"<command-name>{line}</command-name>\n"
                                               f"<command-message>{line[1:]}</command-message>"}})
            if line == "/remote-control" and self.rc:
                self.dialog, self.cursor = "rc", 2
            elif line == "/restart" and not self.has_restart:
                self.history.append("⏺ Unknown command: /restart")
                self.record({"type": "system", "subtype": "informational", "content": "Unknown command: /restart"})
            elif line == "/restart" and self.pinned:
                self.history += ["❯ /restart", "  ⎿  " + PINNED[:66], "     " + PINNED[66:]]
                self.record({"type": "system", "subtype": "local_command",
                             "content": f"<local-command-stdout>{PINNED}</local-command-stdout>"})
            elif line == "/restart" and self.rc:
                self.history += ["❯ /restart"] + [RC_REFUSAL[i:i + self.width] for i in range(0, len(RC_REFUSAL), self.width)]
                self.record({"type": "system", "subtype": "local_command",
                             "content": f"<local-command-stdout>{RC_REFUSAL.split('⎿', 1)[1].strip()}</local-command-stdout>"})
            elif line == "/restart" and self.status == "idle":
                self.version, self.restarts, self.rc = NEW, self.restarts + 1, True
                self.started += 15_772
            elif line and not line.startswith("/"):
                self.entered.append(line)


    def record(self, entry):
        if self.log:
            with open(self.log, "a") as f:
                f.write(json.dumps(entry) + "\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        env = mock.patch.dict(os.environ, {"COS_STATE": str(self.tmp / "state")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LEDGER_DIR", None)
        self.t = 1_000_000.0
        self.c = Claude()
        self.c.log = self.tmp / "transcript.jsonl"
        self.c.log.write_text("")
        self.pane = {"name": "lead-a", "owner": "0123456789abcdef", "session": "session:s", "block": "block:b"}
        self.told = []
        # The alert's reach: the task a worker leads (none by default), its chief and the human's pop-up.
        self.lead, self.chief, self.popped = None, [], []
        self.chief_ok = self.popup_ok = True
        patches = [
            mock.patch.object(deliver, "lead_of", lambda conv: self.lead),
            mock.patch.object(review_queue, "send_chief", lambda ledger, text: (
                self.chief.append((ledger, text)), (self.chief_ok, "sent to its session"))[1]),
            mock.patch.object(restart, "popup", lambda text: (self.popped.append(text), self.popup_ok)[1]),
            mock.patch.object(restart, "now", lambda: self.t),
            mock.patch.object(restart, "sleep", lambda s: setattr(self, "t", self.t + s)),
            mock.patch.object(restart, "installed", lambda: NEW),
            mock.patch.object(restart, "registry", lambda pid, config=None: self.c.registry() if pid == self.c.pid else None),
            mock.patch.object(restart, "screen", lambda pane: self.c.screen()),
            mock.patch.object(restart, "vt", lambda pane: self.c.vt()),
            mock.patch.object(restart, "rex_send", lambda pane, text: self.c.send(text)),
            mock.patch.object(restart, "rex_key", lambda pane, key: self.c.key(key)),
            mock.patch.object(restart, "foreground", lambda pane: self.c.pid),
            mock.patch.object(restart, "binary", lambda pid: self.c.version if pid == self.c.pid else None),
            mock.patch.object(restart, "vim", lambda pid, config=None: self.c.mode != "plain"),
            mock.patch.object(restart, "transcript", lambda pid, config=None: self.c.log if pid == self.c.pid else None),
            mock.patch.object(effects, "live_workers", lambda env=None: [self.pane]),
            mock.patch.object(effects, "ledgers", lambda: (str(self.tmp / "state"), [])),
            mock.patch.object(restart, "tell", lambda conv, text: (self.told.append((conv, text)), True)[1]),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def restart(self, s=None):
        """The stale pass's restart of s, the pane's session by default, onto NEW."""
        s = s or restart.session(self.c.registry(), self.pane, "worker")
        return restart.restart(s, restart.onto(s["pid"], NEW), f"on {NEW}")

    def run_main(self, *argv):
        with redirect_stdout(io.StringIO()) as out:
            code = restart.main(list(argv))
        return code, out.getvalue()


class Verdict(Base):
    def s(self, **kw):
        c = Claude(**kw)
        return restart.session(c.registry(), self.pane, "worker")

    def test_a_session_on_the_installed_version_is_current(self):
        self.assertEqual(restart.verdict(self.s(version=NEW), NEW, self.t), "current")

    def test_busy_shell_and_waiting_wait_and_say_why(self):
        for status, why in (("busy", "mid-turn"), ("shell", "background shell or Monitor"), ("waiting", "waits on a human")):
            got = restart.verdict(self.s(status=status), NEW, self.t)
            self.assertTrue(got.startswith("wait") and why in got, (status, got))

    def test_idle_restarts_only_after_the_idle_window(self):
        self.assertTrue(restart.verdict(self.s(idle_s=restart.IDLE_S - 1), NEW, self.t).startswith("wait"))
        self.assertEqual(restart.verdict(self.s(idle_s=restart.IDLE_S), NEW, self.t), "restart")

    def test_an_unknown_status_waits(self):
        self.assertTrue(restart.verdict(self.s(status="dreaming"), NEW, self.t).startswith("wait"))

    def test_a_chief_is_told_never_restarted(self):
        c = Claude()
        self.assertEqual(restart.verdict(restart.session(c.registry(), None, "chief"), NEW, self.t), "tell")

    def test_idle_with_no_time_waits(self):
        reg = Claude().registry()
        del reg["statusUpdatedAt"]
        self.assertTrue(restart.verdict(restart.session(reg, self.pane, "worker"), NEW, self.t).startswith("wait"))

    def test_no_installed_version_restarts_nothing(self):
        self.assertEqual(restart.verdict(self.s(), None, self.t), "current")


class Screen(unittest.TestCase):
    def test_the_prompt_line_is_the_line_between_the_last_two_rules(self):
        self.assertEqual(restart.prompt_line(Claude().screen()), "")
        c = Claude()
        c.composer = "/restart"
        self.assertEqual(restart.prompt_line(c.screen()), "/restart")

    def test_no_prompt_line_while_a_dialog_is_open(self):
        c = Claude()
        c.dialog = "permission"
        self.assertIsNone(restart.prompt_line(c.screen()))
        c.dialog = "rc"
        self.assertIsNone(restart.prompt_line(c.screen()))


class Dim(unittest.TestCase):
    # The prompt region of a real 2.1.332 pane, captured with `rex capture --format=vt` after a turn.
    REAL = ("\x1b[0m\x1b[38;2;136;136;136m" + "─" * 58 + " cos-stale-scratch-5 ─\x1b[0m\n"
            "❯\xa0\x1b[0m\x1b[2mrun it again\x1b[0m\n"
            "\x1b[0m\x1b[38;2;136;136;136m" + "─" * 80 + "\x1b[0m\n"
            "\x1b[2C\x1b[0m\x1b[38;2;153;153;153m-- INSERT --\x1b[0m\n")

    def test_a_dim_suggestion_is_not_typed_text_and_a_truecolor_rule_is_not_dim(self):
        self.assertEqual(restart.prompt_line(self.REAL.replace("\x1b[2m", "\x1b[1m")), None)  # raw VT is no screen
        self.assertEqual(restart.prompt_line(restart.undim(self.REAL)), "")
        self.assertEqual(restart.prompt_line(restart.undim(self.REAL.replace("\x1b[2m", ""))), "run it again")

    def test_cursor_forward_is_spaces(self):
        self.assertEqual(restart.undim("a\x1b[3Cb\x1b[0m"), "a   b")

    def test_private_mode_and_osc_sequences_are_not_text(self):
        self.assertEqual(restart.undim("\x1b[?25l❯ hi\x1b[?25h\x1b]0;title\x07"), "❯ hi")


class Alive(unittest.TestCase):
    def test_a_process_is_alive_by_the_start_cos_chief_records_and_an_empty_start_never_is(self):
        me = identities.lstart(os.getpid())  # what cos chief records in chief.json
        self.assertTrue(me)
        self.assertTrue(restart.alive(os.getpid(), me))
        gone = subprocess.Popen(["true"])
        gone.wait()
        self.assertFalse(restart.alive(gone.pid, me))
        # ps prints nothing for a pid it does not find; a chief that could not read ps at launch records "".
        self.assertEqual(identities.lstart(gone.pid), "")
        self.assertFalse(restart.alive(gone.pid, ""))


class Homes(Base):
    def test_a_lead_under_cos_lead_config_is_found(self):
        leads = self.tmp / "leads-config"
        (leads / "sessions").mkdir(parents=True)
        (leads / "sessions" / "101.json").write_text(json.dumps(self.c.registry()))
        with mock.patch.dict(os.environ, {"COS_LEAD_CONFIG": str(leads), "HOME": str(self.tmp / "home")}), \
                mock.patch.object(restart, "registry", REAL_REGISTRY):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            self.assertEqual(restart.registry(101)["sessionId"], self.c.sid)
            self.assertIsNone(restart.registry(102))

    def test_a_session_on_another_account_is_found_and_its_transcript_is_that_accounts_copy(self):
        home = self.tmp / "home"
        work = home / ".claude-work"
        (work / "sessions").mkdir(parents=True)
        (work / ".claude.json").write_text("{}")
        (work / "sessions" / "101.json").write_text(json.dumps(self.c.registry()))
        live, left = (h / "projects" / "-p" / f"{self.c.sid}.jsonl" for h in (work, home / ".claude"))
        for path in (left, live):  # cos failover leaves a copy in the account it moved the session from
            path.parent.mkdir(parents=True)
            path.write_text("{}\n")
        with mock.patch.dict(os.environ, {"HOME": str(home)}), mock.patch.object(restart, "registry", REAL_REGISTRY), \
                mock.patch.object(restart, "transcript", REAL_TRANSCRIPT):
            for key in ("CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG"):
                os.environ.pop(key, None)
            self.assertEqual(restart.registry(101)["sessionId"], self.c.sid)
            self.assertEqual(restart.transcript(101), live)
            self.assertIsNone(restart.transcript(102))

    def test_a_lead_on_a_claude_dash_account_is_found_with_its_transcript(self):
        # cos start --account work: the registry and transcript under ~/.claude-work, which no variable names.
        work = self.tmp / "home" / ".claude-work"
        (work / "sessions").mkdir(parents=True)
        (work / ".claude.json").write_text("{}")
        (work / "sessions" / "101.json").write_text(json.dumps(self.c.registry()))
        log = work / "projects" / "-wt" / f"{self.c.sid}.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("{}\n")
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home")}), \
                mock.patch.object(restart, "registry", REAL_REGISTRY), \
                mock.patch.object(restart, "transcript", REAL_TRANSCRIPT):
            for k in ("CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG"):
                os.environ.pop(k, None)
            self.assertEqual(restart.registry(101)["sessionId"], self.c.sid)
            self.assertEqual(restart.transcript(101), log)


class Typing(Base):
    def test_a_dim_suggestion_on_the_prompt_is_typed_over(self):
        self.c.rc, self.c.ghost = False, "run it again"
        self.assertTrue(restart.type_command(self.pane, self.c.pid, "/restart")[0])
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])

    def test_typed_after_one_idle_check_and_entered_after_another(self):
        self.c.rc = False
        self.assertEqual(restart.type_command(self.pane, self.c.pid, "/restart")[0], True)
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])

    def test_a_busy_session_gets_no_key(self):
        self.c.status = "busy"
        ok, why, keyed = restart.type_command(self.pane, self.c.pid, "/restart")
        self.assertFalse(ok)
        self.assertEqual(self.c.keys, [])

    def test_a_dialog_opening_between_the_checks_gets_no_enter_and_no_other_key(self):
        def dialog(c):
            c.dialog, c.status, c.waiting_for = "permission", "waiting", "permission prompt"
        self.c.after_type = dialog
        ok, why, keyed = restart.type_command(self.pane, self.c.pid, "/restart")
        self.assertFalse(ok)
        self.assertIn("waiting", why)
        self.assertEqual(self.c.keys, [("send", "/restart")])
        self.assertEqual(self.c.dialog, "permission")  # still open, unanswered

    def test_a_turn_starting_between_the_checks_gets_no_enter(self):
        self.c.after_type = lambda c: setattr(c, "status", "busy")
        self.assertFalse(restart.type_command(self.pane, self.c.pid, "/restart")[0])
        self.assertEqual(self.c.keys, [("send", "/restart")])

    def test_an_unreadable_vt_capture_gets_no_key(self):
        with mock.patch.object(restart, "vt", lambda pane: ""):
            ok, why, keyed = restart.type_command(self.pane, self.c.pid, "/restart")
        self.assertEqual((ok, keyed, self.c.keys), (False, False, []))

    def test_a_prompt_holding_other_text_is_not_typed_into(self):
        self.c.composer = "half a thought"
        self.assertFalse(restart.type_command(self.pane, self.c.pid, "/restart")[0])
        self.assertEqual(self.c.keys, [])

    def test_its_own_text_left_by_an_earlier_stop_is_entered_not_typed_again(self):
        self.c.rc, self.c.composer = False, "/restart"
        self.assertTrue(restart.type_command(self.pane, self.c.pid, "/restart")[0])
        self.assertEqual(self.c.keys, [("key", "enter")])

    def test_vim_normal_mode_gets_no_key(self):
        screen = self.c.screen().replace("-- INSERT --", "-- NORMAL --")
        with mock.patch.object(restart, "screen", lambda pane: screen):
            self.assertFalse(restart.type_command(self.pane, self.c.pid, "/restart")[0])
        self.assertEqual(self.c.keys, [])

    def test_vim_normal_mode_as_claude_draws_it_with_no_label_gets_no_key(self):
        # Fault B: typed in normal mode, /remote-control left te-control on a second line (2026-12-01).
        self.c.mode = "normal"
        ok, why, keyed = restart.type_command(self.pane, self.c.pid, "/remote-control")
        self.assertEqual((ok, keyed, self.c.keys, self.c.composer), (False, False, [], ""))
        self.assertIn("vim normal mode", why)

    def test_an_insert_label_in_the_transcript_is_not_the_mode(self):
        self.c.mode = "normal"
        self.c.history.append("  -- INSERT -- ⏵⏵ bypass permissions on  (a capture quoted in a reply)")
        self.assertFalse(restart.type_command(self.pane, self.c.pid, "/remote-control")[0])
        self.assertEqual(self.c.keys, [])

    def test_a_normal_label_gets_no_key_even_without_vim_settings(self):
        self.c.mode = "plain"
        screen = self.c.screen().replace("⏵⏵ bypass permissions on", "-- NORMAL -- ⏵⏵ bypass permissions on")
        with mock.patch.object(restart, "screen", lambda pane: screen):
            self.assertFalse(restart.type_command(self.pane, self.c.pid, "/restart")[0])
        self.assertEqual(self.c.keys, [])

    def test_a_prompt_without_vim_needs_no_insert_label(self):
        self.c.mode, self.c.rc = "plain", False
        self.assertTrue(restart.type_command(self.pane, self.c.pid, "/restart")[0])
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])

    def test_a_piece_of_its_own_text_left_in_the_prompt_is_erased(self):
        self.c.after_type = lambda c: setattr(c, "composer", "/resta")  # characters lost on the way
        ok, why, keyed = restart.type_command(self.pane, self.c.pid, "/restart")
        self.assertEqual((ok, keyed, self.c.composer), (False, True, ""))
        self.assertEqual(self.c.keys, [("send", "/restart")] + [("key", "backspace")] * 6)

    def test_text_that_is_not_its_own_is_never_erased(self):
        self.c.after_type = lambda c: setattr(c, "composer", c.composer + " now")  # a human typed at the same time
        ok, why, keyed = restart.type_command(self.pane, self.c.pid, "/restart")
        self.assertFalse(ok)
        self.assertEqual((self.c.keys, self.c.composer), ([("send", "/restart")], "/restart now"))

    def test_its_text_is_erased_once_a_short_turn_ends(self):
        def turn(c):
            c.status = "busy"
            real = c.registry

            def registry():  # the turn ends 2 s later; the typed text waited in the prompt
                if restart.now() >= start + 2:
                    c.status = "idle"
                return real()
            c.registry = registry
        start = self.t
        self.c.after_type = turn
        ok, why, keyed = restart.type_command(self.pane, self.c.pid, "/restart")
        self.assertEqual((ok, self.c.composer, self.c.keys.count(("key", "backspace"))), (False, "", len("/restart")))
        self.assertNotIn(("key", "enter"), self.c.keys)


class Restart(Base):
    def test_remote_control_is_disconnected_then_restart_lands_on_the_installed_version(self):
        s = restart.session(self.c.registry(), self.pane, "worker")
        ok, why, keyed = self.restart(s)
        self.assertTrue(ok, why)
        self.assertEqual((self.c.version, self.c.restarts, self.c.dialog), (NEW, 1, None))
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter"),  # refused while Remote Control is on
                                       ("send", "/remote-control"), ("key", "enter"), ("key", "up"), ("key", "up"),
                                       ("key", "enter"), ("send", "/restart"), ("key", "enter")])

    def test_a_refusal_wrapped_in_a_narrow_pane_is_still_read(self):
        for width in (35, 40, 45, 50):  # wrapped inside a word too
            with self.subTest(width=width):
                self.c = Claude()
                self.c.log, self.c.width = self.tmp / f"t{width}.jsonl", width
                self.c.log.write_text("")
                ok, why, keyed = self.restart()
                self.assertTrue(ok, why)
                self.assertEqual(self.c.restarts, 1)

    def test_a_refusal_that_looks_like_the_last_one_on_a_full_screen_is_still_read(self):
        # The screen has room for one refusal: the new one scrolls the old one off and the screen reads the same.
        self.c.rows = 1 + len(RC_REFUSAL) // self.c.width + 1
        self.c.history += ["❯ /restart"] + [RC_REFUSAL]
        ok, why, keyed = self.restart()
        self.assertTrue(ok, why)
        self.assertEqual(self.c.restarts, 1)

    def test_a_refusal_redrawn_after_the_re_exec_is_not_a_reply(self):
        # Re-exec'd, the session redraws its transcript, old refusals included, before its registry says the version.
        self.c.rc, lag = False, {}
        real_key, real_reg = self.c.key, self.c.registry

        def key(name):
            real_key(name)
            if self.c.restarts == 1 and not lag:
                self.c.history.append(RC_REFUSAL)
                lag["at"] = self.t + 2

        def registry():
            reg = real_reg()
            reg["version"] = NEW if self.c.restarts and self.t >= lag["at"] else OLD
            return reg
        self.c.key, self.c.registry = key, registry
        with mock.patch.object(restart, "binary", lambda pid: NEW if self.c.restarts else OLD):
            ok, why, keyed = self.restart()
        self.assertTrue(ok, why)
        self.assertNotIn(("send", "/remote-control"), self.c.keys)

    def test_remote_control_left_in_the_prompt_by_an_earlier_pass_is_erased_first(self):
        self.c.composer = "/remote-control"
        ok, why, keyed = self.restart()
        self.assertTrue(ok, why)
        self.assertEqual(self.c.keys[:16], [("key", "backspace")] * 15 + [("send", "/restart")])

    def test_with_remote_control_off_restart_is_typed_once(self):
        self.c.rc = False
        ok, why, keyed = self.restart()
        self.assertTrue(ok, why)
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])

    def test_a_build_without_restart_keeps_remote_control_and_an_empty_prompt(self):
        # Faults A and C: Remote Control was disconnected before /restart turned out unknown (2026-12-01).
        self.c.has_restart = False
        ok, why, keyed = self.restart()
        self.assertEqual((ok, why, keyed), (False, restart.CANNOT, True))
        self.assertEqual((self.c.rc, self.c.composer, self.c.dialog), (True, "", None))
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])

    def test_a_launch_restart_cannot_carry_over_keeps_remote_control_and_is_final(self):
        self.c.pinned = True  # --append-system-prompt-file: refused before Remote Control is looked at
        ok, why, keyed = self.restart()
        self.assertEqual((ok, why, keyed), (False, restart.FLAGS, True))
        self.assertEqual((self.c.rc, self.c.restarts), (True, 0))
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])

    def test_an_unexpected_remote_control_dialog_is_closed_with_escape_and_nothing_restarts(self):
        real = self.c.screen

        def odd():
            return real().replace("Disconnect this session", "Pause this session")
        self.c.screen = odd
        s = restart.session(self.c.registry(), self.pane, "worker")
        ok, why, keyed = self.restart(s)
        self.assertFalse(ok)
        self.assertEqual((self.c.version, self.c.dialog, self.c.keys[-1]), (OLD, None, ("key", "escape")))
        self.assertEqual(self.c.keys.count(("send", "/restart")), 1)  # only the one Remote Control refused

    def test_a_remote_control_dialog_that_never_shows_gets_no_escape(self):
        real = self.c.key

        def key(name):
            real(name)
            if self.c.dialog == "rc":  # a turn started instead: no dialog, the session busy
                self.c.dialog, self.c.status = None, "busy"
        self.c.key = key
        ok, why, keyed = self.restart()
        self.assertFalse(ok)
        self.assertNotIn(("key", "escape"), self.c.keys)
        self.assertEqual(self.c.keys[2:], [("send", "/remote-control"), ("key", "enter")])

    def test_a_remote_control_dialog_with_no_cursor_row_is_closed_with_escape(self):
        real = self.c.screen
        self.c.screen = lambda: real().replace("  ❯ Continue", "  > Continue")
        ok, why, keyed = self.restart()
        self.assertEqual((ok, self.c.dialog, self.c.keys[-1]), (False, None, ("key", "escape")))

    def test_a_registry_on_the_new_version_with_lsof_on_the_old_is_no_success(self):
        self.c.rc = False
        with mock.patch.object(restart, "binary", lambda pid: OLD):
            ok, why, keyed = self.restart()
        self.assertFalse(ok)
        self.assertIn(NEW, why)

    def test_a_remote_control_dialog_replaced_during_navigation_gets_no_escape(self):
        real = self.c.key

        def key(name):
            real(name)
            if name == "up" and self.c.cursor == 0:  # a permission prompt takes the screen after the last Up
                self.c.dialog, self.c.status, self.c.waiting_for = "permission", "waiting", "permission prompt"
        self.c.key = key
        ok, why, keyed = self.restart()
        self.assertFalse(ok)
        self.assertEqual(self.c.keys[-1], ("key", "up"))
        self.assertEqual(self.c.dialog, "permission")  # unanswered

    def test_a_restart_that_does_not_show_the_installed_version_fails(self):
        self.c.rc = False
        self.c.key = lambda name: self.c.keys.append(("key", name))  # Claude refuses: nothing changes
        s = restart.session(self.c.registry(), self.pane, "worker")
        ok, why, keyed = self.restart(s)
        self.assertFalse(ok)
        self.assertIn(NEW, why)


class Pass(Base):
    def test_auto_restarts_an_idle_stale_worker_once_and_records_the_try_first(self):
        tried = []
        real = restart.restart

        def spy(*args):
            tried.append(json.loads((Path(os.environ["COS_STATE"]) / ".sessions" / "restarts.json").read_text()))
            return real(*args)
        with mock.patch.object(restart, "restart", spy):
            code, out = self.run_main("--auto")
        self.assertEqual(code, 0)
        self.assertEqual(self.c.version, NEW)
        self.assertEqual(len(tried[0]["claude-code:5e551011-0000-4000-8000-000000000001"]["tries"]), 1)
        self.assertIn("lead-a: restarted 2.1.332 -> 2.1.333", out)
        code, out = self.run_main("--auto")
        self.assertEqual(self.c.restarts, 1)

    def test_a_busy_worker_waits_and_restarts_once_idle_long_enough(self):
        self.c.status = "shell"
        _, out = self.run_main("--auto")
        self.assertIn("lead-a: waits", out)
        self.assertEqual(self.c.keys, [])
        self.c.status, self.c.idle_since = "idle", self.t
        self.run_main("--auto")
        self.assertEqual(self.c.keys, [])
        self.t += restart.IDLE_S
        self.run_main("--auto")
        self.assertEqual(self.c.version, NEW)

    def test_a_failing_restart_is_tried_at_most_cap_times_per_version(self):
        self.c.rc = False
        self.c.key = lambda name: self.c.keys.append(("key", name))
        for _ in range(10):
            self.run_main("--auto")
            self.t += restart.RETRY_S
        self.assertEqual(self.c.keys.count(("key", "enter")), restart.CAP)

    def test_a_session_without_restart_is_reported_and_never_retried(self):
        self.c.has_restart = False
        outs = []
        for _ in range(restart.CAP + 2):
            outs.append(self.run_main("--auto")[1])
            self.t += restart.RETRY_S
        self.assertEqual(self.c.keys.count(("send", "/restart")), 1)
        self.assertIn("lead-a: not restarted: " + restart.CANNOT, outs[0])
        self.assertIn("lead-a: cannot restart", outs[-1])
        self.assertEqual((self.c.rc, self.c.composer), (True, ""))

    def test_a_pass_that_types_nothing_uses_no_try(self):
        self.c.composer = "half a thought"
        for _ in range(restart.CAP + 2):
            _, out = self.run_main("--auto")
            self.t += restart.RETRY_S
        self.assertIn("its prompt holds other text", out)
        self.assertEqual(self.c.keys, [])
        recs = json.loads((Path(os.environ["COS_STATE"]) / ".sessions" / "restarts.json").read_text())
        self.assertEqual(recs["claude-code:5e551011-0000-4000-8000-000000000001"]["tries"], [])

    def test_a_session_now_current_leaves_the_record_on_the_next_pass(self):
        self.run_main("--auto")
        self.assertEqual(self.c.version, NEW)
        self.run_main("--auto")
        recs = json.loads((Path(os.environ["COS_STATE"]) / ".sessions" / "restarts.json").read_text())
        self.assertEqual(recs, {})

    def test_dry_run_types_nothing_and_writes_no_record(self):
        _, out = self.run_main("--dry-run")
        self.assertIn("lead-a: would restart 2.1.332 -> 2.1.333", out)
        self.assertEqual(self.c.keys, [])
        self.assertFalse((Path(os.environ["COS_STATE"]) / ".sessions" / "restarts.json").exists())

    def test_name_limits_the_pass_to_one_worker(self):
        _, out = self.run_main("--name", "someone-else")
        self.assertEqual(self.c.keys, [])
        self.assertNotIn("lead-a", out)

    def test_bad_usage_is_refused_and_types_nothing(self):
        for argv in (["--name"], ["--name", "--dry-run"], ["--auto", "--dry-run"], ["--bogus"]):
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(self.run_main(*argv)[0], 2, argv)
        self.assertEqual(self.c.keys, [])

    def test_a_pane_not_running_claude_is_skipped(self):
        with mock.patch.object(restart, "foreground", lambda pane: None):
            _, out = self.run_main("--auto")
        self.assertEqual(self.c.keys, [])

    def test_a_chief_running_a_stale_version_is_told_once_per_version(self):
        ledger = self.tmp / "state" / "cos-x"
        ledger.mkdir(parents=True)
        (ledger / "events.jsonl").write_text("")
        chief = Claude(pid=202, sid="c41ef000-0000-4000-8000-000000000002")
        (ledger / "chief.json").write_text(json.dumps({"procs": [{"pid": 202, "start": "s"}], "conv": "ch1",
                                                       "pane": None, "session": None, "cwd": "/", "config": None}))
        regs = {101: self.c, 202: chief}
        with mock.patch.object(effects, "ledgers", lambda: (str(self.tmp / "state"), [str(ledger)])), \
                mock.patch.object(effects, "live_workers", lambda env=None: []), \
                mock.patch.object(restart, "alive", lambda pid, start: pid in regs), \
                mock.patch.object(restart, "registry", lambda pid, config=None: regs[pid].registry() if pid in regs else None):
            self.run_main("--auto")
            self.run_main("--auto")
        self.assertEqual(len(self.told), 1)
        self.assertEqual(self.told[0][0], "claude-code:c41ef000-0000-4000-8000-000000000002")  # its registry's, not chief.json's
        self.assertIn("2.1.332", self.told[0][1])
        self.assertEqual(chief.keys, [])


class Alert(Base):
    """A stale worker cos cannot restart: its chief is told, else the human by pop-up, once per session, installed
    version and kind of stall."""

    CONV = "claude-code:5e551011-0000-4000-8000-000000000001"

    def setUp(self):
        super().setUp()
        self.lead = ("/state/cos-x", {"id": "t1", "lead": "lead-a"})

    def shell(self, held_s):
        self.c.status, self.c.idle_since = "shell", self.t - held_s

    def record(self):
        return json.loads((Path(os.environ["COS_STATE"]) / ".sessions" / "restarts.json").read_text())[self.CONV]

    def test_a_long_shell_tells_its_chief_once_per_installed_version(self):
        self.shell(restart.SHELL_S)
        _, out = self.run_main("--auto")
        self.run_main("--auto")
        self.assertEqual(len(self.chief), 1)
        ledger, text = self.chief[0]
        self.assertEqual(ledger, "/state/cos-x")
        for want in ("cos restart-stale:", "lead-a", self.CONV, OLD, NEW, "background shell or Monitor", "cos-x"):
            self.assertIn(want, text)
        self.assertNotIn("\n", text)
        self.assertIn("lead-a: alerted its chief", out)
        self.assertEqual((self.popped, self.c.keys), ([], []))
        with mock.patch.object(restart, "installed", lambda: "2.1.334"):
            self.run_main("--auto")
        self.assertEqual(len(self.chief), 2)

    def test_no_task_or_no_chief_reached_pops_up_the_human_once(self):
        self.shell(restart.SHELL_S)
        for lead, chief_ok in ((None, True), (self.lead, False)):
            self.lead, self.chief_ok, self.popped = lead, chief_ok, []
            (Path(os.environ["COS_STATE"]) / ".sessions" / "restarts.json").unlink(missing_ok=True)
            _, out = self.run_main("--auto")
            self.run_main("--auto")
            self.assertEqual(len(self.popped), 1, lead)
            self.assertIn("background shell or Monitor", self.popped[0])
            self.assertIn("lead-a: alerted the human by pop-up", out)

    def test_a_short_shell_sends_nothing(self):
        self.shell(restart.SHELL_S - 1)
        self.run_main("--auto")
        self.assertEqual((self.chief, self.popped), ([], []))

    def test_reaching_cap_tries_alerts_once_with_the_last_why(self):
        self.c.rc = False
        self.c.key = lambda name: self.c.keys.append(("key", name))  # /restart is never entered
        for _ in range(restart.CAP + 3):
            self.run_main("--auto")
            self.t += restart.RETRY_S
        self.assertEqual(len(self.chief), 1)
        self.assertIn(f"still not on {NEW}", self.chief[0][1])
        self.assertIn(f"{restart.CAP} tries", self.chief[0][1])

    def test_a_session_without_restart_alerts_once(self):
        self.c.has_restart = False
        for _ in range(restart.CAP + 2):
            self.run_main("--auto")
            self.t += restart.RETRY_S
        self.assertEqual(len(self.chief), 1)
        self.assertIn("no /restart", self.chief[0][1])

    def test_a_launch_restart_cannot_carry_over_alerts_once_and_is_never_retried(self):
        self.c.pinned = True
        outs = []
        for _ in range(restart.CAP + 2):
            outs.append(self.run_main("--auto")[1])
            self.t += restart.RETRY_S
        self.assertEqual((self.c.keys.count(("send", "/restart")), len(self.chief)), (1, 1))
        self.assertIn("launch flags rule out /restart", self.chief[0][1])
        self.assertIn("lead-a: cannot restart: " + restart.FLAGS, outs[-1])
        self.assertNotIn(("send", "/remote-control"), self.c.keys)

    def test_nobody_reached_records_nothing_and_the_next_pass_tries_again(self):
        self.shell(restart.SHELL_S)
        self.chief_ok = self.popup_ok = False
        self.run_main("--auto")
        self.assertNotIn("alerted", self.record())
        self.popup_ok = True
        self.run_main("--auto")
        self.run_main("--auto")
        self.assertEqual((len(self.chief), len(self.popped)), (2, 2))
        self.assertEqual(self.record()["alerted"], ["shell"])

    def test_an_unread_ledger_pops_up_the_human_once(self):
        self.shell(restart.SHELL_S)
        self.lead = effects.READ_FAILED  # no chief can be found without the board
        self.run_main("--auto")
        self.run_main("--auto")
        self.assertEqual((self.chief, len(self.popped)), ([], 1))
        self.assertNotIn("It leads", self.popped[0])
        self.assertEqual(self.record()["alerted"], ["shell"])

    def test_a_worker_missed_one_pass_is_not_alerted_again(self):
        self.shell(restart.SHELL_S)
        self.run_main("--auto")
        with mock.patch.object(restart, "foreground", lambda pane: None):  # one failed pane read
            self.run_main("--auto")
        self.run_main("--auto")
        self.assertEqual(len(self.chief), 1)
        self.t += restart.FORGET_S + 1  # unseen a day: forgotten
        with mock.patch.object(restart, "foreground", lambda pane: None):
            self.run_main("--auto")
        recs = json.loads((Path(os.environ["COS_STATE"]) / ".sessions" / "restarts.json").read_text())
        self.assertNotIn(self.CONV, recs)

    def test_dry_run_sends_nothing_and_a_name_pass_alerts(self):
        self.shell(restart.SHELL_S)
        self.run_main("--dry-run")
        self.assertEqual((self.chief, self.popped), ([], []))
        self.run_main("--name", "lead-a")
        self.assertEqual(len(self.chief), 1)


if __name__ == "__main__":
    unittest.main()
