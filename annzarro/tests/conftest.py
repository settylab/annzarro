"""Suite-wide fixtures.

``ANNZARRO_TEST_ZARR_FORMAT=3`` (or ``3-sharded``) runs the suites on zarr format 3: for the length of
the session the committed ``data/fixture_small.zarr`` is replaced by a converted copy, and
``zarr_compat`` builds its stores in format 3. Unset, nothing here does anything.
"""
import atexit
import builtins
import contextlib
import hashlib
import os
import re
import shutil
import tempfile
import threading
import traceback

import pytest
from flask import Flask
from flask.testing import FlaskClient

from annzarro.tests import store_cache
from annzarro.tests.layers import plugin as _layers
from annzarro.tests.skip_fails import pytest_make_collect_report, pytest_runtest_makereport  # noqa: F401 (hooks)

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
_FIXTURE = os.path.join(_DATA, "fixture_small.zarr")
_ASIDE = os.path.join(_DATA, ".fixture_small.zarr.format2")
_MARK = os.path.join(_DATA, ".fixture_swap.pid")


def _restore_fixture():
    """Put the committed format 2 fixture back (also after a run that was killed half way)."""
    if os.path.isdir(_ASIDE):
        shutil.rmtree(_FIXTURE, ignore_errors=True)
        os.rename(_ASIDE, _FIXTURE)
    if os.path.exists(_MARK):
        os.remove(_MARK)


_swapped_here = False


def _swapped_by_another_run():
    """The pid of a live run that has the fixture swapped, else None."""
    try:
        with open(_MARK, encoding="utf-8") as fh:
            pid = int(fh.read())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    return pid if pid != os.getpid() else None


_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _test_this_checkout():
    """Servers and CLIs the tests spawn import this checkout's annzarro, not an installed copy.

    A child process started from another directory (most tests use a temporary one) imports
    whichever annzarro the Python environment has installed: from a worktree that is another
    tree, and the suite passes or fails on code it is not testing. The checkout goes first on
    PYTHONPATH, which every child inherits (tests/utils/test_checkout_is_tested.py checks it).
    """
    old = os.environ.get("PYTHONPATH", "")
    if _REPO not in old.split(os.pathsep):
        os.environ["PYTHONPATH"] = _REPO + (os.pathsep + old if old else "")


def _servers_end_with_this_run():
    """Servers the tests spawn exit once this process is gone (ANNZARRO_EXIT_WITH_PARENT).

    A killed pytest (or xdist worker) runs no fixture teardown; without this its servers
    stay behind, each with its listening port and open connections. Every xdist worker
    names itself, so its own servers end with it.
    """
    os.environ["ANNZARRO_EXIT_WITH_PARENT"] = str(os.getpid())


def _end_leftover_children():
    """Terminate, wait, then kill the processes a fixture left running (a failed setup, a
    fixture without a finally)."""
    try:
        import psutil
        children = psutil.Process().children(recursive=True)
    except Exception:
        return
    for child in children:
        try:
            child.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(children, timeout=5)
    for child in alive:
        try:
            child.kill()
        except psutil.Error:
            pass


def pytest_sessionfinish(session, exitstatus):
    _end_leftover_children()


_store_cache_here = None


def _start_store_cache():
    """One folder of built test stores for the run, which its xdist workers inherit (``store_cache``)."""
    global _store_cache_here
    if not os.environ.get(store_cache.ENV):
        _store_cache_here = tempfile.mkdtemp(prefix="annzarro-test-stores-")
        os.environ[store_cache.ENV] = _store_cache_here


def _end_store_cache():
    global _store_cache_here
    if _store_cache_here:
        os.environ.pop(store_cache.ENV, None)
        shutil.rmtree(_store_cache_here, ignore_errors=True)
        _store_cache_here = None


