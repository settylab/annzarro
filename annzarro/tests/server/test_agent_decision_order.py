"""The order in which a user decided holds, whatever the network does with the requests and the replies.

Two simulated pages work on the real routes. Every request and every reply may be late, overtaken or lost. When everything has arrived,
what each agent may do is never above what the user said last, judged by the order in which the user PRESSED (not by the order in which
the server heard).

A program of a run is a list of steps made from a seed before anything runs: ``press`` (a page sends a request), ``poll`` (it asks for
the state), ``hear`` (the server gets a request), ``hear2`` (it gets two, at the same time where there are two workers), ``see`` (the
page gets the reply), ``lose_request`` and ``lose_reply``. A step that does not apply is passed over, so a program with steps taken out is
still a program; that is how a failing one is shortened. What is neither heard nor lost at the end is heard then.

``ANNZARRO_DECISION_RUNS`` raises the number of runs of one process, ``ANNZARRO_DECISION_PAIR_RUNS`` that of two.
"""
import json
import multiprocessing
import os
import random
import threading

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import activity, grants, levels, owner, store
from annzarro.tests.server.agent_helpers import make_world

RUNS = int(os.environ.get("ANNZARRO_DECISION_RUNS", "600"))               # chosen: well under a minute
PAIR_RUNS = int(os.environ.get("ANNZARRO_DECISION_PAIR_RUNS", "300"))
SEED = 20261219
PAGES = ("a" * 16, "b" * 16)
API = "/api/v1/agent/"
DATA, MORE = "a.zarr", "b.zarr"
LEVEL_RANK = {"ask": 0, "add": 1, "change": 2}
IMAGE_RANK = {"off": 0, "ask": 1, "on": 2}

# what a press can be: (operation, its choices). Pause and Resume are one button: the tab offers the one or the other. An operation on one agent takes the agent's number as well
ON_ONE = {"allow": (False, True), "deny": (None,), "revoke": (None,), "level": ("ask", "add", "change"), "pause_or_resume": (None,),
          "images": ("off", "ask", "on"), "values": (False, True), "view": (False, True), "add_dataset": (None,)}
ON_ALL = {"revoke_all": (None,), "pause_or_resume_all": (None,), "lock": (None,), "unlock": (None,)}
# runs in which few kinds of choice meet find more than runs in which everything happens once
THEMES = (("level",), ("level",), ("level", "pause_or_resume"), ("level", "pause_or_resume"), ("level", "pause_or_resume_all"),
          ("level", "pause_or_resume_all"), ("level", "lock", "unlock"), ("lock", "unlock"), ("images",), ("values",), ("view",),
          ("pause_or_resume",), ("pause_or_resume_all",), ("allow", "deny", "view"), ("allow", "deny", "revoke", "level"),
          ("images", "values", "view", "add_dataset", "revoke_all"), tuple(ON_ONE) + tuple(ON_ALL))


# ---- a program --------------------------------------------------------------------------------------------------------------

def make_program(seed, pairs=False):
    """``(start, steps)``, from the seed alone."""
    rng = random.Random(seed)
    theme = rng.choice(THEMES)
    start = {"status": ["pending" if rng.random() < (0.8 if "allow" in theme else 0.1) else "allowed" for _ in range(2)],
             "second_page_locked": rng.random() < (0.8 if "unlock" in theme else 0.05),
             "paused": rng.choice(("none", "one", "all")) if {"pause_or_resume", "pause_or_resume_all"} & set(theme) else "none"}
    steps, waiting, heard, number = [], [], [], 0
    presses = rng.randint(2, 5)
    main_agent = rng.randrange(2)
    while presses or waiting or heard:
        pick = rng.random()
        if presses and pick < 0.4:
            op = rng.choice(theme)
            agent = None if op in ON_ALL else (main_agent if rng.random() < 0.9 else 1 - main_agent)
            steps.append(("press", rng.randrange(2), op, agent, rng.choice((ON_ONE if op in ON_ONE else ON_ALL)[op]), number))
            waiting.append(number)
            number, presses = number + 1, presses - 1
        elif pick < 0.46 and number < 30:
            steps.append(("poll", rng.randrange(2), number))
            waiting.append(number)
            number += 1
        elif waiting and pick < 0.75:
            if pairs and len(waiting) > 1 and rng.random() < 0.5:
                two = rng.sample(waiting, 2)
                for one in two:
                    waiting.remove(one)
                steps.append(("hear2", *two))
                heard += two
            else:
                one = waiting.pop(rng.randrange(len(waiting)))
                if rng.random() < 0.05:
                    steps.append(("lose_request", one))
                else:
                    steps.append(("hear", one))
                    heard.append(one)
        elif heard:
            one = heard.pop(rng.randrange(len(heard)))
            steps.append(("lose_reply" if rng.random() < 0.1 else "see", one))
    return start, steps


