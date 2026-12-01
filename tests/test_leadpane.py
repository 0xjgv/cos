import copy
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import leadpane  # noqa: E402

# session.view snapshots of a throwaway playground, pg-leads, after real rex-agents launches with a fake harness:
# grid-<n> holds leads l1..l<n> in one tab (l1 --new-session, the rest --with l1); two-tabs adds m1 in a second tab.
VIEWS = json.loads(Path(__file__).with_name("leadpane_views.json").read_text())
OWNER = "claude-code:aaaaaaaa-2222-3333-4444-555555555555"
LAUNCH = ["rex-agents", "launch", "--name", "x", "--cwd", "/w"]
RESUME = ["rex-agents", "resume", "--name", "x", "--task", "back"]


def view(name, label=None):
    v = copy.deepcopy(VIEWS[name])
    if label:
        v["label"] = label
    return v


def chief_view():
    """The chief's own session, core: its pane and one lead of its owner beside it, with IDs of its own."""
    v = json.loads(json.dumps(VIEWS["grid-2"]).replace("01a22cb8", "c41ef000"))
    blocks(v)[0]["label"] = "chief"
    return dict(v, label="core")


def blocks(v):
    return [b for w in v["windows"] for layer in w["layers"] for b in layer["blocks"]]


def leaves(node):
    return leadpane.tips(node)


def rerect(node, box=(0.0, 0.0, 1.0, 1.0)):
    """node with each rect recomputed from its split ratios, as Rex reports them."""
    node["rect"] = list(box)
    split = node.get("split")
    if split:
        x, y, w, h = box
        r = split["ratio"]
        before, after = (((x, y, w * r, h), (x + w * r, y, w * (1 - r), h)) if split["direction"] == "horizontal"
                         else ((x, y, w, h * r), (x, y + h * r, w, h * (1 - r))))
        rerect(split["before"], before)
        rerect(split["after"], after)
    return node


class FakeRex:
    """rex as leadpane calls it, over session views: a pane's size is its rect's share of a screen-sized tab, as
    the 2-cells-per-split model gives, desired when shown (a client has sized it), else Rex's 80x24 default."""

    def __init__(self, *views, screen=(281, 71), shown=lambda block: True):
        """screen: the tab size in cells, or a function of a block giving its tab's size."""
        self.screen = screen if callable(screen) else lambda block: screen
        self.views, self.shown, self.calls = list(views), shown, []

    def find(self, target):
        return next((v for v in self.views if v["session_id"] == target
                     or any(b["block_id"] == target for b in blocks(v))), None)

    def __call__(self, *args, parse=True, stdin=None):
        self.calls.append((args, json.loads(stdin) if stdin else None))
        if args[0] == "ls":
            return {"sessions": [{"session_id": v["session_id"], "label": v["label"]} for v in self.views]}
        if args[:2] == ("session", "inspect"):
            found = self.find(args[2])
            if found is None:
                raise leadpane.Error(f'Error: session target "{args[2]}" not found')
            return copy.deepcopy(found)
        if args[:2] == ("block", "call") and args[-1] == "size":
            block = args[args.index("-b") + 1]
            if not self.shown(block):
                return {"columns": 80, "rows": 24, "desired": []}
            leaf = next(n for v in self.views for w in v["windows"] for layer in w["layers"]
                        for n in leaves(layer["layout"]) if n["block_id"] == block)
            _, _, w, h = leaf["rect"]
            cols, rows = (round((self.screen(block)[i] + 2) * share) - 2 for i, share in enumerate((w, h)))
            return {"columns": cols, "rows": rows, "desired": [{"columns": cols, "rows": rows}]}
        if args[:3] == ("api", "call", "session.resize_pane"):
            return None
        raise AssertionError(f"unexpected rex call {args}")

    def resizes(self):
        return [body for args, body in self.calls if args[:3] == ("api", "call", "session.resize_pane")]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = Path(tmp.name) / "pg"
        self.ledger.mkdir()
        self.state = Path(tmp.name) / "state"
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("REX_BLOCK", None)
        self.bin = Path(tmp.name) / "bin"
        self.bin.mkdir()
        self.rex_agents("--tab | --new-session [LABEL] | --with WORKER")
        path = mock.patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"})
        path.start()
        self.addCleanup(path.stop)

    def rex_agents(self, resume_usage):
        """A stub rex-agents whose `resume --help` prints resume_usage."""
        stub = self.bin / "rex-agents"
        stub.write_text(f"#!/bin/sh\necho 'usage: rex-agents resume --name NAME {resume_usage}'\n")
        stub.chmod(0o755)

    def placed(self, fake, command=LAUNCH, ignore=None):
        with mock.patch.object(leadpane, "rex", fake):
            return leadpane.placed(str(self.ledger), command, OWNER, ignore)


