"""Random histories of one PR's wakes: what GitHub shows, reads, acks, pushes, sessions that end, die and resume, and in
mode rules `cos set ... kinds` rules that start and end between any two of them. tests/rules_histories.md says what it
checks, how to run it and how to add a step or a promise."""
import collections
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
    "read": (7, lambda r, kinds: ()),
    "settle": (2, lambda r, kinds: ()),
    "wait": (3, lambda r, kinds: (r.choice((10, 60, 300, 601)),)),
    "ack": (3, lambda r, kinds: (r.choice(SESSIONS),)),
    "push": (2, lambda r, kinds: (r.choice(SESSIONS), r.random() < .5)),
    "watch": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "end": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "die": (3, lambda r, kinds: (r.choice(SESSIONS),)),
    "resume": (5, lambda r, kinds: (r.choice(SESSIONS),)),
}
RULE = {"rule": (9, lambda r, kinds: (r.choice(("*", "o/r#1")), some(r, kinds, .5), r.choice((None, 30, 90, 400))))}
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
        self.pr = {"flags": "", "text": "one", "thread": "T1", "sha": "1aaaaaa"}  # what GitHub shows
        self.last = dict(self.pr)                           # what the last read found
        self.periods, self.now, self.seen = 1, (0, frozenset()), (0, frozenset())  # (period, the open kinds dropped)
        self.read_at = self.now                             # the period of the last read, and the kinds it dropped
        self.got, self.answered = [], set()                 # each wake shown to a session; (period, event) acked
        self.texts = collections.defaultdict(set)           # (period, event): the thread texts read in it
        self.checks, self.moved = 1, {}                     # the next check; session: the one it last asked for a wake at
        self.commented = set()                              # the heads whose comment an ack answered
        self.hidden, self.offline = set(), set()            # sessions resumed without the wake they hold; ones offline
        self.due = set()                                    # events to show: new by a rule, or kept from a session by one
        self.kept = set()                                   # those kept from a resumed session, with no read since
        self.again = {}                                     # event: how many of got were before a rule kept it
        self.left = {}                                      # session: the check it last ended at
        self.requests = self.notices = 0                    # how many of fx's were checked

    # What holds now

    def dropped(self):
        return rules.dropped(wakes.read_rules(), URL, self.t)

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

    # Steps

    def flags(self, value):
        self.pr["flags"] = value

    def text(self, value):
        self.pr["text"] = value

    def thread(self, value):
        self.pr["thread"] = value

    def sha(self, value):
        self.pr["sha"] = value

    def read(self):
        """A pass that reads the PR: what an earlier one left asked for goes first, on the read before."""
        self.move(60)
        wakes.drain(self.clock, self.fx, set())
        self.check()
        turned = self.read_at[1] ^ self.now[1]
        self.last = dict(self.pr)
        if self.last["sha"] in self.commented:
            self.last["flags"] = re.sub(r"\+?pr-comments", "", self.last["flags"])
        flags, shown = tuple(f for f in self.pr["flags"].split("+") if f), self.last["flags"].split("+")
        moved = bool(turned)
        turned = turned.intersection(shown)  # a kind that closed as its rule ended changes nothing the PR shows
        period = self.now[0] if turned else self.read_at[0]
        self.now = self.seen = self.read_at = period, frozenset(self.dropped().intersection(shown))
        if turned and not self.before(period, self.event()):
            self.due.add(self.event())
        if moved or self.event() in self.kept:  # this read decides what goes out: texts count from it
            self.kept.discard(self.event())
            self.texts.pop((period, self.event()), None)
        self.texts[period, self.event()].add(self.last["text"])
        threads = [dict(h.THREAD, id=self.last["thread"], url=self.last["thread"], body=self.last["text"])]
        self.observe(N, sha=self.last["sha"], flags=flags, threads=threads if "review-threads" in flags else [])

    def settle(self):
        """Every session can be reached, and reads go on until the PR's event is settled."""
        for k in SESSIONS:
            self.live(N, k)
        reads, period = 0, None
        while reads < 3:
            self.read()
            self.check()
            reads, period = reads + 1 if self.now[0] == period else 1, self.now[0]
        event, missed = self.event(), self.state(N).get("missed")
        if event[1] and not (missed and about(missed) == event):
            if event not in [g["event"] for g in self.got]:
                raise Broken("told", f"nobody was shown {event}")
            if event in self.due:
                raise Broken("told", f"nobody was shown {event} since a rule changed or kept it")

    def wait(self, seconds):
        self.move(seconds)
        self.run_pass()

    def ack(self, k):
        got = super().ack(N, k)
        if got["acked"]:
            event = about(got)
            shown = [g["period"] for g in self.got if g["event"] == event]
            self.answered.add((max(shown, default=self.now[0]), event))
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
        self.call_subscribe(N, h.sub(N, k, push={"sha": self.pr["sha"], "at": int(self.t)}), branch=forwarded)

    def watch(self, k):
        self.live(N, k)
        self.asks(k)
        self.call_subscribe(N, h.sub(N, k))

    def die(self, k):
        self.live(N, k, False)

    def end(self, k):
        self.die(k)
        self.left[h.conv(N, k)] = self.checks
        self.session(N, k, False)

    def resume(self, k):
        self.live(N, k)
        self.asks(k)
        me, doc = h.conv(N, k), self.state(N)
        pending, missed = doc.get("pending") or {}, doc.get("missed")
        waits = bool(wakes.held(doc, me)) and not pending.get("started") or \
            bool(missed) and not doc.get("owner") and any(s["conv"] == me for s in doc.get("subscribers", ()))
        texts = [text for _, text in wakes.session(me, True, now=self.t)]
        for text in texts:
            self.fx.log.append(f"replay {me} {text}")
            self.shown(me, text, "started")
        if waits and not texts:  # a rule kept the wake from it
            self.hidden.add(me)
            self.keep(about(pending if wakes.held(doc, me) else missed))
            self.kept.add(about(pending if wakes.held(doc, me) else missed))
        self.run_pass()

    def rule(self, scope, kinds, seconds):
        with wakes.editing(*rules.ROW) as doc:
            rules.put(doc, scope, "kinds", {
                "value": ",".join(f"-{k}" for k in kinds.split("+")), "by": "shell", "at": wakes.iso(self.t),
                "expires": wakes.iso(self.t + seconds) if seconds else None} if kinds else None, self.t)
        self.turned()

    def before(self, period, event):
        """The last time a session was shown event in period, since a rule kept it from one, else None."""
        return next((g for g in reversed(self.got[self.again.get(event, 0):])
                     if (g["period"], g["event"]) == (period, event)), None)

    def keep(self, event):
        """A rule keeps event's wake from a session: it is due as if nobody was shown it."""
        self.due.add(event)
        self.again[event] = len(self.got)

    # Promises

    def check(self):
        """The promises, on what the last step did."""
        raised = re.search(r"^cos wakes: .*: \w+(Error|Exception): .*", self.log.getvalue(), re.M)
        if raised:
            raise Broken("raised", raised[0])
        for r in self.fx.requests[self.requests:]:
            self.shown(r["request"]["conv"], r["request"]["packet"],
                       {"delivered": "sent", "resumed": "started"}.get(r["reply"]["result"]))
        self.requests = len(self.fx.requests)
        popups = self.popups(N)
        for text in popups[self.notices:]:
            self.allowed(re.search(r" needs (.*) and no subscriber", text)[1].split(" "), text)
        self.notices = len(popups)
        offline = {s["conv"] for s in self.state(N).get("subscribers") or [] if (s["offline"] or {}).get("why") == "no ack"}
        if (offline - self.offline) & self.hidden:
            raise Broken("offline", f"{offline & self.hidden} offline for a wake it was not shown")
        self.offline = offline
        pending = self.state(N).get("pending") or {}
        if pending.get("phase") == "offered":  # the step's pass did not try it: it waits for a rule
            self.keep(about(pending))
        self.checks += 1

    def allowed(self, kinds, text):
        if self.dropped().intersection(kinds):
            raise Broken("dropped", text)

    def shown(self, to, text, how):
        """A wake's text tried on session to, how it got there: sent, started with it, or None when it did not."""
        head = re.match(r"WAKE (\S+) · \S+ @ (\S+)", text)
        thread = re.search(r"^thread: a\.py:3 rev: (\S+) (\S+)$", text, re.M)
        event = head[2], head[1], thread[2] if thread else ""
        self.allowed(head[1].split("+"), text)
        texts = self.texts.get((self.now[0], event))
        if thread and texts and thread[1] not in texts:
            raise Broken("text", f"{event} says {thread[1]!r}, and the reads since the last rule change {texts}")
        self.kept.discard(event)
        if not how:
            return
        if (self.now[0], event) in self.answered:
            raise Broken("acked", f"{event} again, though a session acked it")
        before = self.before(self.now[0], event)
        if before and before["check"] >= max(self.moved.get(to, 0), self.left.get(before["to"], 0)) \
                and self.t - before["at"] < ACK_S:
            raise Broken("once", f"{event} to {to} after {before['to']}")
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
                getattr(t, name)(*args)
                t.check()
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