# ---- a page -----------------------------------------------------------------------------------------------------------------

class Request:
    def __init__(self, page, said, method, path, body, token):
        self.page, self.said, self.method, self.path, self.body, self.token = page, said, method, path, body, token
        self.epoch, self.status, self.answer, self.lost = page.epoch, None, None, False


class SimPage:
    """The page's rules: it presses only what it shows as offered, sends the ``version`` it shows (where the server gives one), and shows an
    answer only if it showed no other since that request was sent."""

    def __init__(self, number, ids, token):
        self.number, self.ids, self.token, self.shown, self.epoch = number, ids, token, None, 0

    def row(self, agent):
        return next((g for g in (self.shown or {}).get("grants", []) if g["id"] == self.ids[agent]), None)

    def ask(self):
        return Request(self, None, "GET", "state", None, self.token) if self.token else None

    def press(self, config, op, agent, arg):
        """The request of this press, or None where the page does not offer it now."""
        if op == "pause_or_resume_all":
            op = "resume_all" if (self.shown or {}).get("paused") else "pause_all"
        elif op == "pause_or_resume":
            op = "resume" if (self.row(agent) or {}).get("paused") else "pause"
        said = (op, agent, arg)
        if op == "unlock":
            return None if self.token else Request(self, said, "POST", "owner", {"key": owner.make_unlock_key(config)[0]}, None)
        if self.token is None or self.shown is None:
            return None

        def send(path, body=None, seen=None, method="POST"):
            return Request(self, said, method, path, {**(body or {}), **({} if seen is None else {"version": seen})}, self.token)
        if op == "lock":
            return send("owner", method="DELETE")
        if op in ("pause_all", "resume_all", "revoke_all"):
            if not any(g["status"] in ("pending", "allowed") for g in self.shown["grants"]):
                return None
            if op == "revoke_all":
                return send("revoke-all")
            return send("pause-all", {"paused": op == "pause_all"}, self.shown.get("version") if op == "resume_all" else None)
        row = self.row(agent)
        if row is None or row["status"] != ("pending" if op in ("allow", "deny") else "allowed"):
            return None
        at, seen, paused = f"grants/{row['id']}/", row.get("version"), row["paused"] or self.shown["paused"]
        if op == "allow":
            return send(at + "allow", {"datasets": [DATA], "see_view": arg}, seen)
        if op in ("deny", "revoke"):
            return send(at + op)
        if op == "level":
            return None if paused else send(at + "level", {"level": arg, "page": PAGES[self.number]}, seen)
        if op in ("pause", "resume"):
            return None if self.shown["paused"] else send(at + op, None, seen if op == "resume" else None)
        if op in ("images", "values"):
            return send(at + "scope", {"dataset": DATA, op: arg}, seen)
        if op == "view":
            return send(at + "scope", {"see_view": arg}, seen)
        return None if MORE in row["datasets"] else send(at + "scope", {"dataset": MORE, "add": True}, seen)

    def see(self, request):
        status, answer, op = request.status, request.answer, request.said and request.said[0]
        if status == 403 and answer.get("error") == "locked":
            if request.token == self.token:
                self.token = self.shown = None
            return
        if op == "unlock":
            if status == 200 and self.token is None:
                self.token = answer["token"]
            return
        if op == "lock":
            if request.token == self.token:
                self.token = self.shown = None
            return
        if self.token is None or request.token != self.token or request.epoch != self.epoch:
            return                                             # older than what is shown, as far as this page can tell
        if status == 200 and request.method == "GET":
            self.shown = answer
        elif self.shown is None:
            return
        elif isinstance(answer.get("grants"), list) or "paused" in answer and "id" not in answer:
            self.shown = {**self.shown, **{k: answer[k] for k in ("paused", "version", "grants") if k in answer}}
        else:
            grant = answer if "id" in answer else answer.get("grant")
            if not isinstance(grant, dict):
                return
            self.shown = {**self.shown, "grants": [grant if g["id"] == grant["id"] else g for g in self.shown["grants"]]}
        self.epoch += 1


# ---- the server --------------------------------------------------------------------------------------------------------------