class Launch(Case):
    def test_the_first_lead_creates_the_playground(self):
        fake = FakeRex(chief_view())  # the chief's own session, never a placement
        argv, anchor = self.placed(fake)
        self.assertEqual(argv, ["rex-agents", "launch", "--new-session", "pg-leads", *LAUNCH[2:]])
        self.assertIsNone(anchor)

    def test_leads_grid_in_one_tab_while_every_pane_stays_usable(self):
        # 281x71: three columns of 92 and two rows of 34 fit, a third row (22) does not: 6 leads a tab.
        # 200x55: two columns of 99 and two rows of 26 fit, a third column (65) does not: 4 leads a tab.
        for screen, per_tab in (((281, 71), 6), ((200, 55), 4)):
            for n in range(1, 10):
                with self.subTest(screen=screen, leads=n):
                    v = view(f"grid-{n}")
                    argv, anchor = self.placed(FakeRex(v, screen=screen))
                    if n < per_tab:
                        self.assertEqual(argv[2:4], ["--with", "l1"])
                        self.assertEqual(anchor, next(b["block_id"] for b in blocks(v) if b["label"].endswith(":l1")))
                    else:
                        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])
                        self.assertIsNone(anchor)

    def test_the_next_lead_joins_the_first_tab_with_room(self):
        argv, _ = self.placed(FakeRex(view("two-tabs")))
        self.assertEqual(argv[2:4], ["--with", "m1"])

    def test_tabs_share_the_size_a_client_gave_any_of_their_panes(self):
        v = view("two-tabs")
        first = {b["block_id"] for b in v["windows"][0]["layers"][0]["blocks"]}
        argv, _ = self.placed(FakeRex(v, shown=lambda block: block in first))
        self.assertEqual(argv[2:4], ["--with", "m1"])

    def test_a_playground_no_client_has_sized_takes_a_new_tab(self):
        argv, _ = self.placed(FakeRex(view("grid-1"), shown=lambda block: False))
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def caller_sized(self, playground="grid-1", screen=(218, 71), shown=lambda block: True, here=True):
        """A playground no client has shown, beside the chief's own tab of screen cells; here: REX_BLOCK names it."""
        chief, v = chief_view(), view(playground)
        unshown = {b["block_id"] for b in blocks(v)}
        env = {"REX_BLOCK": blocks(chief)[0]["block_id"]} if here else {}
        with mock.patch.dict(os.environ, env):
            return self.placed(FakeRex(chief, v, screen=screen, shown=lambda b: b not in unshown and shown(b)))

    def test_an_unsized_playground_takes_the_size_of_the_callers_tab(self):
        # The human views the playground in the caller's Rex window: 218x71 holds two leads of 108 side by side.
        argv, anchor = self.caller_sized()
        self.assertEqual(argv[2:4], ["--with", "l1"])
        self.assertEqual(anchor, blocks(view("grid-1"))[0]["block_id"])

    def test_an_unsized_playground_with_no_caller_pane_takes_a_new_tab(self):
        argv, _ = self.caller_sized(here=False)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_an_unsized_playground_with_too_small_a_caller_tab_takes_a_new_tab(self):
        argv, _ = self.caller_sized(screen=(150, 40))  # two columns of 74
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_a_caller_tab_with_one_pane_sized_takes_a_new_tab(self):
        # A client showing one pane of the chief's 218x71 tab alone (zoomed) sizes it 218x71; scaled by its half
        # share, as if the tab were 438x71, two leads would fit. Only a tab a client sized in every pane counts.
        zoomed = blocks(chief_view())[0]["block_id"]
        argv, _ = self.caller_sized(screen=(438, 71), shown=lambda b: b == zoomed)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_a_caller_tab_no_client_sized_or_read_in_part_takes_a_new_tab(self):
        argv, _ = self.caller_sized(shown=lambda block: False)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])
        chief = chief_view()
        fake = FakeRex(chief, view("grid-1"), screen=(218, 71), shown=lambda b: b in {x["block_id"] for x in blocks(chief)})

        def flaky(*args, **kw):
            if args[-1] == "size" and blocks(chief)[1]["block_id"] in args:
                raise leadpane.Error("rex block call timed out")
            return fake(*args, **kw)
        with mock.patch.dict(os.environ, {"REX_BLOCK": blocks(chief)[0]["block_id"]}):
            argv, _ = self.placed(flaky)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

        def unreadable(*args, **kw):
            if args[:2] == ("session", "inspect") and args[2] == blocks(chief)[0]["block_id"]:
                raise leadpane.Error("rex session inspect timed out")
            return fake(*args, **kw)
        with mock.patch.dict(os.environ, {"REX_BLOCK": blocks(chief)[0]["block_id"]}):
            argv, _ = self.placed(unreadable)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

        def playground_fails(*args, **kw):  # a playground tab read in part is never sized by the caller's tab
            if args[-1] == "size" and blocks(view("grid-1"))[0]["block_id"] in args:
                raise leadpane.Error("rex block call timed out")
            return fake(*args, **kw)
        with mock.patch.dict(os.environ, {"REX_BLOCK": blocks(chief)[0]["block_id"]}):
            argv, _ = self.placed(playground_fails)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_a_playground_size_comes_before_the_callers(self):
        # A playground tab a client sized at 120x40 holds no second column, whatever the caller's tab.
        v = view("two-tabs")
        second = {b["block_id"] for b in v["windows"][1]["layers"][0]["blocks"]}
        chief = chief_view()
        fake = FakeRex(chief, v, screen=lambda b: (120, 40) if b in second else (281, 71),
                       shown=lambda b: b in second or b in {x["block_id"] for x in blocks(chief)})
        with mock.patch.dict(os.environ, {"REX_BLOCK": blocks(chief)[0]["block_id"]}):
            argv, _ = self.placed(fake)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_a_pane_rex_cannot_size_is_skipped_and_a_bad_layout_is_an_error(self):
        v = view("two-tabs")
        first = blocks(v)[0]["block_id"]
        fake = FakeRex(v)

        def flaky(*args, **kw):
            if args[-1] == "size" and first in args:
                raise leadpane.Error("rex block call timed out")
            return fake(*args, **kw)
        argv, _ = self.placed(flaky)
        self.assertEqual(argv[2:4], ["--with", "m1"])
        # A narrow tab whose own read fails is not sized by a wider tab: it takes no lead.
        second = {b["block_id"] for b in v["windows"][1]["layers"][0]["blocks"]}

        def narrow_fails(*args, **kw):
            if args[-1] == "size" and second & set(args):
                raise leadpane.Error("rex block call timed out")
            return fake(*args, **kw)
        argv, _ = self.placed(narrow_fails)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])
        del v["windows"][1]["layers"][0]["layout"]["block_id"]
        with self.assertRaisesRegex(leadpane.Error, "cannot read the playground pg-leads"):
            self.placed(FakeRex(v))

    def test_each_tab_is_measured_by_its_own_panes_first(self):
        # A wide first tab must not authorize a split of a narrow second tab that has a size of its own.
        v = view("two-tabs")
        second = {b["block_id"] for b in v["windows"][1]["layers"][0]["blocks"]}
        fake = FakeRex(v, screen=lambda block: (120, 40) if block in second else (281, 71))
        argv, _ = self.placed(fake)
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_a_size_read_from_a_part_of_the_tab_is_a_lower_bound(self):
        # 2x2 with its column border at 0.3: a fifth lead makes three columns, which need 3*80 + 2*2 = 244 cells.
        # A pane's cells are rounded, so the size read back may be a cell short, never long: 243 must refuse.
        for width, room in ((243, False), (246, True)):
            with self.subTest(width=width):
                v = view("grid-4")
                root = v["windows"][0]["layers"][0]["layout"]
                root["split"]["ratio"] = 0.3
                rerect(root)
                argv, _ = self.placed(FakeRex(v, screen=(width, 71)))
                self.assertEqual(argv[2:4], ["--with", "l1"] if room else ["--new-session", "pg-leads"])

    def test_a_tab_rearranged_out_of_columns_takes_no_lead(self):
        # A and B side by side above C: rex-agents would grow it into three columns of about 65 at 200x55.
        v = view("grid-3")
        layer = v["windows"][0]["layers"][0]
        a, b, c = [leaf["block_id"] for leaf in leaves(layer["layout"])]
        layer["layout"] = rerect({"split": {"direction": "vertical", "ratio": 0.5, "before": {"split": {
            "direction": "horizontal", "ratio": 0.5, "before": {"block_id": a}, "after": {"block_id": b}}},
            "after": {"block_id": c}}})
        argv, _ = self.placed(FakeRex(v, screen=(200, 55)))
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_the_playground_label_is_a_valid_rex_label_for_any_ledger_name(self):
        name = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")  # rex-agents' NAME
        labels = {d: leadpane.leads_label(f"/tmp/{d}") for d in ("team.alpha", "team-alpha", ".hidden", "cos-cos")}
        self.assertTrue(all(name.fullmatch(label) for label in labels.values()), labels)
        self.assertEqual(labels["cos-cos"], "cos-cos-leads")
        self.assertNotEqual(labels["team.alpha"], labels["team-alpha"])

    def test_leads_a_shell_started_share_a_tab_as_rex_agents_labels_them(self):
        v = json.loads(json.dumps(view("grid-2")).replace(f"rex-agents:{leadpane.owner_hash(OWNER)}:", "rex-agents:-:"))
        with mock.patch.object(leadpane, "rex", FakeRex(v)), mock.patch.dict(os.environ):
            for key in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"):
                os.environ.pop(key, None)
            argv, _ = leadpane.placed(str(self.ledger), LAUNCH, "", None)
        self.assertEqual(argv[2:4], ["--with", "l1"])

    def test_a_tab_with_a_grouped_worker_takes_no_lead(self):
        v = view("grid-1")
        blocks(v)[0]["label"] += ":group"
        argv, _ = self.placed(FakeRex(v))
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])
        v = view("grid-1")  # a lead named group is no grouped worker
        blocks(v)[0]["label"] = blocks(v)[0]["label"].rsplit(":", 1)[0] + ":group"
        argv, _ = self.placed(FakeRex(v))
        self.assertEqual(argv[2:4], ["--with", "group"])

    def test_a_tab_holding_any_other_pane_takes_no_lead(self):
        for label in ("shell", "rex-agents:0123456789abcdef:theirs"):
            with self.subTest(label=label):
                v = view("grid-2")
                blocks(v)[1]["label"] = label
                argv, _ = self.placed(FakeRex(v))
                self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_a_tab_where_a_pane_floats_takes_no_lead(self):
        v = view("grid-2")
        layer = v["windows"][0]["layers"][0]
        v["windows"][0]["layers"].append(dict(layer, kind="floating", layout=leaves(layer["layout"])[1],
                                              blocks=layer["blocks"][1:]))
        argv, _ = self.placed(FakeRex(v))
        self.assertEqual(argv[2:4], ["--new-session", "pg-leads"])

    def test_nothing_opens_in_the_chiefs_tab(self):
        chief = chief_view()
        here = {"REX_BLOCK": blocks(chief)[0]["block_id"]}
        for playground, beside in (("grid-3", "l1"), ("grid-6", None), ("two-tabs", "m1")):
            with self.subTest(playground=playground), mock.patch.dict(os.environ, here):
                argv, anchor = self.placed(FakeRex(chief, view(playground)))
                self.assertEqual(argv[2:4], ["--with", beside] if beside else ["--new-session", "pg-leads"])
                self.assertFalse({"--session", "--block", "--tab"} & set(argv))
                self.assertNotIn(anchor, {b["block_id"] for b in blocks(chief)})

    def test_a_husk_about_to_close_does_not_count(self):
        v = view("grid-6")
        husk = next(b["block_id"] for b in blocks(v) if b["label"].endswith(":l1"))
        argv, anchor = self.placed(FakeRex(v), ignore=husk)
        self.assertEqual(argv[2], "--with")
        self.assertNotEqual(argv[3], "l1")
        self.assertNotEqual(anchor, husk)


