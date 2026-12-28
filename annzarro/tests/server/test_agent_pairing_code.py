"""The pairing code and its budget (M2-CONTRACT 3j): 16 characters, the first eight find the code, and only a caller who names a live
code can spend that code's tries. Nothing is counted by address."""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import limits, owner, pairing
from annzarro.tests.server.agent_helpers import Page, make_world

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def _fresh():
    limits.reset()
    yield
    limits.reset()


@pytest.fixture
def world(tmp_path):
    app = make_world(tmp_path, auth=True)
    return app, Page(app, "alice")


@pytest.fixture
def hashes(monkeypatch):
    """The slow hashes run, counted."""
    run, real = [], pairing.digest
    monkeypatch.setattr(pairing, "digest", lambda *a: run.append(1) or real(*a))
    return run


@pytest.fixture
def clock(monkeypatch):
    at = [limits.clock()]
    monkeypatch.setattr(limits, "clock", lambda: at[0])
    return at


def _try(client, code, address="198.51.100.7", **kw):
    kw.setdefault("base_url", "https://localhost")
    return client.post("/api/v1/agent/pair", json={"code": code, "name": "x"}, environ_base={"REMOTE_ADDR": address}, **kw)


def _code(page):
    return page.post("pairing").get_json()["code"]


def _random(n):
    """A well-formed code of its own, never the live one (its first half is random)."""
    return pairing.shown(pairing.new_code())