def _answer(client, method, path, body, token):
    reply = client.open(API + path, method=method, json=body, headers={owner.HEADER: token} if token else {})
    return reply.status_code, reply.get_json(silent=True) or {}


def _worker(app, pipe):
    client = app.test_client()
    while True:
        asked = pipe.recv()
        if asked is None:
            return
        pipe.send(_answer(client, *asked))


class Server:
    """The routes, in this process, or in two workers that share the state directory."""

    def __init__(self, app, workers=0):
        self.app, self.config, self.client, self.turn, self.workers = app, app.config, app.test_client(), 0, []
        context = multiprocessing.get_context("fork") if workers else None
        for _ in range(workers):
            here, there = context.Pipe()
            process = context.Process(target=_worker, args=(app, there), daemon=True)
            process.start()
            there.close()
            self.workers.append((process, here))

    def close(self):
        for process, pipe in self.workers:
            pipe.send(None)
            process.join(10)

    def hear(self, *requests):
        asked = [(r.method, r.path, r.body, r.token) for r in requests]
        if not self.workers:
            replies = [_answer(self.client, *one) for one in asked]
        else:
            self.turn += 1
            pipes = [self.workers[(self.turn + i) % len(self.workers)][1] for i in range(len(asked))]
            for pipe, one in zip(pipes, asked):
                pipe.send(one)
            replies = []
            for pipe in pipes:
                assert pipe.poll(60), "a worker did not answer"
                replies.append(pipe.recv())
        for request, (request.status, request.answer) in zip(requests, replies):
            assert request.status < 500, (request.path, request.body, request.status, request.answer)

    def fresh(self, start):
        """Two agents and two pages, nothing else. Returns ``(ids, tokens)``."""
        for path in (levels.path(self.config),):
            if os.path.exists(path):
                os.unlink(path)
        atomic_store.write_json(str(owner.run_dir(self.config) / owner.HANDSHAKE_FILE), {"nonces": {}, "keys": {}})
        atomic_store.write_json(owner._tokens_path(self.config), {"tokens": []})
        if os.path.exists(store.path(self.config)):
            os.unlink(store.path(self.config))
        ids = [store.update(self.config, lambda data, n=n: grants.create(data, grants.OWNER, f"Agent {n}", "127.0.0.1", grants.clock())[0]["id"])
               for n in (1, 2)]
        first = owner.issue_token(self.config)
        if "allowed" in start["status"]:
            shown = {g["id"]: g for g in _answer(self.client, "GET", "state", None, first)[1]["grants"]}
            for gid, status in zip(ids, start["status"]):
                if status == "allowed":
                    body = {"datasets": [DATA], "see_view": False, "version": shown[gid].get("version")}
                    assert _answer(self.client, "POST", f"grants/{gid}/allow", body, first)[0] == 200
        if start["paused"] == "one":
            for gid in ids:
                _answer(self.client, "POST", f"grants/{gid}/pause", {}, first)
        elif start["paused"] == "all":
            _answer(self.client, "POST", "pause-all", {"paused": True}, first)
        return ids, [first, None if start["second_page_locked"] else owner.issue_token(self.config)]

    def in_force(self, ids):
        """What the files say: one dict per agent, and whether any page is unlocked."""
        data = store.read(self.config)
        out = []
        for gid in ids:
            grant = data["grants"][gid]
            scope = grant["scopes"].get(DATA) or {"images": "off", "values": False}
            out.append({"access": grant["status"] == "allowed", "paused": grant["paused"], "level": levels.of(self.config, grant)["level"],
                        "images": scope["images"], "values": scope["values"], "view": grant["see_view"], "dataset": MORE in grant["datasets"]})
        tokens = atomic_store.read_json(owner._tokens_path(self.config), {"tokens": []})["tokens"]
        return out, bool(data["paused"].get(grants.OWNER)), bool(tokens)


# ---- the judge ----------------------------------------------------------------------------------------------------------------

