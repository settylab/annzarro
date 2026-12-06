"""core/cancel.py: a per-request probe, asked at checkpoints, that raises when the client has gone."""
import threading

import pytest

from annzarro.core import cancel


@pytest.fixture(autouse=True)
def _no_probe_left_behind():
    cancel.set_probe(None)
    yield
    cancel.set_probe(None)


def test_without_a_probe_nobody_is_gone():
    assert cancel.gone() is False
    cancel.checkpoint("anywhere")           # returns


def test_a_probe_that_says_gone_stops_at_the_checkpoint_and_names_the_stage(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)
    cancel.set_probe(lambda: True)
    with pytest.raises(cancel.ClientGone) as raised:
        cancel.checkpoint("scan")
    assert raised.value.stage == "scan"


def test_a_client_that_is_there_is_never_stopped(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)
    cancel.set_probe(lambda: False)
    for _ in range(100):
        cancel.checkpoint("scan")


def test_gone_is_sticky_and_asks_no_more(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)
    answers = iter([False, True])
    asked = []

    def ask():
        asked.append(1)
        return next(answers)
    cancel.set_probe(ask)
    assert cancel.gone() is False
    assert cancel.gone() is True
    assert cancel.gone() is True and cancel.gone() is True
    assert len(asked) == 2


def test_the_probe_is_asked_at_most_once_per_interval(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(cancel.time, "monotonic", lambda: now[0])
    asked = []
    cancel.set_probe(lambda: asked.append(1) or False)
    for _ in range(50):
        cancel.gone()
    assert len(asked) == 1
    now[0] += cancel.PROBE_INTERVAL_S + 0.001
    cancel.gone()
    assert len(asked) == 2


def test_a_probe_that_raises_means_not_gone(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)

    def broken():
        raise OSError("bad file descriptor")
    cancel.set_probe(broken)
    assert cancel.gone() is False
    cancel.checkpoint("scan")


def test_set_probe_none_clears_it(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)
    cancel.set_probe(lambda: True)
    cancel.set_probe(None)
    assert cancel.gone() is False


def test_the_probe_belongs_to_its_thread(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)
    cancel.set_probe(lambda: True)
    seen = []
    thread = threading.Thread(target=lambda: seen.append(cancel.gone()))
    thread.start()
    thread.join()
    assert seen == [False] and cancel.gone() is True


def test_client_gone_passes_the_broad_handlers_that_would_hide_or_report_it(monkeypatch):
    """Readers wrap failures in ``except Exception`` (StoreReadError, "serve []"): a departure must not be one."""
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)
    cancel.set_probe(lambda: True)
    assert not issubclass(cancel.ClientGone, Exception)
    with pytest.raises(cancel.ClientGone):
        try:
            cancel.checkpoint("columns")
        except Exception:                      # noqa: BLE001 - this is what a reader does
            pytest.fail("a broad handler swallowed ClientGone")


def test_no_handler_in_the_server_swallows_a_baseexception():
    """ClientGone is a BaseException: the only handlers that may catch one are those that re-raise it (cleanup), or sit
    inside a handler that does (best-effort cleanup while unwinding). Audited by hand once; this pins it."""
    import ast
    import pathlib

    import annzarro

    def names(node):
        if node is None:
            return {"BaseException"}                       # a bare ``except:``
        return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}

    def reraises(handler):
        return any(isinstance(n, ast.Raise) for n in ast.walk(handler))

    bad = []
    root = pathlib.Path(annzarro.__file__).parent
    for path in sorted(root.rglob("*.py")):
        if "tests" in path.relative_to(root).parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent

        def inside_reraising_handler(node):
            while node in parents:
                node = parents[node]
                if isinstance(node, ast.ExceptHandler) and "BaseException" in names(node.type) and reraises(node):
                    return True
            return False
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and "BaseException" in names(node.type):
                if not (reraises(node) or inside_reraising_handler(node)):
                    bad.append(f"{path.relative_to(root)}:{node.lineno}")
            elif isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "suppress" \
                    and "BaseException" in {n.id for a in node.args for n in ast.walk(a) if isinstance(n, ast.Name)}:
                if not inside_reraising_handler(node):
                    bad.append(f"{path.relative_to(root)}:{node.lineno} (suppress)")
    assert bad == [], f"these would swallow ClientGone: {bad}"