def pytest_configure(config):
    _layers.pytest_configure(config)
    _test_this_checkout()
    _servers_end_with_this_run()
    if hasattr(config, "workerinput"):      # an xdist worker: the controller swaps
        return
    other = _swapped_by_another_run()
    if other:
        pytest.exit(f"pid {other} is running the suites on a format 3 fixture in this checkout "
                    f"(ANNZARRO_TEST_ZARR_FORMAT); wait for it, or use another worktree", returncode=3)
    _restore_fixture()
    _start_store_cache()
    from annzarro.tests.zarr_compat import NEW_FORMAT, SHARDED
    if NEW_FORMAT != 3:
        return
    from annzarro.tests.utils.make_fixture_zarr_v3 import convert
    work = tempfile.mkdtemp(prefix="annzarro-fixture-v3-")
    try:
        kw = dict(target=400, shard_factor=2, pair_shard_factor=4, min_shard_bytes=0) if SHARDED else {}
        converted = convert(_FIXTURE, os.path.join(work, "fixture_small.zarr"), sharded=SHARDED, **kw)
        with open(_MARK, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
        os.rename(_FIXTURE, _ASIDE)
        shutil.move(converted, _FIXTURE)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    global _swapped_here
    _swapped_here = True
    atexit.register(_restore_fixture)


def pytest_unconfigure(config):
    _end_store_cache()
    if _swapped_here:
        _restore_fixture()


LONG_ID_CHARS = 100


def pytest_make_parametrize_id(config, val, argname):
    """A string or bytes parameter over 100 characters gets one id on every pytest: ``<argname><length>-<sha1[:8]>``.

    pytest 9.2 shortens such a value to ``<argname><index>`` ("v0"); 9.1 and the 8.x series keep the whole value (some here
    are 100,000 characters). The L1 manifest names tests by id, so the CI runner (9.2) did not find 18 tests the local run
    (9.1) listed (2026-12-02). One rule here makes the id the same under both, and short. Other values are left to pytest.
    """
    if isinstance(val, (str, bytes)) and len(val) > LONG_ID_CHARS:
        raw = val.encode("utf-8", "surrogatepass") if isinstance(val, str) else val
        return "%s%d-%s" % (argname, len(val), hashlib.sha1(raw).hexdigest()[:8])
    return None


def pytest_addoption(parser):
    _layers.pytest_addoption(parser)        # --select-from, --durations-jsonl (tests/layers)
    parser.addoption("--shard", metavar="I/N", default=None,
                     help="run only shard I of N of the collected test files (annzarro/tests/shards.py)")


def _shard_file(config, item):
    return os.path.relpath(str(item.path), str(config.rootpath)).replace(os.sep, "/")


def pytest_collection_modifyitems(config, items):
    _layers.pytest_collection_modifyitems(config, items)    # first: --shard then splits the selected files
    if not config.getoption("--shard"):
        return
    from annzarro.tests.shards import load_durations, parse_shard, split
    i, n = parse_shard(config.getoption("--shard"))
    mine = set(split({_shard_file(config, it) for it in items}, n, load_durations())[i - 1])
    keep = [it for it in items if _shard_file(config, it) in mine]
    dropped = [it for it in items if _shard_file(config, it) not in mine]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = keep
    config._annzarro_shard = f"shard {i}/{n}: {len(mine)} files, {len(keep)} tests"


def pytest_report_collectionfinish(config):
    return getattr(config, "_annzarro_shard", None)


@pytest.fixture(autouse=True, scope="session")
def _private_state_dir(tmp_path_factory):
    """Keep logs, PID files and generated secrets out of the real ~/.annzarro.

    Any test that builds an app writes its log to the state directory
    (``annzarro.utils.paths.user_state_dir``); point it at a throwaway one.
    """
    mp = pytest.MonkeyPatch()
    mp.setenv("ANNZARRO_HOME", str(tmp_path_factory.mktemp("annzarro_home")))
    yield
    mp.undo()


@pytest.fixture(autouse=True)
def _forget_loaded_state_dir(monkeypatch, tmp_path_factory):
    """Loading configuration fixes the state directory for the process (paths.set_state_dir);
    a later test that sets ANNZARRO_HOME must see it take effect, not an earlier test's value.
    Each test also gets its own state directory: panel sets are kept there (server/panel_sets.py),
    and one test's must not be another's."""
    from annzarro.utils import paths
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path_factory.mktemp("annzarro_home")))
    paths.set_state_dir(None)
    yield
    paths.set_state_dir(None)


