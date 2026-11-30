import io
import json
import os
import subprocess
import sys
import typing
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, ingress

from cos.bin import claim
from cos.bin.herdr import HerdrError, valid_hc_location

FIELDS = typing.get_type_hints(ingress.Subscriber)
HC_ENV = {"COS_HC_NAME": "terra-lead", "HC_TERMINAL_ID": "t4", "COS_HC_MACHINE": "a" * 32, "COS_HC_LAUNCH": "b" * 32}
HC_ROUTE = {"hc_name": "terra-lead", "hc_terminal": "t4", "hc_machine": "a" * 32, "hc_launch": "b" * 32,
            "pane": "terra-lead", "person": ""}
ENTRY = {"owner": "claude-code:c1", "conv": "claude-code:c1", "address": "far/s1", "worktree": "/w/1", "via": "watch",
         "person": "near", "pane": "block:1", "cwd": "/w/1/sub", "status": "offline", "since": "2026-11-29T00:00:00Z",
         "hc_name": "", "hc_terminal": "", "hc_machine": "", "hc_launch": "",
         "push": {"sha": "a1", "at": 1}, "offline": {"why": "no ack", "at": "2026-11-29T00:01:00Z"}}


def conforms(value, hint):
    if typing.get_origin(hint) is typing.Literal:
        return value in typing.get_args(hint)
    if typing.get_origin(hint) is typing.Union:
        return any(conforms(value, h) for h in typing.get_args(hint))
    if typing.is_typeddict(hint):
        hints = typing.get_type_hints(hint)
        return isinstance(value, dict) and set(value) == set(hints) and all(conforms(value[k], h) for k, h in hints.items())
    return isinstance(value, hint)


