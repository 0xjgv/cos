"""Random histories of one PR's wakes: what GitHub shows, reads, acks, pushes, sessions that end, die and resume, and in
mode rules `cos set ... kinds` rules that start and end between any two of them. tests/rules_histories.md says what it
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

N, START, ACK_S, LENGTH = 1, 1_800_000_000.0, 600, 40
READS = 1  # how many reads of an unchanged PR may pass before a wake that a session came back for gets to one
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
        self.checks, self.moved = 1, {}                     # the next check; session: the one it last asked for a wake at
        self.commented = set()                              # the heads whose comment an ack answered
        self.hidden, self.offline = set(), set()            # sessions resumed without the wake they hold; ones offline
        self.broken = None                                  # what a step taken during a send broke
        self.held = None                                    # the event a session holds
        self.due = set()                                    # events to show: new by a rule, or kept from a session by one
        self.missed, self.replaced = None, {}               # the event missed; event: the check another took its place at
        self.new = {}                                       # event: the check of the read at which a rule made it new
        self.again = {}                                     # event: how many of got were before a rule kept it
        self.left = {}                                      # session: the check it last ended at
        self.retry, self.retried = None, 0                  # (event, the session it goes to, due) of a retry a timer holds, and the last check that saw it
        self.astray = None                                  # a session whose last send went to where it ran before
        self.out = False                                    # whether a wake is on its way to a session
        # event: {"came": the sessions that resumed for it and were shown nothing, "since": how many requests fx had
        # answered by then, "tried": those it was tried on in this step, "reads": how many showed it since, "usual":
        # whether it goes in the usual order: to the PR's owner first, since the session held it or another event's
        # wake was taken since}
        self.owed = {}
        self.begun = {}                                     # session: the event its process started with
        self.queued = False                                 # whether the last step left an offer for the next pass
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
        self.check(timers=False)
        turned = self.read_at[1] ^ self.now[1]
        self.last, was = dict(self.pr), (self.event(), self.read_at)
        if self.last["sha"] in self.commented:
            self.last["flags"] = re.sub(r"\+?pr-comments", "", self.last["flags"])
        flags, shown = tuple(f for f in self.pr["flags"].split("+") if f), self.last["flags"].split("+")
        turned = turned.intersection(shown)  # a kind that closed as its rule ended changes nothing the PR shows
        period = self.now[0] if turned else self.read_at[0]
        self.now = self.seen = self.read_at = period, frozenset(self.dropped().intersection(shown))
        if turned and not self.before(period, self.event()):
            self.due.add(self.event())
            self.new[self.event()] = self.checks
        threads = [dict(h.THREAD, id=self.last["thread"], url=self.last["thread"], body=self.last["text"])]
        for event, owed in self.owed.items():
            owed["reads"] = owed["reads"] + 1 if (event, self.now) == was and event == self.event() else 0
        self.observe(N, sha=self.last["sha"], flags=flags, threads=threads if "review-threads" in flags else [])

    def blip(self, flags):
        """The PR shows other flags for one read."""
        self.pr["flags"], was = flags, self.pr["flags"]
        self.read()
        self.check()
        self.pr["flags"] = was

    def settle(self):
        """Every session can be reached, and reads go on until the PR's event is settled."""
        self.fx.replies.clear()
        for k in SESSIONS:
            self.live(N, k)
        reads, period = 0, None
        while reads < 3:
            self.read()
            self.check()
            reads, period = reads + 1 if self.now[0] == period else 1, self.now[0]
        event, doc = self.event(), self.state(N)
        missed, pending = doc.get("missed"), doc.get("pending") or {}
        if event[1] and not (missed and about(missed) == event) and \
                not (pending.get("phase") == "retry" and about(pending) == event):
            if event not in [g["event"] for g in self.got]:
                raise Broken("told", f"nobody was shown {event}")
            if event in self.due:
                raise Broken("told", f"nobody was shown {event} since a rule changed or kept it")

    def wait(self, seconds):
        self.move(seconds)
        self.run_pass()

    def ack(self, k):
        me, doc = h.conv(N, k), self.state(N)
        missed, last = doc.get("missed"), self.got[-1] if self.got else {}
        got = super().ack(N, k)
        if not got["acked"] and missed and last.get("to") == me and last["event"] == about(missed) \
                and last["check"] > max(self.new.get(last["event"], 0), self.replaced.get(last["event"], 0)) \
                and (not doc.get("pending") or about(doc["pending"]) == about(missed) and self.now != self.read_at) \
                and me not in self.hidden and any(s["conv"] == me and s["status"] != "declined" for s in doc.get("subscribers", ())):
            raise Broken("late", f"{me} was the last one shown {about(missed)}, which is missed, and its ack is refused")
        if got["acked"]:
            event = about(got)
            shown = [g["period"] for g in self.got if g["event"] == event]
            self.answered.add((max(shown, default=self.now[0]), event))
            self.due.discard(event)
            self.owed.pop(event, None)
            if "pr-comments" in event[1]:
                self.commented.add(event[0])

    def asks(self, k):
        """Session k asks for a wake: one nobody took is offered again, to k first, then to the others."""
        for other in SESSIONS if self.state(N).get("missed") else (k,):
            self.moved[h.conv(N, other)] = self.checks

    def push(self, k, forwarded):
        """A push of the head GitHub shows: forwarded by its branch once the PR was found, or carried by a subscribe."""
        self.asks(k)
        missed = self.state(N).get("missed")
        self.call_subscribe(N, h.sub(N, k, push={"sha": self.pr["sha"], "at": int(self.t)}), branch=forwarded)
        if missed and "missed" not in self.state(N):
            self.due.discard(about(missed))
            if about(missed)[0] != self.pr["sha"]:  # the push answered it
                self.owed.pop(about(missed), None)

    def watch(self, k):
        self.live(N, k)
        self.asks(k)
        self.call_subscribe(N, h.sub(N, k))

    def join(self, k):
        """Session k runs cos watch, and the next step comes before the next pass."""
        self.live(N, k)
        self.asks(k)
        wakes.subscribe(URL, h.sub(N, k), now=self.t)
        self.queued = True

    def die(self, k):
        self.live(N, k, False)

    def end(self, k):
        self.die(k)
        self.left[h.conv(N, k)] = self.checks
        for owed in self.owed.values():
            owed["came"].discard(h.conv(N, k))
        self.session(N, k, False)
        doc = self.state(N)
        if "missed" in doc and "pending" not in doc:  # nobody is left to take it
            self.tried(about(doc["missed"]))

    def resume(self, k):
        self.live(N, k)
        self.asks(k)
        me, doc = h.conv(N, k), self.state(N)
        pending, missed = doc.get("pending") or {}, doc.get("missed")
        misses = missed and not doc.get("owner") and any(
            s["conv"] == me and s["status"] != "declined" for s in doc.get("subscribers", ()))
        texts = [text for _, text in wakes.session(me, True, now=self.t)]
        for text in texts:
            self.fx.log.append(f"replay {me} {text}")
            self.shown(me, text, "started")
        holds = wakes.held(doc, me) and (self.begun.get(me) != about(pending) or not wakes.held(self.state(N), me))
        if (holds or misses) and not texts:
            event = about(pending if holds else missed)
            if event == self.event() and self.now == self.read_at and not self.out:
                raise Broken("back", f"{me} came back for {event}, which the PR shows, and was shown nothing")
            owed = self.owed.setdefault(event, {"came": set(), "since": len(self.fx.requests), "tried": set(), "reads": 0,
                                                 "usual": bool(holds)})
            owed["came"].add(me)
            if pending.get("phase") != "offered":
                self.hidden.add(me)
                self.keep(event)
        self.run_pass()

    def unread(self, k):
        """Session k's next sends are typed, and nothing says that it read them."""
        self.fx.replies[h.conv(N, k)] = "unknown"

    def meanwhile(self, step, k):
        """Session k takes step while the next wake is on its way to another session, or, resuming, to itself: to where
        it ran before, which then fails, unless it came back for that wake and so is where the send goes. Steps that
        wait for one send are all taken during it, in their order."""
        earlier = self.fx.during

        def during(request):
            if earlier:
                earlier(request)
            if "packet" in request and (step == "resume" or request["conv"] != h.conv(N, k)):
                came = h.conv(N, k) in self.owed.get(self.event(), {"came": ()})["came"]
                self.fx.during = None
                with mock.patch.object(self, "run_pass"), mock.patch.object(self, "out", True):
                    try:
                        getattr(self, step)(k)
                    except Broken as e:  # the pass would log it as a failed send
                        self.broken = e
                if request["conv"] == h.conv(N, k) and not came:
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
        """Each session that came back for a wake can be reached from now on, and every one when it goes in the usual
        order: the event, while the PR shows it, gets to a session within ten reads, since one marked offline gets its
        turn only once each active one waits longer, by its misses, than the minute between two reads."""
        if not self.owed:
            return
        self.fx.during = None  # a step that still waits for a send is not taken
        for who in [who for owed in self.owed.values() for who in owed["came"]]:
            self.fx.replies.pop(who, None)
        for owed in self.owed.values():
            if owed["usual"]:
                self.fx.replies.clear()
            owed["usual"] = True
        for step, *args in (("read",), ("read",), ("wait", 3601), *[("read",)] * 10):
            if not self.owed:
                break
            getattr(self, step)(*args)
            self.check()
        owed = self.owed.get(self.event())
        if owed and self.now == self.read_at and owed["came"].intersection(self.fx.live):
            raise Broken("back", f"{sorted(owed['came'])} came back for {self.event()}, and nobody has it")

    def check(self, timers=True):
        """The promises, on what the last step did; timers is whether its pass has fired the timers due."""
        if self.broken:
            raise self.broken
        self.arrived()
        raised = re.search(r"^cos wakes: .*: \w+(Error|Exception): .*", self.log.getvalue(), re.M)
        if raised:
            raise Broken("raised", raised[0])
        for self.requests, r in enumerate(self.fx.requests[self.requests:], self.requests):
            self.shown(r["request"]["conv"], r["request"]["packet"],
                       {"delivered": "sent", "resumed": "started", "unknown": "typed"}.get(r["reply"]["result"]))
        self.requests = len(self.fx.requests)
        popups = self.popups(N)
        for text in popups[self.notices:]:
            kinds = re.search(r" needs (.*) and no subscriber", text)[1].split(" ")
            self.allowed(kinds, text)
            missed = self.state(N).get("missed")
            if "+".join(kinds) != self.event()[1] or missed and about(missed) != self.event():
                raise Broken("popup", f"{text!r} for {missed and about(missed)}, and the PR shows {self.event()}")
        self.notices = len(popups)
        # One whose send failed as it came back elsewhere is offline until its miss is over, which finish waits for.
        active = {s["conv"] for s in self.state(N).get("subscribers", ()) if s["status"] == "active"}
        for event, owed in self.owed.items():
            can = {who for who in owed["came"] & active - owed["tried"]
                   if who in self.fx.live and who not in self.fx.replies}
            if timers and can and not owed["usual"] and (event, self.read_at) == (self.event(), self.now) and (
                    owed["tried"] or owed["reads"] > READS):
                raise Broken("back", f"{sorted(can)} came back for {event}, and nobody has it")
            owed["tried"] = set()
        offline = {s["conv"] for s in self.state(N).get("subscribers") or [] if (s["offline"] or {}).get("why") == "no ack"}
        if (offline - self.offline) & self.hidden:
            raise Broken("offline", f"{offline & self.hidden} offline for a wake it was not shown")
        if self.held and (offline - self.offline) and self.held != self.event():
            raise Broken("offline", f"{offline - self.offline} offline for {self.held}, and the PR shows {self.event()}")
        self.offline = offline
        pending = self.state(N).get("pending") or {}
        self.held = about(pending) if pending.get("phase") == "delivered" else None
        if pending.get("phase") == "offered" and not self.queued:  # the step's pass did not try it: it waits for a rule
            self.keep(about(pending))
        missed = self.state(N).get("missed")
        if self.missed and about(missed) != self.missed if missed else self.missed and not self.event()[1]:
            self.replaced[self.missed] = self.checks
        self.missed = about(missed) if missed else self.missed
        if pending.get("phase") == "retry":
            self.retry, self.retried = (about(pending), pending["to"], pending["due"]), self.checks
        elif not pending:  # another state took its place
            self.retry = None
        self.checks, self.queued = self.checks + 1, False

    def allowed(self, kinds, text):
        if self.dropped().intersection(kinds):
            raise Broken("dropped", text)

    def shown(self, to, text, how):
        """A wake's text tried on session to, how it got there: sent, started with it, or None when it did not."""
        head = re.match(r"WAKE (\S+) · \S+ @ (\S+)", text)
        thread = re.search(r"^thread: a\.py:3 rev: (\S+) (\S+)$", text, re.M)
        event = head[2], head[1], thread[2] if thread else ""
        self.allowed(head[1].split("+"), text)
        if event != self.event():
            raise Broken("state", f"{event} to {to}, and the last read shows {self.event()}")
        if thread and thread[1] != self.last["text"]:
            raise Broken("text", f"{event} says {thread[1]!r}, and the last read {self.last['text']!r}")
        if self.retry and self.retry[:2] == (event, to) and self.t < self.retry[2] and event not in self.due \
                and max(self.moved.get(to, 0), self.left.get(to, 0)) <= self.retried:
            raise Broken("early", f"{event} to {to} {self.retry[2] - self.t:.0f} s before its retry is due")
        self.retry = None
        owed = self.owed.get(event)
        if how in ("sent", "started"):
            for other in self.owed:
                self.owed[other]["usual"] = True
        if how == "started" or how and owed and to in owed["came"]:
            self.begun[to] = event
        if owed and self.requests >= owed["since"]:
            if how in ("sent", "started"):
                del self.owed[event]
            elif how is None:
                owed["tried"].add(to)
            else:  # unknown: the next read goes on
                owed["tried"].clear()
        if how in ("typed", None):
            if how:
                self.due.discard(event)
            self.tried(event)
            if owed:
                self.keep(event)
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
            got = list(t.fx.log), t.state(N)
            t.finish()
            return None, got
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
