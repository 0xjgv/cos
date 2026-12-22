"""Random histories of one PR's wakes: what GitHub shows, reads, acks, pushes, sessions that end, die and resume, and in
mode rules `cos set` rules, `kinds` and `pause`, that start and end between any two of them, and a PR that ends, reopens,
reads ready or owes a review. tests/rules_histories.md says what it
checks, how to run it and how to add a step or a promise."""
import contextlib
import hashlib
import io
import json
import multiprocessing
import random
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

CHECKOUT = Path(sys.argv[1] if __name__ == "__main__" and len(sys.argv) == 4 else Path(__file__).parents[1]).resolve()
sys.path.insert(0, str(CHECKOUT / "tests"))
import wake_harness as h  # noqa: E402
import prstate  # noqa: E402
import rules  # noqa: E402
import wakes  # noqa: E402
import watchdog  # noqa: E402

N, START, ACK_S, LENGTH = 1, 1_800_000_000.0, 600, 40
URL, SESSIONS = h.URL.format(N), (1, 2, 3)


def some(r, kinds, p):
    return "+".join(f for f in prstate.FLAGS if f in kinds and r.random() < p)


# A step is (name, *arguments), run by the History method of that name: its weight, and its arguments drawn by r from
# the history's kinds.
STEPS = {
    "flags": (1, lambda r, kinds: (some(r, kinds, .7),)),
    "text": (2, lambda r, kinds: (r.choice(("one", "two")),)),
    "thread": (1, lambda r, kinds: (r.choice(("T1", "T2")),)),
    "sha": (1, lambda r, kinds: (r.choice(("1aaaaaa", "2aaaaaa")),)),
    "running": (2, lambda r, kinds: (r.choice(("", "ci", "bot")),)),
    "read": (7, lambda r, kinds: ()),
    "blip": (2, lambda r, kinds: (some(r, kinds, .5),)),
    "settle": (2, lambda r, kinds: ()),
    "wait": (3, lambda r, kinds: (r.choice((10, 60, 300, 601)),)),
    "ack": (3, lambda r, kinds: (r.choice(SESSIONS),)),
    "push": (2, lambda r, kinds: (r.choice(SESSIONS), r.random() < .5)),
    "watch": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "join": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "end": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "die": (3, lambda r, kinds: (r.choice(SESSIONS),)),
    "resume": (5, lambda r, kinds: (r.choice(SESSIONS),)),
    "unread": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "meanwhile": (3, lambda r, kinds: (r.choice(("ack", "end", "resume", "watch")), r.choice(SESSIONS))),
}
RULE = {
    "rule": (6, lambda r, kinds: (r.choice(("*", "o/r#1")), some(r, kinds, .5), r.choice((None, 30, 90, 400)))),
    "pause": (6, lambda r, kinds: (r.choice(("*", "o/r#1")), r.choice(("on", "on", "off", "")),
                                   r.choice((None, 30, 90, 400, 1300)))),
    "pausing": (1, lambda r, kinds: (r.choice((None, 90, 1300)),)),
    "lifecycle": (1, lambda r, kinds: (r.choice(("MERGED", "CLOSED", "CLOSED", "OPEN", "OPEN", "OPEN")),)),
    "review": (1, lambda r, kinds: (r.choice(("APPROVED", "REVIEW_REQUIRED")), r.choice(("", "rev")))),
    "chief": (2, lambda r, kinds: ()),
    "crossing": (1, lambda r, kinds: (r.choice(SESSIONS),)),
    "lookup": (1, lambda r, kinds: (r.choice(SESSIONS), r.choice((0, 60, 400)))),
    "rounds": (2, lambda r, kinds: (r.choice((0, 3, 4, 4)),)),
}
MODES = {"none": STEPS, "rules": {**STEPS, **RULE}}


class Broken(Exception):
    """A promise a history breaks: its name, and what broke it."""


def about(wake):
    """The event of wake, a doc's record of one, from its key."""
    return tuple(wake["key"].split("/")[:3])


class Store:
    """wakes.db's docs in memory, read and written as wakes.read and wakes.write do, one writer at a time: a history
    runs in one thread, and opening the file takes most of its time otherwise."""

    def __init__(self):
        self.docs = {}

    def get(self, kind, key):
        return json.loads(self.docs.get((kind, key), "{}"))

    def put(self, kind, key, doc):
        self.docs[kind, key] = json.dumps(doc)
        if not doc:
            del self.docs[kind, key]

    def all(self, kind):
        return {key: json.loads(doc) for (k, key), doc in self.docs.items() if k == kind}

    @contextlib.contextmanager
    def write(self, timeout=5):
        yield self

    def read(self, timeout=5, only=None):
        return {at: json.loads(doc) for at, doc in self.docs.items() if not only or at == only}