@pytest.fixture(autouse=True)
def _no_background_crawl(monkeypatch):
    """An app built without TESTING starts the description index keeper (text_index.start_keeper); in a
    test its first round would land in the middle of whatever the test checks. Push it out of reach: a
    test of the keeper starts one with its own timings."""
    from annzarro.server import text_index
    monkeypatch.setattr(text_index, "KEEPER_FIRST_S", 24 * 3600.0)


@pytest.fixture(autouse=True)
def _restore_remote_policy():
    """Every app a test builds sets the process-wide remote store policy (server/core.py); put
    it back, or a later test in the same process (an xdist worker runs any mix of files) reads
    remote stores under whatever app came before it: an auth-enabled one denies them."""
    from annzarro.core import remote
    saved = remote.get_remote_policy()
    yield
    remote._policy = saved


@pytest.fixture(autouse=True, scope="module")
def _store_confinement_starts_off_in_each_module():
    """Start each test module with core/store_confine as it is without a server (the module before may have built an app), and
    put the process-wide remote store policy back when the module ends: an app built once for a module (a module-scoped
    fixture) sets it, and the per-test restore above only undoes what a single test did. The administrator's settings of the
    last app are let go too: they would switch remote datasets off for a module that has no app."""
    from annzarro.core import remote, store_confine
    store_confine.configure(True, None, follow_h5ad_external_files=True)
    remote.bind_policy_engine(None)
    saved = remote.get_remote_policy()
    yield
    store_confine.configure(True, None, follow_h5ad_external_files=True)
    remote._policy = saved


@pytest.fixture(autouse=True)
def _restore_store_confinement():
    """Every app a test builds configures core/store_confine (the server's own folders, the data folders, the setting for
    links); put the module back as the test found it, so a later test in the same process does not read under the
    confinement of an app another test built, and an app built once for a whole module (a module-scoped fixture, set up
    before this one) keeps its checks for each of that module's tests."""
    from annzarro.core import store_confine
    saved = store_confine.state()
    store_confine._H5_SCOPE.clear()            # inode numbers are reused between tests: no file stays in scope from an earlier one
    yield
    store_confine.restore(saved)


@pytest.fixture(autouse=True)
def _default_cost_limits():
    """A request sets the cost limits of its app in the thread that serves it, the test's own with the test client;
    start and end every test with the defaults, so no test runs under the limits of an app another test built."""
    from annzarro.core import cost_limits
    cost_limits.use(None)
    yield
    cost_limits.use(None)


@pytest.fixture(autouse=True)
def _no_read_owner_from_an_earlier_test():
    """A request names who its reads are for (core/read_guard.requester, a context variable of the thread). The test client
    serves in the test's own thread, so the name outlives the request and the next test in the process starts as "root"
    (test_admin_data_roots, then test_admin_health::test_read_guard_snapshot, found by the L1 pick's order 2026-12-02).
    Every test starts with nobody named."""
    from annzarro.core import read_guard
    read_guard.requester(None)
    yield


@pytest.fixture
def cost_limit():
    """``cost_limit(name=value, ...)``: run the rest of the test, outside a request, with these cost limits."""
    from annzarro.core import cost_limits

    def set_limits(**values):
        cost_limits.use({**cost_limits.snapshot(), **values})
    return set_limits


def _allow_create_array_data():
    """zarr 3.0 has no ``data=`` on Group.create_array (3.1 added it); many fixtures here use it."""
    try:
        import zarr
        import numpy as np
        if int(zarr.__version__.split(".")[0]) < 3 or "data" in zarr.Group.create_array.__code__.co_varnames:
            return
    except Exception:
        return
    original = zarr.Group.create_array

    def create_array(self, name, *args, data=None, **kwargs):
        if data is None:
            return original(self, name, *args, **kwargs)
        data = np.asarray(data)
        kwargs.setdefault("shape", data.shape)
        kwargs.setdefault("dtype", data.dtype)
        array = original(self, name, *args, **kwargs)
        if data.ndim:
            array[...] = data
        else:
            array[()] = data
        return array

    zarr.Group.create_array = create_array


