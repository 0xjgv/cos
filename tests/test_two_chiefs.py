"""Two chiefs for one repo, each on the ledger `cos chief` gives its harness: every item a lead or cos files is
handled exactly once, by the chief that owns its task, whatever the order, and never by the other chief when its
owner is gone."""
import contextlib
import io
import json
import os
import random
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import deliver  # noqa: E402
import effects  # noqa: E402
import identities  # noqa: E402
import review_queue  # noqa: E402

from cos import chief  # noqa: E402
from cos.ledger import cli as ledger_cli  # noqa: E402

KINDS = {"claude": "claude-code", "agy": "antigravity", "codex": "codex"}
# Few task names, so the two ledgers share some: routing must go by conversation, never by name.
NAMES = ("x", "y", "z")


class TwoChiefsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos two chiefs ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "bin").mkdir()
        # The real ledger, for the code under test that runs it (deliver.lead_task reads every ledger's board).
        shim = self.root / "bin" / "ledger"
        shim.write_text(f"#!/bin/sh\nPYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -c "
                        f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"\n")
        shim.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_DIR", "LEDGER_AS")}
        # XDG_STATE_HOME: no rex-agents record of this machine's is read.
        env.update(PATH=f"{self.root / 'bin'}{os.pathsep}{env['PATH']}", XDG_STATE_HOME=str(self.root / "xdg"))
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def ledger(self, where, *argv, actor="driver"):
        out = io.StringIO()
        with mock.patch.dict(os.environ, LEDGER_DIR=str(where)), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            rc = ledger_cli.main([*argv, "--as", actor, "--json"])
        return json.loads(out.getvalue()) if rc == 0 else None

    def test_every_item_is_handled_once_by_the_chief_that_owns_it(self):
        for seed in range(12):
            with self.subTest(seed=seed):
                self.race(random.Random(seed), self.root / f"seed-{seed}")

    def test_the_humans_answer_to_a_chiefs_own_ask_goes_to_that_chief_only(self):
        # cos decide hands it to the live chief chief.json names (review_queue.send_chief): each ledger names its own.
        os.environ["COS_STATE"] = str(self.root / "state")
        me = {"pid": os.getpid(), "start": identities.lstart(os.getpid())}
        for harness, conv in (("agy", "a"), ("codex", "c")):
            with contextlib.redirect_stderr(io.StringIO()):
                where = chief.home("cos-repo", harness)
            where.mkdir(parents=True, exist_ok=True)
            chief.write(where, {"procs": [me], "conv": conv, "harness": harness})
        state = self.root / "state"
        self.assertEqual(review_queue.chief_conversations(state / "cos-repo"), ["antigravity:a"])
        self.assertEqual(review_queue.chief_conversations(state / "cos-repo.codex"), ["codex:c"])

    def test_a_chief_with_no_conversation_yet_is_not_sent_the_humans_answer(self):
        # A Codex or agy chief's SessionStart fires at the human's first prompt, so until then chief.json names no
        # conversation: the answer waits in the inbox, and never goes to the conversation before it.
        os.environ["COS_STATE"] = str(self.root / "state")
        me = {"pid": os.getpid(), "start": identities.lstart(os.getpid())}
        for harness in ("agy", "codex"):
            with self.subTest(harness), contextlib.redirect_stderr(io.StringIO()):
                where = chief.home("cos-repo", harness)
                where.mkdir(parents=True, exist_ok=True)
                chief.write(where, {"procs": [me], "conv": None, "previous": "old", "harness": harness})
                self.assertEqual(review_queue.chief_conversations(where), [])
                with mock.patch.object(review_queue.effects, "conversation_address",
                                       side_effect=AssertionError("no conversation to address")):
                    self.assertEqual(review_queue.send_chief(where, "approve"), (False, ""))

    def race(self, rng, base):
        os.environ["COS_STATE"] = str(base / "state")
        # Two chiefs on two harnesses start in either order; each records itself, as `cos chief` does.
        chiefs = []
        for n, harness in enumerate(rng.sample(sorted(KINDS), 2)):
            with contextlib.redirect_stderr(io.StringIO()):
                where = chief.home("cos-repo", harness)
            where.mkdir(parents=True, exist_ok=True)
            chief.write(where, {"procs": [{"pid": 1, "start": "then"}], "conv": f"c{n}",
                                **({"harness": harness} if harness != "claude" else {})})
            chiefs.append({"ledger": where, "owner": f"{KINDS[harness]}:c{n}"})
        # Each chief starts leads on its ledger, as `cos start` records them; a lead files to its LEDGER_DIR.
        tasks, steps = [], []
        for n, c in enumerate(chiefs):
            for name in rng.sample(NAMES, rng.randint(1, len(NAMES))):
                t = {"chief": n, "ledger": c["ledger"], "id": name, "conv": f"claude-code:lead-{n}-{name}",
                     "pr": f"https://github.com/o/r/pull/{len(tasks) + 1}"}
                tasks.append(t)
                self.ledger(t["ledger"], "new", name, f"lead {name}", "--lead", name)
                self.ledger(t["ledger"], "set", name, "state=active", f"owner={c['owner']}", f"pr={t['pr']}",
                            f"lead_conversation={t['conv']}", "repo=/r", f"branch={name}")
                steps += [("ask", t, "QUESTION: which?"), ("ask", t, "DONE: abc")]
                if rng.random() < 0.5:
                    steps.append(("end", t))
        dead = rng.choice([None, 0, 1])
        steps += [("turn", n) for n in range(2) if n != dead for _ in range(4)]
        rng.shuffle(steps)
        steps += [("turn", n) for n in range(2) if n != dead]
        handled = []
        for step in steps:
            if step[0] == "ask":
                _, t, text = step
                self.ledger(t["ledger"], "ask", "-", f"{t['id']}: {text}", "--to", "driver", actor=t["id"])
            elif step[0] == "end":
                # deliver.py's refused auto-close: the task is found by its PR and lead conversation, in any ledger.
                t = step[1]
                found = deliver.lead_task(t["pr"], t["conv"])
                self.assertNotIn(found, (None, deliver.effects.READ_FAILED), t)
                where, row = found
                self.ledger(where, "ask", row["id"], f"{t['pr']} ended, and cos close {row['id']} did not run",
                            "--to", "driver", "--key", f"auto-close:{row['id']}:merged", actor="heartbeat")
            else:
                # A chief's turn: it acts on every open item its ledger's inbox shows it.
                n = step[1]
                for item in self.ledger(chiefs[n]["ledger"], "inbox"):
                    if item["status"] == "open" and self.ledger(chiefs[n]["ledger"], "answer", str(item["n"]), "done"):
                        handled.append((str(chiefs[n]["ledger"]), item["n"], n))
        for t in tasks:
            owned = [i for i in self.items(t) if i["task"] == t["id"] or i["from"] == t["id"]]
            self.assertTrue(owned, t)
            for i in owned:
                by = [h[2] for h in handled if h[:2] == (str(t["ledger"]), i["n"])]
                self.assertEqual(by, [] if t["chief"] == dead else [t["chief"]], (t, i, handled))

    def items(self, t):
        events = [json.loads(x) for x in (t["ledger"] / "events.jsonl").read_text().splitlines()]
        return [{"n": e["seq"], "task": e.get("task"), "from": e["actor"]} for e in events if e["kind"] == "ask"]

if __name__ == "__main__":
    unittest.main()
