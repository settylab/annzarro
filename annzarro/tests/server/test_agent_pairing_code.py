"""The pairing code and its budget (M2-CONTRACT 3j): 16 characters, the first eight find the code, and only a caller who names a live
code can spend that code's tries. Nothing is counted by address."""
import ast
import re
from pathlib import Path

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import limits, pairing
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


def _try(client, code, address="127.0.0.1", **kw):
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


@pytest.mark.parametrize("address,extra", [("127.0.0.1", {}), ("198.51.100.{n}", {"base_url": "https://localhost"})])
def test_a_flood_of_wrong_codes_delays_nobody(world, hashes, clock, address, extra):
    app, page = world
    client = app.test_client()
    code = _code(page)
    del hashes[:]
    answers = {_try(client, _random(n), address.format(n=n % 250), **extra).status_code for n in range(600)}
    assert answers == {403} and hashes == []
    assert _try(client, code, address.format(n=1), **extra).status_code == 200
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
    reply = _try(client, code, "127.0.0.9")
    assert reply.status_code == 429 and reply.get_json() == {"error": "rate_limited"} and reply.headers["Retry-After"] == "45"
    assert len(hashes) == 10, "a limited try costs no slow hash"
    assert page.get("state").get_json()["pairing"]["live"] is True
    limits.reset()                                                              # another worker has its own ten
    assert [_try(client, _second_half_wrong(code, n)).status_code for n in range(11)] == [403] * 10 + [429]
    clock[0] += 60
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
        assert pairing.look({"codes": {}, "salt": "00" * 16}, _random(n), limits.clock()) == (None, None, None)
    for n in range(200):
        _try(client, _random(n))
    assert limits._code_tries == {} and not [w for w in writes if w.endswith("agents.json")]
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
    page = " ".join((REPO / "docs" / "deployment" / "hosting-checklist.md").read_text().split())
    assert "One limit is counted in each worker: how often a pairing code may be tried." in page


# ---- where a limit is counted (3j item 2) -----------------------------------------------------------------------------------

#: Every module-level name of annzarro/server/agent/ that holds something a running process can change. A new one fails the test
#: below until it is listed here with its reason: a count kept in a worker is a design question (M2-CONTRACT 3j item 2), since a
#: caller gets it once for each worker.
A_WORKERS_OWN = {
    "limits._code_tries": "a pairing code's 10 slow tries a minute; for a worker, safe for 64 (3j item 2)",
    "limits._counted": "in front of limits.json: it refuses earlier and never admits more",
    "guard._warned_undeclared_proxy": "a log line said once a process; no decision reads it",
    "tools._REFUSED": "a bound that only saves writes: records of refused calls (3i item 4)",
}


def _changing_names(path):
    """Module-level names bound to something mutable, and names a function rebinds with ``global``."""
    tree = ast.parse(path.read_text())
    made_once = {"compile", "getLogger", "frozenset", "tuple", "namedtuple", "Path", "Budget", "int", "float", "str", "bytes"}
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
    "grants.CAP_RANK", "grants._LOOK_ALIKE", "guard._MACHINE", "limits.BUDGETS", "owner._EMPTY", "owner._OPEN_KEYS", "pairing.PBKDF2",
    "pairing.SCRYPT", "proposal_form.NEXT", "proposal_tools.PROPOSAL", "proposal_tools.SENTENCES", "proposals.EMPTY", "render_images.EXT",
    "render_images.MIME", "render_routes.IMAGE_HEADERS", "render_tools.NOT_APPLIED", "render_tools.SENTENCES", "renders.CLAIM_AFTER_S",
    "renders.EMPTY", "renders.FACT_KEYS", "store.EMPTY", "svg_check.NAMESPACES", "tools.DATASET", "view_form._DROP")}
NOT_A_COUNT.update({
    "accounts._CLEAN": "what a worker found with nothing to purge, under the stores' stamps: a change of a store looks again",
    "files._files": "the cache of the agent files, read again when a file changes",
    "files._registry": "the lock of that cache",
    "limits._lock": "the lock of the counts",
    "prove._PROCESS_SECRET": "a secret made once, not a count",
    "state.PROVIDERS": "filled at import by the lanes",
    "state.STAMPS": "filled at import by the lanes",
    "tools.TOOLS": "the registry of tools, filled at import",
    "tools._TYPES": "the types of an input schema, a table",
})


def test_no_new_per_process_state_arrives_unlisted():
    found = {f"{path.stem}.{name}" for path in sorted((REPO / "annzarro" / "server" / "agent").glob("*.py"))
             for name in _changing_names(path) if name != "__all__"}
    assert found - set(A_WORKERS_OWN) - set(NOT_A_COUNT) == set()
    assert (set(A_WORKERS_OWN) | set(NOT_A_COUNT)) - found == set(), "a listed name no longer exists"