_allow_create_array_data()


class _BrowsesLikeAPage(FlaskClient):
    """A test client that does what the page does (server/csrf.py): opens the sign-in page
    before it posts to it, so the form's token and cookie come along, and sends the signed-in
    user's token (static/js/utils/csrf.js) with a request that changes state. It leaves the
    admin API alone, whose tests send or withhold the token themselves. Tests about the token
    (tests/server/test_app_csrf.py) use a plain ``FlaskClient``.

    To send NO token from this client, pass the header yourself, even empty
    (``headers={"X-AnnZarro-CSRF": ""}``): a request that names the header is left as it is. A test
    that claims "no token is refused" without that, or a plain client, tests nothing: the client
    adds one. A spawned process builds its app with ``admin_helpers.make_app``, which installs this
    client too."""

    def open(self, *args, **kwargs):
        method = (kwargs.get("method") or "GET").upper()
        data = kwargs.get("data")
        path = (args[0] if args and isinstance(args[0], str) else kwargs.get("path", "")).split("?")[0]
        if (method == "POST" and isinstance(data, dict) and "login_csrf" not in data
                and path.endswith("/login")):
            same_request = {k: kwargs[k] for k in ("headers", "base_url", "environ_base", "environ_overrides")
                            if k in kwargs}      # the page is opened as the form will be posted
            page = self.get(path, **same_request).get_data(as_text=True)
            found = re.search(r'name="login_csrf" value="([^"]*)"', page)
            if found:
                kwargs["data"] = dict(data, login_csrf=found.group(1))
        elif (method not in ("GET", "HEAD", "OPTIONS") and "/api/v1/admin/" not in path
                and "X-AnnZarro-CSRF" not in dict(kwargs.get("headers") or {})):
            try:
                with self.session_transaction(path) as sess:
                    if sess.get("user_id") and not sess.get("csrf"):
                        sess["csrf"] = "test-token"
                    token = sess.get("csrf")
            except RuntimeError:          # login off: no secret key, no session, no token
                token = None
            if token:
                kwargs["headers"] = {**dict(kwargs.get("headers") or {}), "X-AnnZarro-CSRF": token}
        return super().open(*args, **kwargs)


@pytest.fixture(autouse=True)
def _browser_like_test_client(monkeypatch):
    monkeypatch.setattr(Flask, "test_client_class", _BrowsesLikeAPage)


# ---- a link opens at once: the browser tests are a user who ticked "Don't ask again" ----------------------------------------------
#
# A link opened from the address bar that carries a view asks before it opens (static/js/utils/link-confirm.js). Some 150 tests open a link
# by its URL and assert what it opens, so every context a test creates starts as a user who ticked "Don't ask again in this browser": the
# real, reachable state `localStorage['annzarro.linkConfirm'] = 'off'`, not a branch for tests in the app. A test of the question itself
# opts back in with `@pytest.mark.asks_before_links`. The patch is on Playwright's own BrowserContext.new_page, so it holds for every way
# a test makes a page (a fixture, a Session, a bare sync_playwright), and for module-scoped contexts, which exist before a test starts.
LINK_CONFIRM_TICKED = "try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch (e) {}"
_link_confirm = {"seed": True}


@pytest.fixture(scope="session", autouse=True)
def _contexts_start_as_a_user_who_ticked_the_link_question():
    try:
        from playwright._impl._browser_context import BrowserContext
    except ImportError:
        yield
        return
    original = BrowserContext.new_page

    async def new_page(self, *args, **kwargs):
        if _link_confirm["seed"] and not getattr(self, "_az_link_seeded", False):
            self._az_link_seeded = True
            await self.add_init_script(script=LINK_CONFIRM_TICKED)
        return await original(self, *args, **kwargs)

    BrowserContext.new_page = new_page
    yield
    BrowserContext.new_page = original


