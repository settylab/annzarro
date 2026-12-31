#!/usr/bin/env python3
"""Real pytest collection of the measured commit, as the cross-check of tests_py.py's static count.

    sbatch --parsable slurm/m5.sbatch DATA tests_collect python TOOLS/tests_collect.py --data DATA

Runs `python -m pytest --collect-only -q -p no:cacheprovider annzarro/tests` in DATA/src (the job sets PYTHONPATH to it; nothing
is written into src) and writes DATA/tests_collect.txt (pytest's stdout and stderr, last line `rc=<n>`). Only collection: no test runs.
"""
import argparse
import os
import subprocess
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    a = ap.parse_args()
    src = os.path.join(a.data, "src")
    env = dict(os.environ, PYTHONPATH=src, PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
    p = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "annzarro/tests"],
                       cwd=src, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    out = os.path.join(a.data, "tests_collect.txt")
    with open(out, "wb") as fh:
        fh.write(p.stdout)
        fh.write(b"\nrc=%d\n" % p.returncode)
    lines = p.stdout.decode("utf-8", "replace").splitlines()
    print("\n".join(lines[-15:]))
    print("collect rc=%d ids=%d" % (p.returncode, sum(1 for line in lines if "::" in line and not line.startswith(("ERROR", "FAILED")))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
