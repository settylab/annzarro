#!/usr/bin/env python3
"""How long ``annzarro serve`` takes to end after its first answer, with two versions of one file in turn. It records and fails nothing.

    python .github/scripts/server_end_times.py BEFORE annzarro/server/gunicorn_config.py --host ::1 [--at-least 70] [--minutes 20] [--at-most 25]

A turn is one start with the file as it was (BEFORE) and two with it as it is here. Each version runs in a copy of this checkout, which is left
as it is. The start, what is asked of it and its stop are those of ``test_listeners.py::test_a_serve_start_holds_the_run_files_address``.
Whatever takes over 10 s is shown with the stacks of its workers.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from annzarro.tests.server import test_listeners as start  # noqa: E402

LOOK, LIMIT = 10, 60           # chosen: gunicorn itself ends its workers after 30 s


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def copy_of(folder, file, version):
    """A checkout with ``version`` as its ``file``, and which file a Python that starts there really loads."""
    shutil.copytree(ROOT, folder, symlinks=True, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".pytest_cache"))
    shutil.copyfile(version, folder / file)
    loaded = subprocess.run([sys.executable, "-c", f"import importlib.util as u; print(u.find_spec({'.'.join(file.with_suffix('').parts)!r}).origin)"], cwd=folder, capture_output=True, text=True, check=True)
    return loaded.stdout.split()[-1]


def one(copy, folder):
    """``(seconds to the end, what was seen)`` of one start; no seconds where it did not start."""
    process, port, log = start._serve(folder, cwd=copy)
    with log, warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        try:
            start._holds_the_run_files_address(folder, process, port)
            failed = None
        except Exception as error:
            failed = f"did not start as it should: {error!r}"[-3000:]
        began = time.monotonic()
        try:
            start._end(process, folder, limit=LIMIT, look=LOOK)
            seen = "\n".join(str(w.message) for w in said if "to end" in str(w.message))
        except AssertionError as error:
            seen = str(error)
        took = time.monotonic() - began
    return (None, failed) if failed else (took, seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("before", help="the file as it was")
    parser.add_argument("file", type=Path, help="which file of the checkout that is")
    parser.add_argument("--host", required=True, help="the address the server is started on, whatever the test would take here")
    parser.add_argument("--minutes", type=float, default=20, help="turns begin until then")
    parser.add_argument("--at-least", type=int, default=70, help="turns, also when they take longer")
    parser.add_argument("--at-most", type=float, default=25, help="minutes, after which no turn begins in any case")
    args = parser.parse_args()
    start.OTHER = args.host
    print(f"started on {args.host}; 127.0.0.2 can be bound here: {start._has_address('127.0.0.2')}", flush=True)
    began, times, bad = time.monotonic(), {"before": [], "now": []}, {"before": 0, "now": 0}
    with tempfile.TemporaryDirectory(prefix="ends-") as temporary:
        folder, copies = Path(temporary).resolve(), {}
        for name, version in (("before", args.before), ("now", ROOT / args.file)):
            copies[name] = folder / name
            loaded = copy_of(copies[name], args.file, version)
            print(f"{name}: {loaded} {digest(loaded)} (given: {digest(version)})", flush=True)
            if digest(loaded) != digest(version) or not Path(loaded).resolve().is_relative_to(copies[name]):
                raise SystemExit(f"{name}: another file is loaded")
        turn = 0
        while (turn < args.at_least or time.monotonic() - began < args.minutes * 60) and time.monotonic() - began < args.at_most * 60:
            turn += 1
            order = ["now", "now"]
            order.insert(turn % 3, "before")          # first, second and last alike
            for place, name in enumerate(order):
                (folder / f"{turn}-{place}").mkdir()
                took, seen = one(copies[name], folder / f"{turn}-{place}")
                if took is None:
                    bad[name] += 1
                else:
                    times[name].append(took)
                print(f"turn {turn} {name}: {'-' if took is None else f'{took:.2f} s'}{chr(10) + seen if seen else ''}", flush=True)
    lines = [f"{name}: {len(all_)} starts, largest {max(all_, default=0):.2f} s, median {sorted(all_)[len(all_) // 2] if all_ else 0:.2f} s, over 10 s: "
             f"{sum(t > 10 for t in all_)}, over 30 s: {sum(t > 30 for t in all_)}, not started: {bad[name]}" for name, all_ in times.items()]
    print("\n".join(["", *lines]), flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write("### How long a server takes to end (recorded)\n\n" + "".join(f"- {line}\n" for line in lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