@pytest.fixture(autouse=True)
def _a_test_may_ask_for_the_link_question(request):
    _link_confirm["seed"] = request.node.get_closest_marker("asks_before_links") is None
    yield
    _link_confirm["seed"] = True


# ---- an init script that imports a module by its plain name waits for the page's import map -----------------------------------------
#
# The app page names every module under its build token (/static/v-<build>/js/...) and carries an import map that sends the plain names
# (/static/js/...) there, so `import('/static/js/config.js')` from a test is the module the app loaded (static_versions.py). An init
# script runs before the document is parsed, so before the map exists: an import it makes then loads the plain URL as a second,
# stateless copy, and the map that follows is refused by the browser. So an init script that calls import() is run once the map is
# registered (or, on a page without one, when the document has loaded). Others run as they always did.
_IMPORTS = re.compile(r"\bimport\(")
_AFTER_THE_MAP = """(() => {
  let ran = false;
  const go = () => { if (ran) return; ran = true;
%s
  };
  const mapReady = () => { const m = document.querySelector('script[type="importmap"]'); if (!m || !m.textContent) return false;
    try { JSON.parse(m.textContent); return true; } catch (e) { return false; } };
  if (mapReady()) return go();
  if (document.readyState !== 'loading') return go();
  const watch = new MutationObserver(() => { if (mapReady()) { watch.disconnect(); setTimeout(go, 0); } });
  watch.observe(document, { childList: true, subtree: true, characterData: true });
  document.addEventListener('DOMContentLoaded', () => { watch.disconnect(); go(); });
})();"""


@pytest.fixture(scope="session", autouse=True)
def _init_scripts_that_import_wait_for_the_import_map():
    try:
        from playwright._impl._browser_context import BrowserContext
        from playwright._impl._page import Page
    except ImportError:
        yield
        return
    originals = []
    for cls in (Page, BrowserContext):
        original = cls.add_init_script
        originals.append((cls, original))

        async def add_init_script(self, script=None, path=None, _original=original):
            if isinstance(script, str) and _IMPORTS.search(script):
                script = _AFTER_THE_MAP % script
            return await _original(self, script=script, path=path)

        cls.add_init_script = add_init_script
    yield
    for cls, original in originals:
        cls.add_init_script = original


# ---- wait_for_function under the app page's script-src 'self' (no 'unsafe-eval') ----------------------------------------------
#
# Playwright checks a wait_for_function predicate once through the protocol, which the page's policy does not govern, and then
# polls it inside the page. A string that is a plain expression ("document.title === 'x'") is run there with eval(), which the
# policy refuses: the call passes when the condition already holds at the first look and raises EvalError when it has to wait,
# so a test can pass for months and then fail on a slow machine. A function ("() => ...") is not eval'd. So every predicate
# is written as a function; this fixture fails the call otherwise, at once, whatever the timing.
_FUNCTION_SOURCE = re.compile(r"^\s*(async\b|function\b|\(|[A-Za-z_$][\w$]*\s*=>)")


@pytest.fixture(autouse=True)
def _wait_for_function_takes_a_function(monkeypatch):
    try:
        from playwright.sync_api import Frame, Page
    except ImportError:
        return
    for cls in (Page, Frame):
        original = cls.wait_for_function

        def wait_for_function(self, expression, *args, _original=original, **kwargs):
            if isinstance(expression, str) and not _FUNCTION_SOURCE.match(expression):
                raise AssertionError("wait_for_function needs a function, not a plain expression (the page's policy refuses the "
                                     f"eval Playwright would do while polling): write '() => {expression[:60]}'")
            return _original(self, expression, *args, **kwargs)

        monkeypatch.setattr(cls, "wait_for_function", wait_for_function)


