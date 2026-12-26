"""Test stores built once per test run and copied where each test wants them.

Writing one of the 1,200 cell stores takes 1 to 6 s (thousands of small chunks), and every module fixture of every
xdist worker wrote the same ones again: about a third of the setup time of the Python lane. The first builder writes
the store into the run's cache; the others copy its files. A copy has the bytes of the store and fresh mtimes, so a
test sees what it would have seen from building it.

The cache is one folder per test run (``ANNZARRO_STORE_CACHE``, made by the root conftest, shared by its xdist
workers, removed at the end). Without it, or without ``fcntl`` (Windows), every call builds.
"""
import hashlib
import os
import shutil

try:
    import fcntl
except ImportError:
    fcntl = None

ENV = "ANNZARRO_STORE_CACHE"


def fingerprint(folder):
    """The names and sizes of the files under ``folder``: tells a store apart from its format 3 conversion."""
    out = []
    for base, dirs, files in os.walk(folder):
        dirs.sort()
        out += [(os.path.relpath(os.path.join(base, f), folder), os.path.getsize(os.path.join(base, f)))
                for f in sorted(files)]
    return repr(out)


def _copy(src, dst):
    """``src`` (a file or a folder) to ``dst``, which is replaced; new mtimes (``copyfile`` copies no metadata)."""
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    if not os.path.isdir(src):
        shutil.copyfile(src, dst)
        return
    shutil.copytree(src, dst, copy_function=shutil.copyfile)
    for base, _dirs, _files in os.walk(dst):
        os.utime(base)                      # copytree gave the folders the source's times


def cached(path, key, build):
    """The store ``build(path)`` writes, at ``path``: built once per run for one ``key``. Returns ``str(path)``."""
    path = str(path)
    root = os.environ.get(ENV)
    if not root or fcntl is None or not os.path.isdir(root):
        build(path)
        return path
    entry = os.path.join(root, hashlib.sha1(key.encode("utf-8")).hexdigest())
    store = os.path.join(entry, "store" + os.path.splitext(path)[1])
    with open(entry + ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not os.path.exists(entry + ".done"):
            shutil.rmtree(entry, ignore_errors=True)
            os.mkdir(entry)
            build(store)
            open(entry + ".done", "w", encoding="utf-8").close()
    _copy(store, path)
    return path