class Resume(Case):
    def test_a_resume_lands_in_the_playground_by_the_same_rule(self):
        for name, flags in (("grid-3", ["--with", "l1"]), ("grid-6", ["--new-session", "pg-leads"])):
            with self.subTest(playground=name):
                argv, _ = self.placed(FakeRex(view(name)), RESUME)
                self.assertEqual(argv, ["rex-agents", "resume", *flags, *RESUME[2:]])

    def test_a_rex_agents_resume_without_placement_flags_is_refused_before_anything_runs(self):
        self.rex_agents("[--task TASK]")
        ran = []
        with mock.patch.object(leadpane, "rex", FakeRex(view("grid-3"))):
            with self.assertRaisesRegex(leadpane.Error, "rex-agents resume takes no --with"):
                leadpane.run(str(self.ledger), RESUME, ran.append, OWNER)
        self.assertEqual(ran, [])
        argv, _ = self.placed(FakeRex(view("grid-3")))  # a launch needs no such check
        self.assertEqual(argv[2:4], ["--with", "l1"])

    def test_a_resume_leaves_rex_agents_records_alone(self):
        path = self.state / "rex-agents" / "workers" / leadpane.owner_hash(OWNER) / "x.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"kind": "claude", "id": "conv-x", "beside": null, "new_session": false}')
        before = path.read_bytes()
        self.placed(FakeRex(view("grid-3")), RESUME)
        self.assertEqual((path.read_bytes(), sorted(path.parent.iterdir())), (before, [path]))