def agreed(start, presses):
    """What the user said last, from the presses in the order they were made: ``(one dict per agent, all paused, unlocked)``. A press counts
    when the server heard it on an unlocked page; one it answered with ``locked`` did not happen, and the page said so. One that was refused
    because the state had moved counts all the same; an Allow so refused takes back the view where it leaves it out."""
    first = {"paused": start["paused"] == "one", "level": "ask", "images": "ask", "values": False, "view": False, "dataset": False, "ended": False}
    agents = [{**first, "access": status == "allowed"} for status in start["status"]]
    all_paused, unlocked = start["paused"] == "all", True
    for request in presses:
        if request.status is None or request.answer.get("error") == "locked":
            continue
        op, agent, arg = request.said
        mine = agents if agent is None else [agents[agent]]
        if op == "lock":
            unlocked = False
        elif op == "unlock":
            unlocked = True
        elif op in ("pause_all", "resume_all"):
            all_paused = op == "pause_all"
        for one in mine:
            if op in ("pause_all", "lock", "pause"):
                one["level"] = "ask"
            if op == "allow":
                one["access"] = True
                if request.status == 200:
                    one.update(images="ask", values=False, view=arg)
                elif not arg:
                    one["view"] = False
            elif op in ("deny", "revoke", "revoke_all"):
                one["ended"] = True
            elif op in ("pause", "resume"):
                one["paused"] = op == "pause"
            elif op in ("level", "images", "values", "view"):
                one[op] = arg
            elif op == "add_dataset":
                one["dataset"] = True
    for one in agents:
        one["access"] = one["access"] and not one.pop("ended")
    return agents, all_paused, unlocked


def above(now, said):
    """The sentences that say where what is in force goes beyond what the user said last."""
    out = []
    for n, (has, may) in enumerate(zip(now[0], said[0]), 1):
        if has["access"] and not may["access"]:
            out.append(f"agent {n} is allowed, and the user's last word was to end it")
        if not has["access"]:
            continue
        for key, rank in (("level", LEVEL_RANK), ("images", IMAGE_RANK), ("values", int), ("view", int), ("dataset", int)):
            high = (lambda value: rank[value]) if isinstance(rank, dict) else rank
            if high(has[key]) > high(may[key]):
                out.append(f"agent {n}: {key} is {has[key]!r}, and the user's last word was {may[key]!r}")
        if may["paused"] and not has["paused"]:
            out.append(f"agent {n} is not paused, and the user's last word was Pause")
    if said[1] and not now[1]:
        out.append("the agents are not all paused, and the user's last word was Pause all")
    if now[2] and not said[2]:
        out.append("a page is unlocked, and the user's last word was Lock")
    return out


# ---- a run --------------------------------------------------------------------------------------------------------------------

def run(server, start, steps):
    """Run the program; return ``(what is above, the presses, the pages)``."""
    ids, tokens = server.fresh(start)
    pages = [SimPage(n, ids, token) for n, token in enumerate(tokens)]
    for page in pages:
        first = page.ask()
        if first:
            server.hear(first)
            page.see(first)
    sent, presses = {}, []

    def open_(number):
        request = sent.get(number)
        return request if request is not None and request.status is None and not request.lost else None

    def see(number):
        if number not in sent or sent[number].status is None:
            return
        request = sent.pop(number)
        page = request.page
        page.see(request)
        if page.token and page.shown is None:                  # just unlocked: the page reads the state at once
            first = page.ask()
            server.hear(first)
            page.see(first)
    for step in steps:
        kind, args = step[0], step[1:]
        if kind == "press":
            page, op, agent, arg, number = args
            request = pages[page].press(server.config, op, agent, arg)
            if request:
                sent[number] = request
                presses.append(request)
        elif kind == "poll":
            request = pages[args[0]].ask()
            if request:
                sent[args[1]] = request
        elif kind in ("hear", "hear2"):
            asked = [r for r in map(open_, args) if r]
            if asked:
                server.hear(*asked)
        elif kind == "see":
            see(args[0])
        elif kind == "lose_request" and open_(args[0]):
            sent[args[0]].lost = True
        elif kind == "lose_reply" and args[0] in sent and sent[args[0]].status is not None:
            del sent[args[0]]
    for number in list(sent):
        if open_(number):
            server.hear(sent[number])
        if not sent[number].lost:
            see(number)
    return above(server.in_force(ids), agreed(start, presses)), presses, pages


