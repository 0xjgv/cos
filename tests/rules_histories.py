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
    "push": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "watch": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "end": (2, lambda r, kinds: (r.choice(SESSIONS),)),
    "die": (3, lambda r, kinds: (r.choice(SESSIONS),)),
    "resume": (5, lambda r, kinds: (r.choice(SESSIONS),)),
}
RULE = {"rule": (9, lambda r, kinds: (r.choice(("*", "o/r#1")), some(r, kinds, .5), r.choice((None, 30, 90, 400))))}


class Broken(Exception):
    """A promise a history breaks: its name, and what broke it."""


class Store:
    """wakes.db's docs in memory, read and written as wakes.read and wakes.write do, one writer at a time: a history
    runs in one thread, and without the file it takes a tenth of the time."""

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
        self.due = None                                     # the event a rule's start or end made new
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
        turned = turned.intersection(shown)  # a kind that closed as its rule ended changes nothing the PR shows
        period = self.now[0] if turned else self.read_at[0]
        self.now = self.seen = self.read_at = period, frozenset(self.dropped().intersection(shown))
        if turned and (period, self.event()) not in [(g["period"], g["event"]) for g in self.got]:
            self.due = self.event()
        if self.due != self.event():
            self.due = None
        if self.got and self.got[-1]["event"] != self.event(()):
            self.got[-1]["passed"] = True
        self.texts[self.now[0], self.event()].add(self.last["text"])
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
        if event[1] and not missed:
            if event not in [g["event"] for g in self.got]:
                raise Broken("told", f"nobody was shown {event}")
            if event == self.due:
                raise Broken("told", f"nobody was shown {event} since a rule changed what the PR shows")
        self.due = None

    def wait(self, seconds):
        self.move(seconds)
        self.run_pass()

    def ack(self, k):
        got = super().ack(N, k)
        if got["acked"]:
            sha, flags, thread = got["key"].split("/")[:3]
            self.answered.add((self.now[0], (sha, flags, thread)))
            self.lets_go(k)
            if "pr-comments" in flags:
                self.commented.add(sha)

    def asks(self, k):
        """Session k asks for a wake: one nobody took is offered again, to k first, then to the others."""
        for other in SESSIONS if self.state(N).get("missed") else (k,):
            self.moved[h.conv(N, other)] = self.checks

    def holds(self, k):
        """The wake last shown, when session k was shown it and has not answered it nor ended, else None."""
        last = self.got[-1] if self.got else {}
        return last if last.get("to") == h.conv(N, k) and last["held"] else None

    def lets_go(self, k):
        if self.holds(k):
            self.got[-1]["held"] = False

    def push(self, k):
        self.asks(k)
        self.lets_go(k)
        self.call_subscribe(N, h.sub(N, k, push={"sha": self.pr["sha"], "at": int(self.t)}))

    def watch(self, k):
        self.live(N, k)
        self.asks(k)
        self.call_subscribe(N, h.sub(N, k))

    def die(self, k):
        self.live(N, k, False)

    def end(self, k):
        self.die(k)
        self.lets_go(k)
        self.session(N, k, False)

    def resume(self, k):
        self.live(N, k)
        self.asks(k)
        holds = self.holds(k)
        kept = self.state(N).get("missed") and h.conv(N, k) in [s["conv"] for s in self.state(N).get("subscribers", ())]
        texts = [text for _, text in wakes.session(h.conv(N, k), True, now=self.t)]
        for text in texts:
            self.shown(h.conv(N, k), text, "started")
        if holds and not texts and holds["how"] == "sent":
            self.hidden.add(h.conv(N, k))
            kept = kept or not holds["passed"]
            if self.now[1] and not holds["passed"]:
                self.due = holds["event"]
        if kept and not texts:  # a rule kept a wake from it
            self.seen = self.read_at = self.now
        self.run_pass()

    def rule(self, scope, kinds, seconds):
        with wakes.editing(*rules.ROW) as doc:
            rules.put(doc, scope, "kinds", {
                "value": ",".join(f"-{k}" for k in kinds.split("+")), "by": "shell", "at": wakes.iso(self.t),
                "expires": wakes.iso(self.t + seconds) if seconds else None} if kinds else None, self.t)
        self.turned()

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
        if not how:
            return
        if (self.now[0], event) in self.answered:
            raise Broken("acked", f"{event} again, though a session acked it")
        before = [g for g in self.got if (g["period"], g["event"], g["to"]) == (self.now[0], event, to)]
        if before and self.moved.get(to, 0) <= before[-1]["check"] and self.t - before[-1]["at"] < ACK_S:
            raise Broken("once", f"{event} to {to} again")
        self.got.append({"period": self.now[0], "event": event, "to": to, "how": how, "at": self.t,
                         "check": self.checks, "held": True, "passed": False})
        self.hidden.discard(to)
        self.due = None if event == self.due else self.due
        self.seen = self.now


def drawn(seed, steps):
    """Seed's history, of two kinds: up to two sessions watch, both kinds open, then LENGTH of steps by their weights."""
    r, names = random.Random(seed), list(steps)
    picks, kinds = r.choices(names, [steps[n][0] for n in names], k=LENGTH), r.sample(prstate.FLAGS, 2)
    return [*(("watch", k) for k in r.sample(SESSIONS, r.randrange(3))), ("flags", "+".join(sorted(kinds, key=prstate.FLAGS.index))),
            *((n, *steps[n][1](r, kinds)) for n in picks)]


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
    seed, steps = job
    return seed, *play(drawn(seed, {**STEPS, **RULE} if steps == "rules" else STEPS))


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
        history = shortest(drawn(seed, {**STEPS, **RULE} if mode == "rules" else STEPS), promise)
        print(f"\n{promise}: {n} histories, the first seed {seed}: {play(history)[0][1]}", *history, sep="\n  ")
    return bool(found)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[2] not in ("none", "rules") or not sys.argv[3].isdecimal():
        sys.exit("usage: rules_histories.py <cos checkout> none|rules <histories>")
    sys.exit(main(sys.argv[2], int(sys.argv[3])))