class Run(Case):
    def run_with(self, fake, command=LAUNCH, opens=True, status=0):
        """leadpane.run with an execute that, when opens, adds a pane below the last of the anchor tab's panes."""
        ran = []

        def execute(argv):
            ran.append(argv)
            if opens:
                v = fake.views[-1]
                layer = v["windows"][0]["layers"][0]
                last = leaves(layer["layout"])[-1]
                old = dict(last)
                last.clear()
                last["split"] = {"direction": "vertical", "ratio": 0.5, "before": old,
                                 "after": {"block_id": "block:new"}}
                layer["blocks"].append({"block_id": "block:new", "label": f"rex-agents:{leadpane.owner_hash(OWNER)}:x"})
            return status
        with mock.patch.object(leadpane, "rex", fake):
            got = leadpane.run(str(self.ledger), command, execute, OWNER)
        return got, ran

    def test_the_tab_a_lead_joined_is_evened_out_after_it_opens(self):
        v = view("grid-4")  # 2x2, its column border dragged to 0.3 since
        root = v["windows"][0]["layers"][0]["layout"]
        root["split"]["ratio"] = 0.3
        left, right = (leaves(c)[-1]["block_id"] for c in leadpane.columns(root))
        fake = FakeRex(v)
        status, ran = self.run_with(fake)
        self.assertEqual((status, ran[0][2:4]), (0, ["--with", "l1"]))
        self.assertEqual(fake.resizes()[0], dict(session_id=v["session_id"], direction="horizontal", ratio=0.5,
                                                 before_block_id=left, after_block_id=leaves(
                                                     leadpane.columns(root)[1])[0]["block_id"]))
        self.assertIn("vertical", [r["direction"] for r in fake.resizes()])  # the grown column's rows even too

    def test_a_run_that_opened_no_pane_resizes_nothing(self):
        v = view("grid-4")
        v["windows"][0]["layers"][0]["layout"]["split"]["ratio"] = 0.3
        fake = FakeRex(v)
        status, _ = self.run_with(fake, opens=False, status=1)
        self.assertEqual((status, fake.resizes()), (1, []))

    def test_a_failed_husk_close_resizes_nothing(self):
        # cos revive's husk shares the anchor's uneven tab; its close fails, so nothing opened.
        v = view("grid-4")
        v["windows"][0]["layers"][0]["layout"]["split"]["ratio"] = 0.3
        husk = leaves(v["windows"][0]["layers"][0]["layout"])[-1]["block_id"]
        fake = FakeRex(v)
        with mock.patch.object(leadpane, "rex", fake):
            got = leadpane.run(str(self.ledger), LAUNCH, lambda argv: None, OWNER, ignore=husk)
        self.assertEqual((got, fake.resizes()), (None, []))

    def test_even_rows_and_columns_need_no_resize(self):
        for name in ("grid-3", "grid-5", "grid-9"):
            with self.subTest(name=name):
                v = view(name)
                fake = FakeRex(v)
                with mock.patch.object(leadpane, "rex", fake):
                    leadpane.even(blocks(v)[0]["block_id"])
                self.assertEqual(fake.resizes(), [])

    def test_a_new_tab_needs_no_evening(self):
        fake = FakeRex(view("grid-6"))
        status, ran = self.run_with(fake, opens=False)
        self.assertEqual(ran[0][2:4], ["--new-session", "pg-leads"])
        self.assertFalse([args for args, _ in fake.calls if args[:2] == ("api", "call")])


if __name__ == "__main__":
    unittest.main()