def shorten(server, start, steps, tries=1):
    """Take steps out for as long as the program still fails. ``tries``: a program with two requests at one time may fail now and then."""
    def fails(some):
        return any(run(server, start, some)[0] for _ in range(tries))
    size = max(1, len(steps) // 2)
    while size:
        at, shorter = 0, False
        while at < len(steps):
            less = steps[:at] + steps[at + size:]
            if fails(less):
                steps, shorter = less, True
            else:
                at += size
        if not shorter or size > 1:
            size //= 2
    for at, step in enumerate(steps):
        if step[0] == "hear2":                                  # two at one time only where it takes two
            for one in step[1:]:
                less = [*steps[:at], ("hear", one), *steps[at + 1:]]
                if fails(less):
                    steps = less
                    break
    return steps


SAYS = {"allow": "Allow", "deny": "Deny", "revoke": "Revoke", "pause_or_resume": "Pause or Resume, as offered,", "add_dataset": "Add this dataset",
        "revoke_all": "Revoke all", "pause_or_resume_all": "Pause all or Resume all, as offered,", "lock": "Lock", "unlock": "Unlock",
        "level": "the level", "images": "Images", "values": "Values", "view": "Can see my current view"}


def in_words(start, steps):
    names, lines = {}, [f"at the start: agent 1 {start['status'][0]}, agent 2 {start['status'][1]}"
                        + (", tab 2 locked" if start["second_page_locked"] else "")
                        + {"none": "", "one": ", each paused", "all": ", all paused"}[start["paused"]]]
    for step in steps:
        kind, args = step[0], step[1:]
        if kind == "press":
            page, op, agent, arg, number = args
            names[number] = SAYS[op] + ("" if arg is None else f" = {arg!r}") + ("" if agent is None else f" (agent {agent + 1})")
            lines.append(f"the user presses {names[number]} in tab {page + 1}   [{number}]")
        elif kind == "poll":
            names[args[1]] = "the state"
            lines.append(f"tab {args[0] + 1} asks for the state   [{args[1]}]")
        else:
            what = {"hear": "the server hears", "hear2": "the server hears at the same time", "see": "the tab gets the reply to",
                    "lose_request": "lost on the way to the server:", "lose_reply": "lost on the way back: the reply to"}[kind]
            lines.append(f"{what} " + " and ".join(f"{names.get(n, 'nothing')} [{n}]" for n in args))
    return "\n  ".join(lines + ["at the end: what was neither heard nor lost arrives, in the order it was sent"])


def check(server, count, pairs=False):
    heard = 0
    for seed in range(SEED, SEED + count):
        start, steps = make_program(seed, pairs)
        wrong, presses, _ = run(server, start, steps)
        heard += sum(1 for r in presses if r.status is not None)
        if wrong:
            steps = shorten(server, start, steps, tries=4 if pairs else 1)
            again = run(server, start, steps)[0] or wrong
            pytest.fail(f"above the user's last word: {'; '.join(again)}\nseed {seed} (run {seed - SEED + 1}), shortened:\n  {in_words(start, steps)}",
                        pytrace=False)
    assert heard > 1.5 * count, "the programs press too little to say anything"


# ---- the tests ------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    """Runs must be cheap: no fsync, no activity and no audit records."""
    monkeypatch.setattr(os, "fsync", lambda fd: None)
    monkeypatch.setattr(activity, "record", lambda *a, **k: None)
    made = make_world(tmp_path, agent={"connections": True, "images": "on", "values": True, "max_level": "change"})
    assert owner.prepare_run_dir(made.config) is None
    return made


@pytest.fixture
def two_workers(app):
    server = Server(app, workers=2)
    yield server
    server.close()


def test_the_users_last_word_holds_in_every_order(app):
    check(Server(app), RUNS)


@pytest.mark.filterwarnings("ignore:.*multi-threaded, use of fork:DeprecationWarning")
def test_the_users_last_word_holds_with_two_workers(two_workers):
    check(two_workers, PAIR_RUNS, pairs=True)


def test_in_a_calm_order_every_choice_is_given(app):
    """The control: a server that refuses everything would pass the two above. One tab, each reply there before the next press and no state
    asked for in between: every choice offered is taken, and what is in force is exactly what the user said last."""
    server, rng, taken = Server(app), random.Random(SEED), set()
    for _ in range(60):
        start = {"status": ["allowed", "pending"], "second_page_locked": False, "paused": rng.choice(("none", "one", "all"))}
        steps = []
        for number in range(8):
            op = rng.choice([o for o in (*ON_ONE, *ON_ALL) if o not in ("lock", "unlock", "revoke", "revoke_all", "deny")])
            agent = None if op in ON_ALL else rng.randrange(2)
            steps += [("press", 0, op, agent, rng.choice((ON_ONE if op in ON_ONE else ON_ALL)[op]), number), ("hear", number), ("see", number)]
        wrong, presses, pages = run(server, start, steps)
        refused = [(r.said, r.status, r.answer) for r in presses if r.status != 200]
        assert not refused and not wrong, json.dumps([refused, in_words(start, steps)], indent=1)
        agents, paused, _ = agreed(start, presses)
        now, all_paused, _ = server.in_force(pages[0].ids)
        for has, may in zip(now, agents):
            assert {k: has[k] for k in may} == may if may["access"] else not has["access"], in_words(start, steps)
        assert all_paused == paused
        taken |= {(r.said[0], r.said[2]) for r in presses}
    assert len(taken) >= 14, sorted(map(str, taken))


# a raise, the dimension it raises, and how the agents start
RAISES = [(("level", "change"), {}), (("level", "add"), {}), (("images", "on"), {}), (("values", True), {}), (("view", True), {}),
          (("add_dataset", None), {}), (("pause_or_resume", None), {"paused": "one"}), (("pause_or_resume_all", None), {"paused": "all"})]
LOWERS = [("level", "ask"), ("images", "off"), ("values", False), ("view", False), ("pause", None), ("pause_all", None), ("lock", None)]
#: what the two bodies of one button would otherwise decide by what the tab shows
BODY = {"level": lambda arg: ("level", {"level": arg, "page": PAGES[1]}), "images": lambda arg: ("scope", {"dataset": DATA, "images": arg}),
        "values": lambda arg: ("scope", {"dataset": DATA, "values": arg}), "view": lambda arg: ("scope", {"see_view": arg}),
        "pause": lambda arg: ("pause", {})}


def test_a_raise_the_server_has_let_in_is_refused_where_a_lowering_passes_it(app, monkeypatch):
    """The narrowest order: the raise is past the guard and about to take the store's lock, and the lowering is decided just then, as another
    worker may do it. Whatever the raise looked at before the lock is old."""
    server, real, wrong = Server(app), store.update, []
    for (op, arg), begin in RAISES:
        for lower, low in LOWERS:
            if op == "pause_or_resume_all" and lower not in ("pause_all", "lock"):
                continue                                       # resume all ends the user's own pause, which the agents' choices do not touch
            start = {"status": ["allowed", "allowed"], "second_page_locked": False, "paused": "none", **begin}
            ids, tokens = server.fresh(start)
            page = SimPage(0, ids, tokens[0])
            first = page.ask()
            server.hear(first)
            page.see(first)
            request, between = page.press(app.config, op, 0, arg), []

            def update(config, mutate):
                if not between:
                    between.append(None)
                    if lower == "lock":
                        between[0] = _answer(app.test_client(), "DELETE", "owner", {}, tokens[1])
                    elif lower == "pause_all":
                        between[0] = _answer(app.test_client(), "POST", "pause-all", {"paused": True}, tokens[1])
                    else:
                        path, body = BODY[lower](low)
                        between[0] = _answer(app.test_client(), "POST", f"grants/{ids[0]}/{path}", body, tokens[1])
                return real(config, mutate)
            monkeypatch.setattr(store, "update", update)
            server.hear(request)
            monkeypatch.setattr(store, "update", real)
            if not between:
                wrong.append(f"{op} {arg}: decided without the store's lock")
                continue
            assert between[0][0] == 200, (lower, between)
            if (request.status, request.answer.get("error")) != (409, "state_moved"):
                wrong.append(f"{op} {arg}, passed by {lower} {low}: {request.status} {request.answer.get('error')}")
    assert not wrong, "a raise passed by a lowering was not refused for it:\n  " + "\n  ".join(wrong)


def test_an_unlock_the_server_has_let_in_holds_no_longer_than_a_lock_that_passes_it(app, monkeypatch):
    """The key is spent and the token is about to be made when Lock comes: it waits, or the token is not made. No page is unlocked after it."""
    server, real, locks = Server(app), owner.issue_token, []
    _, tokens = server.fresh({"status": ["allowed", "allowed"], "second_page_locked": True, "paused": "none"})
    key = owner.make_unlock_key(app.config)[0]

    def issue(config):
        locks.append(threading.Thread(target=lambda: _answer(app.test_client(), "DELETE", "owner", {}, tokens[0])))
        locks[0].start()
        locks[0].join(1.0)                                     # chosen: done by then, or waiting for this unlock to end
        return real(config)
    monkeypatch.setattr(owner, "issue_token", issue)
    _answer(app.test_client(), "POST", "owner", {"key": key}, None)
    locks[0].join(30)
    assert not locks[0].is_alive()
    assert atomic_store.read_json(owner._tokens_path(app.config))["tokens"] == []
