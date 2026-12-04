"""cos doorbell (cos/bin/doorbell.py): an agy chief's doorbell types one line into the chief's empty composer when
Reason holds unread mail for it and it is idle, through restart.type_command. Rex, Reason, agy's settings and the
clock are faked; nothing real runs."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import doorbell  # noqa: E402
import restart  # noqa: E402

REAL_VIM = doorbell.vim

RULE = "─" * 80


class Agy:
    """An agy chief in a Rex pane, as the experiments saw it: Reason's view of it (status, unread) and its screen,
    whose composer is the `>` line between the last two rules; in vim mode (editorMode: vim) a key typed in normal
    mode is a command, so text lands only after `i`, and Enter submits only from normal mode."""

    def __init__(self, vim=False):
        self.vim, self.insert = vim, not vim
        self.status, self.unread = "idle", 1
        self.composer, self.keys, self.after_type, self.submitted = "", [], None, []
        self.placeholder = ""  # agy's grey hint on an empty prompt

    def who(self):
        return {"address": "me/chief-antigravity", "agent": "antigravity", "status": self.status,
                "unread": self.unread, "is_me": True}

    def screen(self):
        foot = ("-- INSERT --" if self.vim and self.insert else "? for shortcuts") + "   auto · cos-chief"
        return "\n".join(["  Waiting for skel-1's DONE.", "", RULE, ">" + (" " + self.composer if self.composer else ""),
                          RULE, foot]) + "\n"

    def vt(self):
        """The VT capture, as agy 1.5.21 draws it (out/p19-*.raw): the rules and a placeholder on an empty prompt in
        grey, the prompt's > in blue, typed text plain."""
        text = self.screen()
        text = text.replace(RULE, f"\x1b[0m\x1b[38;5;8m{RULE}\x1b[0m")  # agy's rules are grey too
        if not self.composer and self.placeholder:
            text = text.replace("\n>\n", f"\n\x1b[0m\x1b[38;5;12m>\x1b[0m \x1b[0m\x1b[38;5;8m{self.placeholder}\x1b[0m\n")
        return text

    def send(self, text):
        self.keys.append(("send", text))
        if not self.insert:  # vim normal mode: the keys are commands, not text
            return
        self.composer += text
        if self.after_type:
            hook, self.after_type = self.after_type, None
            hook(self)

    def key(self, name):
        self.keys.append(("key", name))
        if name == "escape" and self.vim:
            self.insert = False
        elif name == "i" and self.vim and not self.insert:
            self.insert = True
        elif name == "enter" and (not self.vim or not self.insert) and self.status == "idle":
            self.submitted.append(self.composer)
            self.composer, self.unread = "", 0


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.a = Agy()
        self.t = 1_000_000.0
        self.pane = {"session": "block:c", "block": "block:c"}
        patches = [
            mock.patch.object(restart, "sleep", lambda s: setattr(self, "t", self.t + s)),
            mock.patch.object(restart, "now", lambda: self.t),
            mock.patch.object(restart, "screen", lambda pane: self.a.screen()),
            mock.patch.object(restart, "vt", lambda pane: self.a.vt()),
            mock.patch.object(restart, "rex_send", lambda pane, text: self.a.send(text)),
            mock.patch.object(restart, "rex_key", lambda pane, key: self.a.key(key)),
            mock.patch.object(doorbell, "me", lambda conv: self.a.who() if conv == "antigravity:g-1" else None),
            mock.patch.object(doorbell, "vim", lambda: self.a.vim),
            mock.patch.object(doorbell, "now", lambda: self.t),
            mock.patch.object(doorbell, "rejoin", lambda conv: ""),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def ring(self):
        return doorbell.ring(self.pane, "antigravity:g-1")

    def setUp_without_rejoin(self):
        """setUp's fakes but the real rejoin, for the test of it."""
        for name, fake in (("sleep", lambda s: setattr(self, "t", self.t + s)), ("now", lambda: self.t),
                           ("screen", lambda pane: self.a.screen()),
                           ("vt", lambda pane: self.a.screen()), ("rex_send", lambda pane, text: self.a.send(text)),
                           ("rex_key", lambda pane, key: self.a.key(key))):
            p = mock.patch.object(restart, name, fake)
            p.start()
            self.addCleanup(p.stop)
        for name, fake in (("me", lambda conv: self.a.who()), ("vim", lambda: self.a.vim), ("now", lambda: self.t)):
            p = mock.patch.object(doorbell, name, fake)
            p.start()
            self.addCleanup(p.stop)


class Ring(Base):
    def test_an_idle_chief_with_mail_gets_the_line_and_enter(self):
        self.assertTrue(self.ring()[0])
        self.assertEqual(self.a.keys, [("send", doorbell.LINE), ("key", "enter")])
        self.assertEqual(self.a.submitted, [doorbell.LINE])

    def test_vim_mode_types_after_i_and_enters_from_normal_mode(self):
        self.a = Agy(vim=True)
        self.assertTrue(self.ring()[0])
        self.assertEqual(self.a.keys, [("key", "escape"), ("key", "i"), ("send", doorbell.LINE),
                                       ("key", "escape"), ("key", "enter")])
        self.assertEqual(self.a.submitted, [doorbell.LINE])

    def test_agys_grey_placeholder_on_an_empty_prompt_is_typed_over(self):
        self.a.placeholder = "Auto mode: edits & safe commands auto-approved (shift+tab to cycle)"
        self.assertTrue(self.ring()[0])
        self.assertEqual(self.a.submitted, [doorbell.LINE])

    def test_a_half_typed_human_prompt_gets_no_key(self):
        for vim in (False, True):
            self.a = Agy(vim=vim)
            self.a.composer = "half a thought"
            self.assertFalse(self.ring()[0])
            self.assertEqual((self.a.keys, self.a.composer), ([], "half a thought"))

    def test_a_busy_chief_gets_no_key(self):
        self.a.status = "busy"
        self.assertFalse(self.ring()[0])
        self.assertEqual(self.a.keys, [])

    def test_a_turn_starting_between_the_checks_gets_no_enter(self):
        self.a.after_type = lambda a: setattr(a, "status", "busy")
        ok, why, keyed = self.ring()
        self.assertEqual((ok, keyed), (False, True))
        self.assertIn("not idle", why)
        self.assertEqual(self.a.keys, [("send", doorbell.LINE)])

    def test_a_human_typing_between_the_checks_gets_no_enter(self):
        self.a.after_type = lambda a: setattr(a, "composer", a.composer + "x")
        self.assertFalse(self.ring()[0])
        self.assertEqual(self.a.keys, [("send", doorbell.LINE)])

    def test_no_prompt_on_screen_gets_no_key(self):
        with mock.patch.object(restart, "vt", lambda pane: "a dialog\n"):
            self.assertFalse(self.ring()[0])
        self.assertEqual(self.a.keys, [])


class Loop(Base):
    def run_loop(self, steps, conv="g-1"):
        ledger = self.tmp / "ledger"
        ledger.mkdir(exist_ok=True)
        (ledger / "chief.json").write_text(json.dumps({"conv": conv, "harness": "agy", "procs": []}))
        left = iter(range(steps))
        with mock.patch.object(doorbell, "alive", lambda pid: next(left, None) is not None), \
                mock.patch.object(doorbell, "sleep", lambda s: setattr(self, "t", self.t + s)), \
                redirect_stdout(io.StringIO()) as out:
            doorbell.main(ledger, 77, self.pane)
        return out.getvalue()

    def test_mail_rings_once_and_the_answered_mail_rings_no_more(self):
        self.run_loop(5)
        self.assertEqual(self.a.submitted, [doorbell.LINE])

    def test_mail_left_unread_rings_again_only_after_a_while(self):
        self.a.key = lambda name: self.a.keys.append(("key", name))  # the turn never reads its mail
        self.run_loop(int(doorbell.AGAIN_S / doorbell.STEP_S) + 2)
        self.assertEqual(self.a.keys.count(("key", "enter")), 2)

    def test_a_ring_the_humans_draft_stops_logs_no_word_of_it(self):
        self.a.composer = "private unsent draft 1234"
        out = self.run_loop(3)
        self.assertIn("no ring: its prompt holds other text\n", out)
        self.assertNotIn("private", out)

    def test_a_failed_ring_waits_as_long_as_an_unanswered_one(self):
        self.a.composer = "half a thought"
        with mock.patch.object(doorbell, "ring", wraps=doorbell.ring) as ring:
            self.run_loop(int(doorbell.AGAIN_S / doorbell.STEP_S) + 2)
        self.assertEqual(ring.call_count, 2)

    def test_the_chief_rejoins_its_prs_once_reason_lists_it_and_keeps_a_missed_wake_until_sent(self):
        mock.patch.stopall()
        self.setUp_without_rejoin()
        calls, sent, listed = [], [], iter([None, None])

        def resumed(conv, cwd):
            calls.append(conv)
            print("cos: a WAKE for https://github.com/o/r/pull/1 came while this session was closed:\nWAKE ci-failed")

        def run(*a, **k):
            sent.append(a)
            return (len(sent) > 1, "", "")  # the first send fails
        with mock.patch.object(doorbell, "me", lambda conv: next(listed, self.a.who())), \
                mock.patch.object(doorbell.claim, "resumed", resumed), \
                mock.patch.object(doorbell.effects, "run", run):
            self.run_loop(6)
        self.assertEqual(calls, ["antigravity:g-1"])
        self.assertEqual([a[1:3] for a in sent], [("send", "me/chief-antigravity")] * 2)
        self.assertIn("WAKE ci-failed", sent[1][3])

    def test_the_editor_mode_the_launch_names_beats_the_global_file(self):
        home = self.tmp / "home"
        (home / ".gemini/antigravity-cli").mkdir(parents=True)
        (home / ".gemini/antigravity-cli/settings.json").write_text('{"editorMode": "vim"}')
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            os.environ.pop("COS_AGY_EDITOR", None)
            self.assertTrue(REAL_VIM())
            with mock.patch.dict(os.environ, {"COS_AGY_EDITOR": "default"}):
                self.assertFalse(REAL_VIM())
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp / "nohome"), "COS_AGY_EDITOR": "vim"}):
            self.assertTrue(REAL_VIM())

    def test_no_mail_or_no_conversation_yet_rings_nothing(self):
        self.a.unread = 0
        self.run_loop(3)
        self.a.unread = 1
        self.run_loop(3, conv=None)
        self.assertEqual(self.a.keys, [])


if __name__ == "__main__":
    unittest.main()