class History(h.Wakes, unittest.TestCase):
    """One PR, its sessions and the rules, and what the promises need to remember of them. A period is the time one set
    of open kinds stays dropped; a rule that starts and ends unseen, with no read, resume or message in between, makes
    none. An event is what a wake is about: (head, kinds, thread)."""
    SETTLE_MIN = "5"

    def __init__(self):
        super().__init__()
        self.log = io.StringIO()  # what the passes print: a step that raised costs its pass a line there (wakes.guarded)

    def runTest(self):
        pass

    def setUp(self):
        super().setUp()
        store = Store()
        for name in ("read", "write"):
            patch = mock.patch.object(wakes, name, getattr(store, name))
            patch.start()
            self.addCleanup(patch.stop)
        self.t = START
        self.fx.moved = lambda s: {"sha": s["sha"], "base": "a" * 40, "branch": s["base"], "tip": s["base_sha"],
                                   "paths": ["a.py"], "change": "c" * 12, "why": ""} if "base-moved" in self.pr["flags"] else None
        self.pr = {"flags": "", "text": "one", "thread": "T1", "sha": "1aaaaaa", "state": "OPEN", "running": "",
                   "review": "REVIEW_REQUIRED", "reviewer": "", "rounds": 0}  # what GitHub shows
        self.last = dict(self.pr)                           # what the last read found
        self.periods, self.now, self.seen = 1, (0, frozenset()), (0, frozenset())  # (period, the open kinds dropped)
        self.read_at = self.now                             # the period of the last read, and the kinds it dropped
        self.got, self.answered = [], set()                 # each wake shown to a session; (period, event) acked
        self.checks, self.moved = 1, {}                     # the next check; session: the one it last asked for a wake at
        self.commented = set()                              # the heads whose comment an ack answered
        self.hidden, self.offline = set(), set()            # sessions resumed without the wake they hold; ones offline
        self.broken = None                                  # what broke during a step of a pass, for check to raise
        self.held = None                                    # the event a session holds
        self.due = set()                                    # events to show: new by a rule, or kept from a session by one
        self.missed, self.replaced = None, {}               # the event missed; event: the check another took its place at
        self.new = {}                                       # event: the check of the read at which a rule made it new
        self.again = {}                                     # event: how many of got were before a rule kept it
        self.left = {}                                      # session: the check it last ended at
        self.gave_up = {}                                   # session: the check its ack delay last ran out at
        self.retry, self.retried = None, 0                  # (event, the session it goes to, due) of a retry a timer holds, and the last check that saw it
        self.astray = None                                  # a session whose last send went to where it ran before
        self.out = None                                     # the request of the wake on its way to a session
        self.beside = []                                    # the requests during which a resume was shown their wake
        self.waiting = None                                 # the event whose offer waits for a read
        self.begun = {}                                     # session: the event its process started with
        self.requests = self.notices = self.posts = 0       # how many of fx's were checked
        self.watchdog_record, self.rule_steps = {}, False
        self.paused_at = 0                                  # when a pass last ran wholly in a pause
        self.offers, self.typed = [], set()                 # the offer (gen) each of fx.requests sent, None for none; those typed
        self.unsure = set()                                 # events a send of which was typed and not confirmed
        self.outdated = set()                               # events missed while a read showed the PR in another state
        self.handed = False                                 # whether retry's offer was handed on and typed, its wake delivered to nobody
        self.tried_on = set()                               # the sessions that held the last wake offered, or it was tried on
        self.heard, self.filed = set(), []                  # heads a true alarm of a missed wake named; the chief's items
        self.unmarked = set()                               # events a rule made due again: a read already out can offer one a push answered
        self.looking, self.handed_on = None, None           # what happens during the next read's log lookup; the event a pause held there
        self.went, self.owed_end = [], set()
        for name in ("deliver", "popup", "rerequest"):
            setattr(self.fx, name, self.held_by_pause(name, getattr(self.fx, name)))

        def logs(*args, pick=wakes.logs):
            looking, self.looking = self.looking, None
            if looking:
                looking()
            return pick(*args)
        patch = mock.patch.object(wakes, "logs", logs)
        patch.start()
        self.addCleanup(patch.stop)

    # What holds now

    def dropped(self):
        return rules.dropped(wakes.read_rules(), URL, self.t)

    def paused(self):
        """Read here, not by rules.paused, which the code under test calls and an older checkout lacks."""
        held = rules.holds(wakes.read_rules(), URL, self.t).get("pause")
        return bool(held) and held[1]["value"] == "on"

    def held_by_pause(self, name, call):
        def tried(*args, **more):
            if self.paused():
                self.broken = self.broken or Broken("paused", f"{name} {args}")
            if name == "deliver":
                self.offers.append((self.state(N).get("pending") or {}).get("gen"))
            elif re.search("no (subscriber can take it|session can take its wake)", " ".join(map(str, args))):
                self.alarm(name)
            got = call(*args, **more)
            if name == "deliver" and "packet" in args[0] and got[0] == "unknown":
                self.unsure.add(self.event())
            return got
        return tried

    def able(self):
        """The sessions that can take a wake now: subscribed, active, live and read what they are sent. One the wake was
        tried on before its hand-on counts again only once it resumed between two sends: main offers it to the others
        alone."""
        failed = {r["request"]["conv"] for r in self.fx.requests[self.requests:] if r["reply"]["result"] == "failed"}
        return [s["conv"] for s in self.state(N).get("subscribers", ()) if s["status"] == "active"
                and s["conv"] in self.fx.live and s["conv"] not in failed.union(self.fx.replies, self.tried_on)]

    def alarm(self, name):
        """The human or the chief hears that no session can take the missed wake."""
        if self.able() and not self.mistaken(about(self.state(N)["missed"])):
            self.broken = self.broken or Broken("alarm", f"{name}: no session can take {self.event()}, and {self.able()} can")
        else:
            self.heard.add(self.event()[0])

    def mistaken(self, missed):
        """Whether main gives the alarm of missed too, with no pause, though a session can take it: a send of it was typed
        and not confirmed, which ended its offer with others in line, or a read since showed the PR in another state."""
        return missed in self.unsure or missed in self.outdated

    def unheard(self):
        """After a pass no pause held: somebody heard of the wake missed, if an offline session could be reopened for it."""
        doc = self.state(N)
        missed = doc.get("missed")
        if missed and about(missed) == self.event() and self.now == self.read_at and not self.able() \
                and any(s["status"] == "offline" for s in doc.get("subscribers", ())) and self.event()[0] not in self.heard:
            raise Broken("unheard", f"{self.event()} is missed, and nobody heard of that head's")

    def once(self, *what):
        if what in self.went:
            raise Broken("once", f"{what} again")
        self.went.append(what)

    def event(self, dropped=None):
        dropped = self.dropped() if dropped is None else dropped
        kinds = [f for f in self.last["flags"].split("+") if f and f not in dropped]
        return self.last["sha"], "+".join(kinds), self.last["thread"] if "review-threads" in kinds else ""

    def turned(self):
        """Notes the open kinds dropped now: a new period, unless they are those last seen."""
        kinds = frozenset(self.dropped().intersection(self.last["flags"].split("+")))
        if kinds != self.now[1]:
            if kinds == self.seen[1]:
                self.now = self.seen
            else:
                self.now, self.periods = (self.periods, kinds), self.periods + 1

    def move(self, seconds):
        self.t += seconds
        self.turned()

    def run_pass(self, reads=None):
        begins_paused, self.lapsed = self.paused(), False
        super().run_pass(reads)
        if begins_paused and self.paused() and not self.lapsed:
            self.paused_at = self.t
        if not begins_paused and not self.paused() and not self.broken:
            self.unheard()

    def unanswered(self, shown):
        """The seconds shown, one of got, could be answered in: those since the last pass in a pause, if one came after."""
        return self.t - max(shown["at"], self.paused_at)

    # Steps

    def flags(self, value):
        self.pr["flags"] = value

    def text(self, value):
        self.pr["text"] = value

    def thread(self, value):
        self.pr["thread"] = value

    def sha(self, value):
        self.pr["sha"] = value

    def running(self, value):
        """The PR shows one check pending, a job of GitHub Actions (ci) or a review bot's (bot), or none."""
        self.pr["running"] = value

    def lifecycle(self, value):
        self.pr["state"] = "MERGED" if self.pr["state"] == "MERGED" else value  # a merged PR never reopens

    def review(self, value, reviewer):
        self.pr.update(review=value, reviewer=reviewer)

    def rounds(self, value):
        """The PR's thread is a bot's, which opened one on each of value heads since a person wrote, or for 0 a person's."""
        self.pr["rounds"] = value

    def reopened(self):
        """An open read after an end forgets what was delivered: each event is due as if it had never shown."""
        self.now = self.seen = self.read_at = (self.periods, self.now[1])
        self.periods += 1
        self.got.clear()
        for kept in (self.answered, self.due, self.hidden, self.new, self.again, self.replaced, self.begun, self.owed_end):
            kept.clear()
        self.went = [w for w in self.went if w[0] not in ("end", "close")]
        self.missed = self.retry = self.held = None

    def read(self):
        """A pass that reads the PR: what an earlier one left asked for goes first, on the read before."""
        self.move(60)
        before = len(self.fx.requests)
        wakes.drain(self.clock, self.fx, set(), {URL}, set())
        if any({"fyi", "close", "close_idle"}.intersection(r["request"]) for r in self.fx.requests[before:]):
            raise Broken("state", "the PR's end told or closed for, though the read being taken may show it open")
        self.check(timers=False)
        turned = self.read_at[1] ^ self.now[1]
        if self.last["state"] != "OPEN" and self.pr["state"] == "OPEN":
            self.reopened()
        self.last = dict(self.pr)
        if self.last["state"] != "OPEN":
            self.last["flags"] = ""
            if not self.state(N).get("ended"):
                self.owed_end.update(s["conv"] for s in self.state(N).get("subscribers", ()))
        if self.last["sha"] in self.commented:
            self.last["flags"] = re.sub(r"\+?pr-comments", "", self.last["flags"])
        self.last["flags"] = re.sub(r"(?<=.)\+base-moved$", "", self.last["flags"]).lstrip("+")  # it comes alone
        check = self.pr["running"]
        running = {"pending": [check], "pending_ci_only": check == "ci"} if check else {}
        if running and self.last["flags"] == "base-moved":  # it shows only on a PR ready but for it
            self.last["flags"] = ""
        if running and "ci-failed" not in self.last["flags"]:
            running["rollup"] = "PENDING"
        if self.pr["rounds"] > prstate.BOT_ROUNDS:  # no wake shows the thread
            self.last["flags"] = "+".join(f for f in self.last["flags"].split("+") if f != "review-threads")
        flags, shown = tuple(f for f in self.pr["flags"].split("+") if f), self.last["flags"].split("+")
        turned = turned.intersection(shown)  # a kind that closed as its rule ended changes nothing the PR shows
        period = self.now[0] if turned else self.read_at[0]
        self.now = self.seen = self.read_at = period, frozenset(self.dropped().intersection(shown))
        if turned and not self.before(period, self.event()):
            self.due.add(self.event())
            self.new[self.event()] = self.checks
            self.unmarked.add(self.event())
        threads = [dict(h.THREAD, id=self.last["thread"], url=self.last["thread"], body=self.last["text"],
                        **({"people": []} if self.pr["rounds"] else {}))]
        feedback = [{"who": "bot", "bot": True, "at": "2026", "head": str(k)} for k in range(self.pr["rounds"])]
        waited, self.waiting, self.handed_on = self.waiting, None, None
        missed = self.state(N).get("missed")
        self.observe(N, sha=self.last["sha"], flags=flags, threads=threads if "review-threads" in flags else [],
                     review="APPROVED" if "base-moved" in flags else self.last["review"], state=self.last["state"],
                     rerequest=[self.last["reviewer"]] if self.last["reviewer"] else [], checks=running, feedback=feedback)
        pending = self.state(N).get("pending")
        self.outdated.update({about(w) for w in (missed, self.state(N).get("missed")) if w} - {self.event()})
        ends = None if missed else self.state(N).get("missed")  # the last session in line ended during the read
        for waited in {waited, self.handed_on} - {None, self.event()}:
            if waited not in [about(w) for w in (pending, ends) if w]:  # the read took its place
                self.keep(waited)

    def blip(self, flags):
        """The PR shows other flags for one read."""
        self.pr["flags"], was = flags, self.pr["flags"]
        self.read()
        self.check()
        self.pr["flags"] = was

    def settle(self):
        """Every session can be reached, every check ends, and reads go on until the PR's event is settled."""
        self.pr["running"] = ""
        self.fx.replies.clear()
        for k in SESSIONS:
            self.live(N, k)
        reads, period = 0, None
        while reads < 3:
            self.read()
            self.check()
            at = self.now[0], self.paused()
            reads, period = reads + 1 if at == period else 1, at
        if self.paused():
            return
        event, doc = self.event(), self.state(N)
        missed, pending = doc.get("missed"), doc.get("pending") or {}
        if event[1] and not (missed and about(missed) == event) and \
                not (pending.get("phase") == "retry" and about(pending) == event):
            if event not in [g["event"] for g in self.got]:
                raise Broken("told", f"nobody was shown {event}")
            if event in self.due:
                raise Broken("told", f"nobody was shown {event} since a rule changed or kept it")

    def wait(self, seconds):
        """The clock moves on and a pass runs, one a minute, as cos serve does, while a pause rule is stored."""
        while seconds > 60 and any("pause" in rows for rows in wakes.read_rules().values()):
            self.move(60)
            self.run_pass()
            self.check()
            seconds -= 60
        self.move(seconds)
        self.run_pass()

    def ack(self, k):
        me, doc = h.conv(N, k), self.state(N)
        missed, last = doc.get("missed"), self.got[-1] if self.got else {}
        got = super().ack(N, k)
        if not got["acked"] and missed and last.get("to") == me and last["event"] == about(missed) \
                and last["check"] > max(self.new.get(last["event"], 0), self.replaced.get(last["event"], 0)) \
                and not doc.get("pending") and len(self.got) > self.again.get(last["event"], 0) \
                and me not in self.hidden and any(s["conv"] == me and s["status"] != "declined" for s in doc.get("subscribers", ())):
            raise Broken("late", f"{me} was the last one shown {about(missed)}, which is missed, and its ack is refused")
        if got["acked"]:
            event = about(got)
            shown = [g["period"] for g in self.got[self.again.get(event, 0):]
                     if g["event"] == event and g["check"] >= self.new.get(event, 0)]
            if not shown:
                raise Broken("unseen", f"{me} acked {event}, which nobody was shown since it was due again")
            self.answered.add((max(shown), event))
            self.due.discard(event)
            if "pr-comments" in event[1]:
                self.commented.add(event[0])

    def asks(self, k):
        """Session k asks for a wake: one nobody took is offered again, to k first, then to the others."""
        for other in SESSIONS if self.state(N).get("missed") else (k,):
            self.moved[h.conv(N, other)] = self.checks

    def push(self, k, forwarded):
        """A push of the head GitHub shows: forwarded by its branch once the PR was found, or carried by a subscribe."""
        self.asks(k)
        missed, again = self.state(N).get("missed"), self.unmarked if self.now == self.read_at else {self.event()}
        wakes.subscribe(URL, h.sub(N, k, push={"sha": self.pr["sha"], "at": int(self.t)}), now=self.t, branch=forwarded)
        if missed and "missed" not in self.state(N):  # the push of another head answered it
            self.due.discard(about(missed))
            if any(g["event"] == about(missed) for g in self.got) and about(missed) not in again:
                self.answered.add((self.now[0], about(missed)))
        self.run_pass()
        if missed and "missed" not in self.state(N):
            self.due.discard(about(missed))

    def crossing(self, k):
        """Session k pushes another head through its branch while a read of the one before is out."""
        was = dict(self.pr)
        self.pr["sha"] = "2aaaaaa" if was["sha"] == "1aaaaaa" else "1aaaaaa"
        with mock.patch.object(self, "run_pass"):
            self.push(k, True)
        self.pr, pushed = was, self.pr
        self.read()
        self.check()
        self.pr = pushed

    def lookup(self, k, seconds):
        """Session k ends while the next read looks up its CI logs, which takes seconds, unless a kinds rule ends in them."""
        def looking():
            with mock.patch.object(self, "run_pass"):
                self.end(k)
            pending = self.state(N).get("pending") or {}
            if self.paused() and pending.get("phase") == "offered":
                self.handed_on = about(pending)
            if rules.dropped(wakes.read_rules(), URL, self.t + seconds) == self.dropped():
                self.t += seconds
                self.lapsed = not self.paused()  # its timers run after the pause, whatever sets another one next
        self.looking = looking

    def watch(self, k):
        self.live(N, k)
        self.asks(k)
        self.call_subscribe(N, h.sub(N, k))

    def join(self, k):
        """Session k runs cos watch, and the next step comes before the next pass."""
        self.live(N, k)
        self.asks(k)
        wakes.subscribe(URL, h.sub(N, k), now=self.t)

    def die(self, k):
        self.live(N, k, False)

    def end(self, k):
        self.die(k)
        self.left[h.conv(N, k)] = self.checks + .5  # after what it was shown in this step
        self.session(N, k, False)
        doc = self.state(N)
        if "missed" in doc and "pending" not in doc:  # nobody is left to take it
            self.tried(about(doc["missed"]))

    def resume(self, k):
        self.live(N, k)
        self.asks(k)
        if not self.out:
            self.tried_on.discard(h.conv(N, k))
        me, doc = h.conv(N, k), self.state(N)
        pending, missed = doc.get("pending") or {}, doc.get("missed")
        misses = missed and not doc.get("owner") and any(
            s["conv"] == me and s["status"] != "declined" for s in doc.get("subscribers", ()))
        texts = [text for _, text in wakes.session(me, True, now=self.t)]
        for text in texts:
            if self.paused():
                raise Broken("paused", f"replay to {me}: {text}")
            self.fx.log.append(f"replay {me} {text}")
            self.shown(me, text, "started")
        holds = wakes.held(doc, me) and self.begun.get(me) != about(pending)
        if (holds or misses) and not texts:
            event = about(pending if holds else missed)
            if event == self.event() and self.now == self.read_at and not self.paused():
                raise Broken("back", f"{me} came back for {event}, which the PR shows, and was shown nothing")
            self.hidden.add(me)
            self.keep(event)
            self.unmarked.add(event)
        self.run_pass()

    def unread(self, k):
        """Session k's next sends are typed, and nothing says that it read them."""
        self.fx.replies[h.conv(N, k)] = "unknown"

    def meanwhile(self, step, k):
        """Session k takes step while the next wake is on its way to another session, or, resuming, to itself: to where
        it ran before, which then fails. Steps that wait for one send are all taken during it, in their order."""
        earlier = self.fx.during

        def during(request):
            if earlier:
                earlier(request)
            if "packet" in request and (step == "resume" or request["conv"] != h.conv(N, k)):
                self.fx.during = None
                with mock.patch.object(self, "run_pass"), mock.patch.object(self, "out", request):
                    try:
                        getattr(self, step)(k)
                    except Broken as e:  # the pass would log it as a failed send
                        self.broken = e
                if request["conv"] == h.conv(N, k):
                    self.astray, self.fx.during = request["conv"], lambda _: self.arrived()
                    self.fx.replies[self.astray] = "failed"
        self.fx.during = during

    def arrived(self):
        """The send to where a session ran before has failed: the next one can reach it."""
        if self.astray:
            self.fx.replies.pop(self.astray, None)
            self.astray = self.fx.during = None

    def rule(self, scope, kinds, seconds):
        with wakes.editing(*rules.ROW) as doc:
            rules.put(doc, scope, "kinds", {
                "value": ",".join(f"-{k}" for k in kinds.split("+")), "by": "shell", "at": wakes.iso(self.t),
                "expires": wakes.iso(self.t + seconds) if seconds else None} if kinds else None, self.t)
        self.turned()

    def pause(self, scope, value, seconds):
        with wakes.editing(*rules.ROW) as doc:
            rules.put(doc, scope, "pause", {
                "value": value, "by": "shell", "at": wakes.iso(self.t),
                "expires": wakes.iso(self.t + seconds) if seconds else None} if value else None, self.t)

    def pausing(self, seconds):
        """The PR is paused while the next message of a pass is on its way."""
        earlier = self.fx.during

        def during(request):
            self.fx.during = earlier
            if earlier:
                earlier(request)
            self.pause("o/r#1", "on", seconds)
        self.fx.during = during

    def chief(self):
        """A pass of cos watchdog --auto over the PR's task, whose lead is session 1."""
        me, task = h.conv(N, 1), {"id": "t", "lead": "t", "state": "active", "fields": {"pr": URL}}

        def subscribe(*_):
            self.asks(1)
            wakes.subscribe(URL, h.sub(N, 1, via="ledger"), now=self.t)

        def file(task, text, to, key, **more):  # the chief answers it at once
            self.filed.append(key)
            return len(self.filed)
        with contextlib.redirect_stdout(self.log), \
                mock.patch.multiple(watchdog, now=lambda: self.t, tell=self.held_by_pause("ring", lambda *_: "delivered"),
                                    subscribe=subscribe), \
                mock.patch.multiple(watchdog.effects, lead_conversation=lambda t: me, ask=self.held_by_pause("ask", file),
                                    lead_panes=lambda t, live: ([], [1] if me in self.fx.live else []),
                                    read_json=lambda *a, **k: {"history": [{"key": key} for key in self.filed]}), \
                mock.patch.multiple(watchdog.waiting, live=lambda *a: {}, current=lambda *a: None):
            watchdog.follow("/l", [task], [], self.watchdog_record, lambda: None, [], True)
        self.run_pass()

    def before(self, period, event):
        """The last time a session was shown event in period, since a rule kept it from one, else None."""
        return next((g for g in reversed(self.got[self.again.get(event, 0):])
                     if (g["period"], g["event"]) == (period, event)), None)

    def keep(self, event):
        """A rule keeps event's wake from a session: it is due as if nobody was shown it."""
        self.due.add(event)
        self.again[event] = len(self.got)

    def tried(self, event):
        """No session took event's wake, which is then missed: all it was due, unless a rule made it new."""
        if max((g["check"] for g in self.got if g["event"] == event), default=0) >= self.new.get(event, 0):
            self.due.discard(event)

    # Promises

    def finish(self):
        """The wake the last read shows reaches a session by the history's end, whatever the PR showed or a session took
        before: reads go on until it does, past every miss's hour, with each session as the history left it. It may wait
        only for the next one in line, when it was tried on that one and nothing says it read it (blocked)."""
        self.pr["running"] = ""
        self.fx.during = None  # a step that still waits for a send is not taken
        if self.rule_steps:
            for scope in ("*", "o/r#1"):
                self.pause(scope, "", None)
        self.ended()
        for step, *args in (("read",), ("read",), ("wait", 3601), *[("read",)] * 20):
            able = [s["conv"] for s in self.state(N).get("subscribers", ()) if s["status"] != "declined"
                    and s["conv"] in self.fx.live and s["conv"] not in self.fx.replies]
            if not self.event()[1] or self.reached(self.event()) or not able or self.blocked():
                return
            getattr(self, step)(*args)
            self.check()
        if not self.reached(self.event()):
            raise Broken("reached", f"{self.event()}, which {able} could take, reached nobody")

    def ended(self):
        """What a pause held of an ended, a ready or an unreviewed PR went once it was over: each session the end found
        got its notice and its close, the PR's ready head its pop-up and its reviewer the re-request."""
        if not self.rule_steps:
            return
        for _ in range(3):
            self.read()
            self.check()
        doc, head = self.state(N), self.last["sha"]
        subs = [s for s in doc.get("subscribers", ()) if s["status"] != "declined"]
        owed = {("end", c) for c in self.owed_end if c not in self.fx.replies} \
            | {("close", c) for k, c, *_ in self.went if k == "end"} \
            if self.last["state"] != "OPEN" else \
            {*([("ask", head, self.last["reviewer"])] if self.last["reviewer"] and subs else []),
             *([("ready", head)] if (doc.get("last") or {}).get("ready") and wakes.watched(wakes.subscribers(doc)) else [])}
        if owed - set(self.went):
            raise Broken("ended", f"{owed - set(self.went)} never went")

    def blocked(self):
        """Whether the wake the last read shows is offered to nobody, and the session next in line for it, whose sends
        nothing says it read, was tried: it holds the wake while it is backed off (wakes.offer), or, once the wake was
        handed on to it, until its retry is due (wakes.report)."""
        doc = self.state(N)
        if (doc.get("pending") or {}).get("phase") == "retry":
            return self.handed and self.retry[0] == self.event()
        backoff = doc.get("backoff") or {"key": None, "to": {}}
        line = [s["conv"] for s in wakes.walk(wakes.subscribers(doc), doc.get("owner"))
                if s["status"] == "active" or s["conv"] not in backoff["to"]]
        return not doc.get("pending") and backoff["key"] == prstate.only(doc["last"], self.dropped())["wake_key"] \
            and bool(line) and line[0] in self.fx.replies and line[0] in backoff["to"]

    def reached(self, event):
        """Whether event was acked, or shown to a session since it was last due again."""
        return (self.now[0], event) in self.answered or any(
            g["event"] == event and g["check"] >= self.new.get(event, 0) for g in self.got[self.again.get(event, 0):])

    def check(self, timers=True):
        """The promises, on what the last step did; timers is whether its pass has fired the timers due."""
        if self.broken:
            raise self.broken
        self.arrived()
        raised = re.search(r"^cos wakes: .*: \w+(Error|Exception): .*", self.log.getvalue(), re.M)
        if raised:
            raise Broken("raised", raised[0])
        for self.requests, r in enumerate(self.fx.requests[self.requests:], self.requests):
            if "close" in r["request"] or "close_idle" in r["request"]:
                self.once("close", r["request"]["conv"])
                continue
            if "fyi" in r["request"]:
                if self.last["state"] == "OPEN":
                    raise Broken("state", f"{r['request']['packet']!r}, and the last read shows it open")
                if r["reply"]["result"] != "unknown":
                    self.once("end", r["request"]["conv"])
                continue
            if r["reply"]["result"] == "failed":
                self.tried_on.add(r["request"]["conv"])
            self.shown(r["request"]["conv"], r["request"]["packet"],
                       {"delivered": "sent", "resumed": "started", "unknown": "typed"}.get(r["reply"]["result"]),
                       r["request"], self.offers[self.requests])
        self.requests = len(self.fx.requests)
        popups = self.popups(N)
        for line in self.fx.gh[self.posts:]:
            self.once("ask", self.last["sha"], line.rpartition("=")[2])
            self.went = [w for w in self.went if w[0] != "ask" or w[1] == self.last["sha"]]  # wakes.duties keeps the last head
        self.posts = len(self.fx.gh)
        for text in popups[self.notices:]:
            if "is ready to merge" in text:
                self.once("ready", self.last["sha"])
                continue
            kinds = re.search(r" needs (.*) and no subscriber", text)[1].split(" ")
            self.allowed(kinds, text)
            missed = self.state(N).get("missed")
            if "+".join(kinds) != self.event()[1] or missed and about(missed) != self.event():
                raise Broken("popup", f"{text!r} for {missed and about(missed)}, and the PR shows {self.event()}")
            self.once("missed", self.event()[0])
        self.notices = len(popups)
        offline = {s["conv"] for s in self.state(N).get("subscribers") or [] if (s["offline"] or {}).get("why") == "no ack"}
        if (offline - self.offline) & self.hidden:
            raise Broken("offline", f"{offline & self.hidden} offline for a wake it was not shown")
        for k in offline - self.offline:
            last = next((g for g in reversed(self.got) if g["to"] == k), None)
            if last and self.unanswered(last) < ACK_S:
                raise Broken("offline", f"{k} offline for no ack {self.unanswered(last):.0f} s after its wake")
            self.gave_up[k] = self.checks + .5
        if self.held and (offline - self.offline) and self.held != self.event():
            raise Broken("offline", f"{offline - self.offline} offline for {self.held}, and the PR shows {self.event()}")
        self.offline = offline
        pending = self.state(N).get("pending") or {}
        self.held = about(pending) if pending.get("phase") == "delivered" else None
        offered = about(pending) if pending.get("phase") == "offered" else None
        if pending:
            self.tried_on = {*pending["tried"], *([pending["to"]] if pending["phase"] == "delivered" else [])}
        self.waiting = offered if self.paused() or (offered, self.now) != (self.event(), self.read_at) else None
        missed = self.state(N).get("missed")
        if self.missed and about(missed) != self.missed if missed else self.missed and not self.event()[1]:
            self.replaced[self.missed] = self.checks
        self.missed = about(missed) if missed else self.missed
        if pending.get("phase") == "retry":
            self.retry, self.retried = (about(pending), pending["to"], pending["due"]), self.checks
            undelivered = pending["key"] not in (self.state(N).get("delivered") or {})
            self.handed = bool(pending["tried"] and undelivered and pending["gen"] in self.typed)
        elif not pending:  # another state took its place
            self.retry = None
        self.checks += 1

    def allowed(self, kinds, text):
        if self.dropped().intersection(kinds):
            raise Broken("dropped", text)

    def shown(self, to, text, how, request=None, offer=None):
        """A wake's text tried on session to, how it got there: sent, started with it, or None when it did not; request
        is its send and offer the gen it sent, None for one a resume showed."""
        head = re.match(r"WAKE (\S+) · \S+ @ (\S+)", text)
        thread = re.search(r"^thread: a\.py:3 rev: (\S+) (\S+)$", text, re.M)
        event = head[2], head[1], thread[2] if thread else ""
        self.allowed(head[1].split("+"), text)
        if event != self.event():
            raise Broken("state", f"{event} to {to}, and the last read shows {self.event()}")
        if thread and thread[1] != self.last["text"]:
            raise Broken("text", f"{event} says {thread[1]!r}, and the last read {self.last['text']!r}")
        if self.retry and self.retry[:2] == (event, to) and self.t < self.retry[2] and event not in self.due \
                and not self.handed \
                and max(self.moved.get(to, 0), self.left.get(to, 0)) <= self.retried:
            raise Broken("early", f"{event} to {to} {self.retry[2] - self.t:.0f} s before its retry is due")
        self.retry = None
        if how == "typed":
            self.typed.add(offer)
        if how == "started":
            self.begun[to] = event
        if how in ("typed", None):
            if how:
                self.due.discard(event)
            self.tried(event)
            return
        if request is None and self.out and self.out["conv"] != to:
            self.beside.append(self.out)
        elif any(request is b for b in self.beside):  # so two sessions have it: that send's answer comes too late
            return
        if (self.now[0], event) in self.answered:
            raise Broken("acked", f"{event} again, though a session acked it")
        before = self.before(self.now[0], event)
        if before and before["check"] >= max(self.moved.get(to, 0), self.left.get(before["to"], 0),
                                                 self.gave_up.get(before["to"], 0)) \
                and self.unanswered(before) < ACK_S:
            raise Broken("once", f"{event} to {to} after {before['to']}")
        self.unmarked.discard(event)
        self.got.append({"period": self.now[0], "event": event, "to": to, "at": self.t, "check": self.checks})
        self.hidden.discard(to)
        self.due.discard(event)
        self.seen = self.now


