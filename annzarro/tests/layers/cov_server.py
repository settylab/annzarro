"""Server side of the collectors: coverage of the ``annzarro`` subprocess a browser test starts.

* ``env_for(dir)``: the environment a server subprocess inherits so that coverage.py runs in it
  (``COVERAGE_PROCESS_START`` + ``sigterm = true`` so a SIGTERM from ``proc.terminate()`` saves the data).
* ``switch_context(dir, nodeid)``: a module-scoped server outlives its tests; before each test the runner names the
  test in ``<dir>/ctx`` and signals every registered server process (SIGUSR1, only pids that registered themselves
  through ``cov_hook/sitecustomize.py``, never a browser), then waits for the acknowledgement.
* ``harvest(dir, repo)``: reads the data files and returns ``{context: {repo-relative path: set(lines)}}``.
  Context ``""`` is everything before the first switch (server start-up).
"""
import os
import signal
import time

HOOK_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cov_hook")


def rcfile(out, repo):
    """The coverage.py config the server runs under (written once per output folder)."""
    path = os.path.join(out, "covrc")
    if not os.path.exists(path):
        os.makedirs(out, exist_ok=True)
        with open(path + ".tmp%d" % os.getpid(), "w") as fh:
            fh.write("[run]\nparallel = true\nsigterm = true\nsource = %s\nomit =\n    */annzarro/tests/*\n"
                     % os.path.join(repo, "annzarro"))
        os.replace(path + ".tmp%d" % os.getpid(), path)
    return path


def env_for(folder, out, repo):
    """``{name: value}`` to overlay on ``os.environ`` while a server is started."""
    return {"COVERAGE_PROCESS_START": rcfile(out, repo),
            "COVERAGE_FILE": os.path.join(folder, "data"),
            "ANNZARRO_COV_DIR": folder,
            "PYTHONPATH": HOOK_DIR + os.pathsep + os.environ.get("PYTHONPATH", "")}


def _is_python(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        import psutil
        return "python" in " ".join(psutil.Process(pid).cmdline()).lower()
    except ImportError:
        return True
    except Exception:
        return False


def switch_context(folder, nodeid, timeout=2.0):
    """Tell the registered servers that ``nodeid`` is about to run. Returns the number of servers that answered."""
    pids_dir = os.path.join(folder, "pids")
    if not os.path.isdir(pids_dir) or not os.listdir(pids_dir):
        return 0
    ctx = os.path.join(folder, "ctx")
    with open(ctx + ".tmp", "w") as fh:
        fh.write(nodeid)
    os.replace(ctx + ".tmp", ctx)
    waiting = []
    for name in os.listdir(pids_dir):
        pid = int(name)
        if not _is_python(pid):
            try:
                os.remove(os.path.join(pids_dir, name))
            except OSError:
                pass
            continue
        try:
            os.kill(pid, signal.SIGUSR1)
            waiting.append(pid)
        except OSError:
            pass
    deadline = time.monotonic() + timeout
    answered = 0
    while waiting and time.monotonic() < deadline:
        for pid in list(waiting):
            try:
                with open(os.path.join(folder, "ack", str(pid))) as fh:
                    if fh.read() == nodeid:
                        waiting.remove(pid)
                        answered += 1
            except OSError:
                pass
        if waiting:
            time.sleep(0.002)
    return answered


def harvest(folder, repo):
    """``{context: {rel path: set(lines)}}`` from the coverage data files in ``folder`` (safe to repeat)."""
    import glob
    from coverage import CoverageData
    from coverage.data import combine_parallel_data
    base = os.path.join(folder, "data")
    if not glob.glob(base + ".*") and not os.path.exists(base):
        return {}
    data = CoverageData(basename=base)
    if glob.glob(base + ".*"):
        try:
            combine_parallel_data(data, data_paths=[folder], keep=True)
        except TypeError:               # coverage < 6.? has no ``keep``: the parts are consumed instead
            combine_parallel_data(data, data_paths=[folder])
        except Exception:
            pass                        # NoDataError: nothing measured
    data.read()
    root = os.path.realpath(os.path.join(repo, "annzarro")) + os.sep
    repo_real = os.path.realpath(repo)
    out = {}
    for f in data.measured_files():
        real = os.path.realpath(f)
        if not real.startswith(root) or os.sep + "tests" + os.sep in real[len(root) - 1:]:
            continue
        rel = os.path.relpath(real, repo_real).replace(os.sep, "/")
        for line, ctxs in data.contexts_by_lineno(f).items():
            for c in ctxs:
                out.setdefault(c, {}).setdefault(rel, set()).add(line)
    return out