class SubscriberTests(unittest.TestCase):
    def test_a_full_entry_reads_back_as_written(self):
        self.assertTrue(conforms(ENTRY, ingress.Subscriber))
        self.assertEqual(ingress.subscribers({"subscribers": [ENTRY]}), [ENTRY])

    def test_herdr_location_requires_all_four_identity_fields(self):
        route = {"hc_name": "terra-lead", "hc_terminal": "t4", "hc_machine": "a" * 32, "hc_launch": "b" * 32}
        self.assertTrue(valid_hc_location(route))
        entry = dict(ENTRY, **route)
        self.assertEqual(ingress.subscribers({"subscribers": [entry]}), [entry])
        for field in route:
            self.assertFalse(valid_hc_location(dict(route, **{field: ""})), field)

    def test_an_entry_lacking_a_field_reads_it_back_at_its_type(self):
        derived = {"owner": "claude-code:c1", "person": "far", "cwd": "/w/1"}
        for field in set(FIELDS) - {"conv"}:
            [got] = ingress.subscribers({"subscribers": [{k: v for k, v in ENTRY.items() if k != field}]})
            self.assertTrue(conforms(got, ingress.Subscriber), (field, got))
            if field in derived:
                self.assertEqual(got[field], derived[field], field)

    @unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
    def test_the_writer_writes_a_subscriber(self):
        code = ("import json, sys; from cos.durable.objects import subscriber\n"
                "print(json.dumps([subscriber(s, '2026-11-29T00:00:00Z') for s in json.loads(sys.argv[1])]))")
        subs = [{"conv": "claude-code:c1"}, {k: ENTRY[k] for k in ("conv", "address", "worktree", "via", "person",
                                                                    "pane", "cwd", "push")}]
        got = subprocess.run([*durable_harness.python_argv(), "-c", code, json.dumps(subs)], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(got.returncode, 0, got.stderr)
        for entry in json.loads(got.stdout):
            self.assertEqual(set(entry), set(FIELDS))
            self.assertTrue(conforms(entry, ingress.Subscriber), entry)


class HerdrHookTests(unittest.TestCase):
    def test_claim_hook_cli_accepts_codex(self):
        def call(*args):
            return subprocess.run([sys.executable, "-m", "cos.cli", "claim-hook", *args], cwd=ROOT, input="{}",
                                  env={"PATH": os.environ["PATH"]}, capture_output=True, text=True, timeout=10)

        self.assertEqual(call("codex").returncode, 0)
        self.assertIn("cos claim-hook [codex]", call("invalid").stderr)

    def test_a_codex_push_binds_its_conversation_and_records_its_location(self):
        payload = {"session_id": "new-conversation", "cwd": "/work", "hook_event_name": "PostToolUse",
                   "tool_input": {"cmd": "git push origin feat", "workdir": "/work/sub"}}
        with mock.patch.dict(os.environ, HC_ENV, clear=True), \
                mock.patch("sys.stdin", io.StringIO(json.dumps(payload))), \
                mock.patch.object(claim, "git", return_value="/work"), \
                mock.patch.object(claim, "proven", return_value=[("o/r", "feat", "sha", 10)]), \
                mock.patch.object(claim, "first", return_value=True), \
                mock.patch.object(claim, "label_conversation") as label, \
                mock.patch.object(ingress, "send") as send:
            claim.main("codex")
        label.assert_called_once_with(HC_ROUTE, "codex:new-conversation", session_start=False)
        send.assert_called_once_with("Branch", "o/r feat", "subscribe", {
            "sub": {"conv": "codex:new-conversation", "worktree": "/work", "via": "push",
                    "push": {"sha": "sha", "at": 10}, "cwd": os.path.realpath("/work/sub"), **HC_ROUTE}},
            idem="sub:o/r:feat:codex:new-conversation:sha:10")

    def test_a_subagent_push_subscribes_its_lead_but_its_session_events_do_not_count(self):
        payload = {"session_id": "lead", "agent_id": "sub-1", "cwd": "/work", "hook_event_name": "PostToolUse",
                   "tool_input": {"command": "git push origin feat"}}
        with mock.patch.dict(os.environ, HC_ENV, clear=True), \
                mock.patch.object(claim, "git", return_value="/work"), \
                mock.patch.object(claim, "proven", return_value=[("o/r", "feat", "sha", 10)]), \
                mock.patch.object(claim, "first", return_value=True), \
                mock.patch.object(claim, "label_conversation") as label, \
                mock.patch.object(claim, "resumed") as resumed, \
                mock.patch.object(ingress, "send") as send:
            with mock.patch("sys.stdin", io.StringIO(json.dumps(payload))):
                claim.main()
            start = dict(payload, hook_event_name="SessionStart", source="startup")
            with mock.patch("sys.stdin", io.StringIO(json.dumps(start))):
                claim.main()
        label.assert_called_once_with(HC_ROUTE, "claude-code:lead", session_start=False)
        self.assertEqual(send.call_args.args[:3], ("Branch", "o/r feat", "subscribe"))
        self.assertEqual(send.call_args.args[3]["sub"]["conv"], "claude-code:lead")
        resumed.assert_not_called()

    def test_a_failed_herdr_registration_does_not_use_reason(self):
        with mock.patch.dict(os.environ, HC_ENV, clear=True), \
                mock.patch.object(claim, "label_conversation", side_effect=HerdrError("identity", "wrong terminal")), \
                mock.patch.object(claim.subprocess, "run") as run:
            with self.assertRaisesRegex(ingress.Error, "wrong terminal"):
                claim.where("/work", "codex:conv")
        run.assert_not_called()

    def test_a_reopened_viewer_updates_the_pane_without_changing_delivery_identity(self):
        env = dict(HC_ENV, COS_ROLE="lead", LEDGER_AS="task", LEDGER_DIR="/w/ledger")
        task = {"id": "task", "lead": "terra-lead", "fields": {"runner": "hc", "lead_terminal": "t4",
                "lead_machine": "a" * 32, "lead_launch": "b" * 32, "lead_pane": "block:first"}}
        result = subprocess.CompletedProcess([], 0, json.dumps(task))
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(claim.subprocess, "run", return_value=result):
            first = claim.where("/work")
            task["fields"]["lead_pane"] = "block:reopened"
            result.stdout = json.dumps(task)
            second = claim.where("/work")
            task["fields"]["lead_launch"] = "c" * 32
            result.stdout = json.dumps(task)
            fallback = claim.where("/work")
        self.assertEqual(first, dict(second, pane="block:first"))
        self.assertEqual(second, dict(fallback, pane="block:reopened"))
        self.assertEqual(fallback["pane"], "terra-lead")

    def test_the_inherited_chief_pane_must_have_its_herdr_name(self):
        env = dict(HC_ENV, COS_ROLE="chief", REX_BLOCK="block:inherited")
        result = subprocess.CompletedProcess([], 0, '{"block":{"label":"unrelated"}}')
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(claim.subprocess, "run", return_value=result):
            self.assertEqual(claim.where("/work")["pane"], "terra-lead")
            result.stdout = '{"block":{"label":"terra-lead"}}'
            self.assertEqual(claim.where("/work")["pane"], "block:inherited")


if __name__ == "__main__":
    unittest.main()