#: the files of the agents' stores: under the lock of one of these, no dataset's disk is asked
AGENT_STORES = ("agents.json", "agent-renders.json", os.path.join("agent-proposals", "index.json"), os.path.join("agent-guides", "index.json"), "agent-levels.json")
#: a dataset by its ending, and the data folder of the tests' worlds with all in it: a mount that hangs is most often the whole folder
DATASET_PATH = re.compile(r"\.(zarr|h5ad)($|[\\/])|[\\/]data([\\/]|$)")


@pytest.fixture(autouse=True)
def _no_dataset_disk_under_an_agent_store_lock(request, monkeypatch):
    """Every test is also this one: every stop of every user waits for these locks, so a look at a dataset made while one is held, on a
    mount that hangs, would take the stops from everybody. A look is recorded and fails the test that made it."""
    from annzarro.server import atomic_store
    held, found = threading.local(), []
    locked = atomic_store.locked

    @contextlib.contextmanager
    def watched(path, *args, **kwargs):
        agents = str(path).endswith(AGENT_STORES)
        with locked(path, *args, **kwargs):
            held.depth = getattr(held, "depth", 0) + agents
            try:
                yield
            finally:
                held.depth -= agents
    monkeypatch.setattr(atomic_store, "locked", watched)
    # nor is the walk that lists every dataset waited for under one: it runs in a thread of its own, where no look is recorded
    from annzarro.server.agent import every
    walked = every.found

    def walked_free(*args, **kwargs):
        if getattr(held, "depth", 0):
            found.append("the list of every dataset was waited for under a lock")
        return walked(*args, **kwargs)
    monkeypatch.setattr(every, "found", walked_free)

    def looks(module, name):
        look = getattr(module, name)

        def looked(path=".", *args, **kwargs):
            if getattr(held, "depth", 0) and not isinstance(path, int) and DATASET_PATH.search(os.fsdecode(path)):
                frames = [f for f in traceback.extract_stack(limit=30)[:-1] if f"{os.sep}server{os.sep}" in f.filename]
                found.append(" > ".join(f"{os.path.basename(f.filename)}:{f.lineno}:{f.name}" for f in frames[-7:]))
            return look(path, *args, **kwargs)
        monkeypatch.setattr(module, name, looked)
    # And every step that writes under such a lock runs twice, as one does that meets a new question after all it did: what a step
    # does beside its store (a list of its caller's, a file, a line of Activity) must come out the same. And once a store is written
    # within a step, no new question follows: the step would run again and write it a second time (a lock within a lock)
    from annzarro.server.agent import outside
    write, asked_outside, run = atomic_store.write_json, outside.asked_outside, threading.local()
    not_asked = outside._NotAsked.__init__

    def once_more(path, *args, **kwargs):
        within = str(path).endswith(AGENT_STORES) and outside._told.get() is not None
        if within and not getattr(run, "again", False):
            run.again, run.count = True, getattr(run, "count", 0) + 1
            raise outside._NotAsked(("again", run.count), lambda: None)
        write(path, *args, **kwargs)
        if within:
            run.wrote = True

    def looked_after_a_write(self, key, question):
        if getattr(run, "wrote", False):
            found.append(f"a new question after a store was written in the same step: {key[1]}")
        not_asked(self, key, question)

    def each_step(step):
        if outside._told.get() is not None:
            return asked_outside(step)
        run.again = False

        def one_run():
            run.wrote = False
            return step()
        try:
            return asked_outside(one_run)
        finally:
            run.wrote = False
    if request.node.get_closest_marker("steps_once") is None:
        monkeypatch.setattr(atomic_store, "write_json", once_more)
    monkeypatch.setattr(outside, "asked_outside", each_step)
    monkeypatch.setattr(outside._NotAsked, "__init__", looked_after_a_write)
    for name in ("stat", "lstat", "listdir", "scandir", "readlink"):
        looks(os, name)
    looks(builtins, "open")
    yield
    assert not found, "a dataset's disk was asked under an agents' store lock: " + " | ".join(sorted(set(found)))