def drawn(seed, mode):
    """Seed's history, of two kinds: up to two sessions watch, both kinds open, then LENGTH of mode's steps by their
    weights."""
    steps = MODES[mode]
    r, names = random.Random(seed), list(steps)
    picks, kinds = r.choices(names, [steps[n][0] for n in names], k=LENGTH), r.sample(prstate.FLAGS, 2)
    return [*(("watch", k) for k in r.sample(SESSIONS, r.randrange(3))),
            ("flags", "+".join(sorted(kinds, key=prstate.FLAGS.index))), *((n, *steps[n][1](r, kinds)) for n in picks)]


def play(history):
    """(the promise the history breaks, what broke it, how many of its steps ran) or None, and its messages and doc."""
    t, ran = History(), 0
    with contextlib.redirect_stderr(t.log):
        t.setUp()
        try:
            for ran, (name, *args) in enumerate(history, 1):
                t.rule_steps = t.rule_steps or name in RULE
                getattr(t, name)(*args)
                t.check()
            t.finish()
            return None, (t.fx.log, t.state(N))
        except Broken as e:
            return (*e.args, ran), (t.fx.log, t.state(N))
        finally:
            t.doCleanups()


def shortest(history, promise):
    """The history less each step it breaks promise without."""
    i = len(history)
    while i:
        i -= 1
        less = history[:i] + history[i + 1:]
        broken = play(less)[0]
        if broken and broken[0] == promise:
            history, i = less[:broken[2]], min(len(less), broken[2])
    return history


def run(job):
    seed, mode = job
    return seed, *play(drawn(seed, mode))


def main(mode, count):
    found, digest, messages = {}, hashlib.sha256(), 0
    with multiprocessing.get_context("fork").Pool() as pool:
        for seed, broken, (log, doc) in pool.imap(run, ((seed, mode) for seed in range(count)), 8):
            messages += len(log)
            digest.update(re.sub(r'"gen": "[0-9a-f]+"', "", json.dumps([seed, log, doc], sort_keys=True)).encode())
            if broken:
                found.setdefault(broken[0], [seed, 0])[1] += 1
    print(f"{mode}: {count} histories, {messages} messages, {digest.hexdigest()[:16]}, "
          f"{sum(n for _, n in found.values())} break a promise")
    for promise, (seed, n) in found.items():
        history = shortest(drawn(seed, mode), promise)
        print(f"\n{promise}: {n} histories, the first seed {seed}: {play(history)[0][1]}", *history, sep="\n  ")
    return bool(found)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[2] not in MODES or not sys.argv[3].isdecimal():
        sys.exit("usage: rules_histories.py <cos checkout> none|rules <histories>")
    sys.exit(main(sys.argv[2], int(sys.argv[3])))