def _second_half_wrong(code, n=0):
    plain = pairing.normal(code)
    at = pairing.FINDER + n % pairing.FINDER
    other = pairing.ALPHABET[(pairing.ALPHABET.index(plain[at]) + 1 + n // 8 % 31) % 32]
    return plain[:at] + other + plain[at + 1:]


def test_a_code_is_sixteen_characters_in_four_groups(world):
    app, page = world
    code = _code(page)
    assert re.fullmatch(r"(?:[A-HJ-NP-Z2-9]{4}-){3}[A-HJ-NP-Z2-9]{4}", code), code
    assert (pairing.LENGTH, pairing.FINDER) == (16, 8)
    assert pairing.normal(code) == code.replace("-", "") and pairing.normal(code.replace("-", "").lower()) == code.replace("-", "")


def test_a_code_of_eight_characters_is_invalid_and_costs_nothing(world, hashes):
    app, page = world
    code = _code(page)
    del hashes[:]
    reply = _try(app.test_client(), code[:9])
    assert (reply.status_code, reply.get_json()) == (403, {"error": "invalid_code"}) and hashes == []


@pytest.mark.parametrize("address", ["198.51.100.7", "198.51.100.{n}"], ids=["one address", "many"])
def test_a_flood_of_wrong_codes_delays_nobody(world, hashes, clock, address):
    app, page = world
    client = app.test_client()
    code = _code(page)
    del hashes[:]
    answers = {_try(client, _random(n), address.format(n=n % 250)).status_code for n in range(600)}
    assert answers == {403} and hashes == []
    assert _try(client, code, address.format(n=1)).status_code == 200
    assert len(hashes) == 1


def test_the_same_flood_under_a_declared_proxy_delays_nobody(tmp_path, clock):
    app = make_world(tmp_path, auth=True, proxy_count=1, hosted=True)
    page, client = Page(app, "alice"), app.test_client()
    code = _code(page)
    headers = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}
    assert {_try(client, _random(n), headers=headers).status_code for n in range(600)} == {403}
    assert _try(client, code, headers=headers).status_code == 200


def test_ten_tries_of_a_found_code_a_minute_then_429_and_the_code_stays(world, hashes, clock):
    app, page = world
    client = app.test_client()
    code = _code(page)
    del hashes[:]
    for n in range(10):
        reply = _try(client, _second_half_wrong(code, n))
        assert (reply.status_code, reply.get_json()) == (403, {"error": "invalid_code"}), n
    assert len(hashes) == 10
    clock[0] += 15
    reply = _try(client, code, "198.51.100.9")
    assert reply.status_code == 429 and reply.get_json() == {"error": "rate_limited"} and reply.headers["Retry-After"] == "45"
    assert len(hashes) == 10, "a limited try costs no slow hash"
    assert page.get("state").get_json()["pairing"]["live"] is True
    limits.reset()                                                              # another worker's memory is empty
    assert _try(client, _second_half_wrong(code)).status_code == 429, "and the ten are the server's, not a worker's"
    clock[0] += 45
    assert _try(client, code).status_code == 200


def test_two_codes_with_their_second_halves_exchanged_are_both_refused(world):
    app, page = world
    client = app.test_client()
    other = Page(app, "bob")
    a, b = pairing.normal(_code(page)), pairing.normal(_code(other))
    assert _try(client, a[:8] + b[8:]).status_code == 403 and _try(client, b[:8] + a[8:]).status_code == 403
    assert _try(client, a).status_code == 200 and _try(client, b).status_code == 200


def test_the_store_holds_two_hashes_and_no_part_of_a_code(world):
    app, page = world
    code = _code(page)
    plain = pairing.normal(code)
    state = Path(app.config["state_dir"])
    stored = atomic_store.read_json(str(next(state.rglob("agents.json"))), {})["codes"]
    (entry,) = stored.values()
    assert set(entry) == {"finder", "digest", "kdf", "made_ts", "expires_ts"} and entry["finder"] != entry["digest"]
    assert _try(app.test_client(), code).status_code == 200
    secrets = [code, plain, plain[:8], plain[8:], code[:9], code[10:]]
    for path in state.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert not any(s.encode() in data for s in secrets), path


def test_tries_that_find_no_code_are_counted_nowhere_and_written_nowhere(world, monkeypatch):
    app, page = world
    client = app.test_client()
    _code(page)
    writes, real = [], atomic_store.write_json
    monkeypatch.setattr(atomic_store, "write_json", lambda path, *a, **k: writes.append(str(path)) or real(path, *a, **k))
    for n in range(20000):
        assert pairing.look(app.config, {"codes": {}, "salt": "00" * 16}, _random(n), limits.clock()) == (None, None, None)
    for n in range(200):
        _try(client, _random(n))
    assert not [w for w in writes if w.endswith(("agents.json", limits.FILE))], writes
    assert not hasattr(limits, "unproven") and not hasattr(limits, "_unproven") and not hasattr(limits, "MAX_UNPROVEN")
    assert not hasattr(pairing, "ADDRESS_TRIES") and not hasattr(pairing, "LOOPBACK_TRIES")


def test_a_wrong_try_with_the_right_first_half_leaves_the_stored_code_as_it_was(world):
    app, page = world
    code = _code(page)
    path = next(Path(app.config["state_dir"]).rglob("agents.json"))
    before = path.read_bytes()
    assert _try(app.test_client(), _second_half_wrong(code)).status_code == 403
    assert path.read_bytes() == before


def test_the_hosting_checklist_says_which_limit_is_a_workers():
    """None is, since the operator's item 4."""
    page = " ".join((REPO / "docs" / "deployment" / "hosting-checklist.md").read_text(encoding="utf-8").split())
    assert "and how often a pairing code may be tried) hold for the whole server, whatever the number of workers." in page
    assert "counted in each worker" not in page


# ---- the tries of a code across worker processes (operator, 2026-12-13, item 4) ---------------------------------------------

#: One gunicorn worker as a process of its own: told on stdin which codes to try and how far ahead its clock is, it answers each
#: batch with ``[[status, Retry-After or null], ...]``.
WORKER = """
import json, sys, time
from pathlib import Path
from annzarro.server import atomic_store
from annzarro.server.agent import limits, owner
owner.under_gunicorn = lambda: True      # the parent is the master: a second worker of one start clears no count
from annzarro.tests.server.agent_helpers import make_agent_app
client = make_agent_app(Path(sys.argv[1]), auth=True).test_client()
print("ready", flush=True)
read = atomic_store.read_json
slow = [0]

def slow_read(path, *a, **k):
    data = read(path, *a, **k)
    if Path(path).name == limits.FILE:
        time.sleep(slow[0])          # between the read and the write of the count
    return data
atomic_store.read_json = slow_read
for line in sys.stdin:
    ahead, codes, slow[0] = json.loads(line)
    limits.clock = lambda: time.time() + ahead
    replies = [client.post("/api/v1/agent/pair", json={"code": c, "name": "x"}) for c in codes]
    print("answer " + json.dumps([[r.status_code, r.headers.get("Retry-After")] for r in replies]), flush=True)
"""


class _Worker:
    def __init__(self, tmp_path):
        self.proc = subprocess.Popen([sys.executable, "-c", WORKER, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8")

    def line(self, start):
        for line in self.proc.stdout:
            if line.startswith(start):
                return line[len(start):]
        raise AssertionError(f"the worker ended (exit {self.proc.wait()})")

    def send(self, codes, ahead=0, slow=0):
        self.proc.stdin.write(json.dumps([ahead, codes, slow]) + "\n")
        self.proc.stdin.flush()

    def answer(self):
        return json.loads(self.line("answer "))

    def tries(self, codes, ahead=0):
        self.send(codes, ahead)
        return self.answer()


@pytest.fixture
def workers(world, tmp_path):
    """Two more processes on the state directory of ``world``."""
    both = [_Worker(tmp_path), _Worker(tmp_path)]
    try:
        for worker in both:
            worker.line("ready")
        yield both
    finally:
        for worker in both:
            worker.proc.kill()
            worker.proc.wait()


def test_ten_tries_split_across_two_worker_processes_are_ten_in_all(world, workers):
    code = _code(world[1])
    one, two = workers
    wrong = [_second_half_wrong(code, n) for n in range(5)]
    assert [s for s, _ in one.tries(wrong)] == [403] * 5 and [s for s, _ in two.tries(wrong)] == [403] * 5
    ((status, wait),) = two.tries([code])
    assert status == 429 and 0 < int(wait) <= 60, "the eleventh, with a wait, though this worker made five"
    assert one.tries([code])[0][0] == 429


def test_tries_refused_in_one_worker_are_not_counted_in_the_other(world, workers):
    code = _code(world[1])
    one, two = workers
    wrong = [_second_half_wrong(code, n) for n in range(10)]
    assert [s for s, _ in one.tries(wrong)] == [403] * 10
    assert [s for s, _ in two.tries(wrong, ahead=30)] == [429] * 10
    assert [s for s, _ in one.tries(wrong, ahead=30)] == [429] * 10
    assert [s for s, _ in two.tries(wrong[:9] + [code], ahead=61)] == [403] * 9 + [200], "a minute after the ten that counted"


def test_two_worker_processes_racing_one_code_make_exactly_ten_tries(world, workers):
    """Ten rounds, one try of each worker in each. Every read of the count is followed by a pause (0.3 s, chosen: far above the skew
    of two sends), so without one lock around the read and the write both workers count from the same file."""
    code = _code(world[1])
    statuses = []
    for n in range(10):
        for worker in workers:
            worker.send([_second_half_wrong(code, n)], slow=0.3)
        statuses += [s for worker in workers for s, _ in worker.answer()]
    assert sorted(statuses) == [403] * 10 + [429] * 10


def test_a_found_try_writes_the_count_once_and_a_refused_one_writes_nothing(world, monkeypatch):
    app, page = world
    client = app.test_client()
    code = _code(page)
    writes, real = [], atomic_store.write_json
    monkeypatch.setattr(atomic_store, "write_json", lambda path, *a, **k: writes.append(Path(path).name) or real(path, *a, **k))
    for n in range(10):
        _try(client, _second_half_wrong(code, n))
    assert writes.count(limits.FILE) == 10 and "agents.json" not in writes
    del writes[:]
    assert _try(client, code).status_code == 429 and limits.FILE not in writes and "agents.json" not in writes


def test_a_count_goes_with_its_code(world):
    app, page = world
    client = app.test_client()
    path = owner.run_dir(app.config) / limits.FILE
    first = _code(page)
    _try(client, _second_half_wrong(first))
    (old,) = json.loads(path.read_text(encoding="utf-8"))["codes"]
    second = _code(page)                                                         # a new code voids the old one
    _try(client, _second_half_wrong(second))
    assert len(json.loads(path.read_text(encoding="utf-8"))["codes"]) == 1 and old not in json.loads(path.read_text(encoding="utf-8"))["codes"]


def test_a_try_that_cannot_be_counted_is_refused_and_hashes_nothing(world, hashes, monkeypatch):
    app, page = world
    code = _code(page)
    del hashes[:]
    real = atomic_store.write_json

    def broken(path, *a, **k):
        if Path(path).name == limits.FILE:
            raise OSError("read-only")
        return real(path, *a, **k)
    monkeypatch.setattr(atomic_store, "write_json", broken)
    reply = _try(app.test_client(), code)
    assert (reply.status_code, reply.headers["Retry-After"]) == (429, "60") and hashes == []


# ---- where a limit is counted (3j item 2) -----------------------------------------------------------------------------------

#: Every module-level name of annzarro/server/agent/ that holds something a running process can change. A new one fails the test
#: below until it is listed here with its reason: a count kept in a worker is a design question (M2-CONTRACT 3j item 2), since a
#: caller gets it once for each worker.
A_WORKERS_OWN = {
    "limits._counted": "in front of limits.json: it refuses earlier and never admits more",
    "guard._warned_undeclared_proxy": "a log line said once a process; no decision reads it",
    "unreadable._said": "when the log last named a file that cannot be read; no decision reads it",
    "tools._REFUSED": "a bound that only saves writes: records of refused calls (3i item 4)",
    "collect._held": "how many of this worker's own threads hold a question for the user; one more is answered at once, so it admits nothing",
}


def _changing_names(path):
    """Module-level names bound to something mutable, and names a function rebinds with ``global``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    made_once = {"compile", "getLogger", "frozenset", "tuple", "namedtuple", "Path", "Budget", "Shape", "int", "float", "str", "bytes"}
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            value = node.value
            called = getattr(value.func, "attr", getattr(value.func, "id", "")) if isinstance(value, ast.Call) else ""
            if isinstance(value, (ast.Dict, ast.List, ast.Set, ast.DictComp, ast.ListComp, ast.SetComp)) or \
                    (isinstance(value, ast.Call) and called not in made_once):
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    names.update(t.id for t in ast.walk(target) if isinstance(t, ast.Name))
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            names.update(node.names)
    return names


#: Module-level names that look mutable and hold no count: tables filled at import, locks, one-time values
NOT_A_COUNT = {name: "a table written where it is defined; no request changes it" for name in (
    "guide_controls.CONTROLS", "guide_tools._STEPS", "guide_tools._TOLD", "guides.EMPTY", "guides.NEXT", "guides.WHY",
    "grants.CAP_RANK", "levels.TEXT", "grants._LOOK_ALIKE", "set_conditions._WORDS", "table_filters.READS", "limits.BUDGETS", "owner._EMPTY", "owner._OPEN_KEYS", "pairing.PBKDF2",
    "pairing.SCRYPT", "proposal_form.NEXT", "proposal_form.OPENED", "proposal_tools.PROPOSAL", "proposal_tools.TEXT", "proposal_tools._PROPOSED", "proposals.EMPTY", "render_images.EXT", "render_images._FIXED_SIZE", "render_images._SBIT_SIZE", "render_images._BKGD_SIZE", "render_images._TRNS_SIZE",
    "render_images.MIME", "render_routes.IMAGE_HEADERS", "render_tools.NOT_APPLIED", "tools.RETURNS_STATE", "tools.RETURNS_RESULT", "renders.CLAIM_AFTER_S",
    "renders.EMPTY", "renders.WAITS_FOR", "renders._NO_FACTS", "view_form.FACT_KEYS", "store.EMPTY", "svg_check.NAMESPACES", "tools.DATASET", "tools.SET", "limits.COUNTS", "limits.NOT_TOOLS", "errors.ERRORS", "view_form._DROP", "told.KEYS", "told._DROP")}
NOT_A_COUNT.update({
    **{f"datasets.{name}": "the words of one refusal, a tuple of sentences" for name in ("NOT_GIVEN", "UNREADABLE", "MOVED")},
    "accounts._CLEAN": "what a worker found with nothing to purge, under the stores' stamps: a change of a store looks again",
    "files._files": "the cache of the agent files, read again when a file changes",
    "files._registry": "the lock of that cache",
    "limits._lock": "the lock of the counts",
    "state.PROVIDERS": "filled at import by the lanes",
    "state.STAMPS": "filled at import by the lanes",
    "tools.TOOLS": "the registry of tools, filled at import",
    "shape._TYPES": "the types of a declared shape, a table",
    "tools._SENTENCES": "what a refused bound says, a table made at import",
    "page_routes.SEEN": "a property every shape of a raising route has, a table",
    "page_routes.MARK": "the shape of the mark of a dataset, a constant",
    "contract.COMMANDS": "the words the page prints, a table",
    "contract.RELPATH": "where the contract file is, made once",
    "identity.BEGIN": "the date from which the certificate holds, a constant",
    "identity.END": "the date until which it holds, a constant",
    "certificates.BEGIN": "the date from which an agent's certificate holds, a constant",
    "collect.WAITING": "the answer to a question that waits, a constant",
    "grants.REASONS": "why each event ends a grant, a table",
    "levels.TEXT_IMAGES": "the words of the record, a table",
    "may_now.ARRIVES": "what the agent is told, a table",
    "may_now.WAITS": "what the agent is told, a table",
    "may_now.PROPOSALS": "what the agent is told, a table",
    "machine._STEPS": "the contract's table, read at import",
    "machine._SAME": "the contract's table, read at import",
    "machine.MOVES": "the contract's facts, filled at import",
    "forms.GUIDES": "a constant: the form of a file, or a part of one",
    "forms._ROW": "a constant: the form of a file, or a part of one",
    "forms.DRAWINGS": "a constant: the form of a file, or a part of one",
    "forms.PAGES": "a constant: the form of a file, or a part of one",
    "forms.LEVELS": "a constant: the form of a file, or a part of one",
    "forms.HANDSHAKE": "a constant: the form of a file, or a part of one",
    "forms.ACTIVITY": "a constant: the form of a file, or a part of one",
    "forms.GRANTS": "a constant: the form of a file, or a part of one",
    "forms.PROPOSALS": "a constant: the form of a file, or a part of one",
    "forms.TOKENS": "a constant: the form of a file, or a part of one",
    "forms.OR_NONE": "a constant: the form of a file, or a part of one",
    "request_routes.PAGE": "the shape of a page id, a constant",
    "outside._told": "a context variable: what the step under way was told, of one request",
    "outside._ready": "a context variable: what a request asked ahead of its step",
})


def test_no_new_per_process_state_arrives_unlisted():
    found = {f"{path.stem}.{name}" for path in sorted((REPO / "annzarro" / "server" / "agent").glob("*.py"))
             for name in _changing_names(path) if name != "__all__"}
    assert found - set(A_WORKERS_OWN) - set(NOT_A_COUNT) == set()
    assert (set(A_WORKERS_OWN) | set(NOT_A_COUNT)) - found == set(), "a listed name no longer exists"
