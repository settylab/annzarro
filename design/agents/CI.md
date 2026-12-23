# CI: L1's two jobs, the jobs for what the nexus cannot run, and targeted runs

## L1 (`tests.yml`)

L1 on Python 3.13 is two parallel jobs and a check over them:

| Job | Runs | Holds |
|---|---|---|
| `L1 job A (browser)` | `gate.py L1 --lane A` | the picked tests of `annzarro/tests/browser/` and `annzarro/tests/e2e/` |
| `L1 job B (static, Node, Python)` | `gate.py L1 --lane B`, then the Linux canary set | manifest and static checks, ESLint, every Node suite, every other picked Python test |
| `L1 (Python 3.13)` | nothing of its own | passes only if both jobs passed; it keeps the name of the required check |

A new test does not choose a job: its folder does. A test that drives a page goes under `tests/browser/` (or `tests/e2e/`)
and runs in job A; any other Python test, and every Node suite, runs in job B. So a check that Node or a server test can
make belongs there, where it is also cheaper.

The limit is 600 s of `gate.py`'s own time (`GATE L1: PASS in Ns`), in each job; setup and the canary set do not count.
Over it, the gate warns and names the job. If one job stays well above the other, move work by measured time, not by the
number of files or tests. Since the folder decides a test's job, the two ways to move work are to make a page test's check
in Node or a server test instead, or to move a stage to the other lane in `gate.py` (compare the two `GATE L1` lines, and `.gate/runs/*/durations.jsonl` in the jobs' `gate-l1-*`
artifacts). Locally, `gate.py L1` still runs both lanes at once.

## The shards of L3 (`full-suite.yml`)

The browser tests run in eight jobs, everything else on Python 3.13 in four, and with the release zarr (Python 3.11) in three.
A file is never split; the files are dealt out by the seconds in `annzarro/tests/browser/durations.json` and
`annzarro/tests/durations.json`. A new file counts as the median until it is recorded; `test_browser_shards.py` fails when more
than a fifth of the files have no time or a shard is over 1.1 times the mean. `annzarro/tests/shards.py` says how to record.

The four Python 3.13 jobs run on the desktop app's kind of Python (`app-python` of `setup-annzarro`), whose OpenSSL has the
post-quantum key exchange. The Python 3.11 jobs, the browser jobs and L1 run on `setup-python`'s, with the system's older OpenSSL.
Both are what users have.

## Permanent jobs (`full-suite.yml`, part of L3)

The L3 verdict needs every one but `windows-agents`, so they gate the tag. Each of the first four fails on a missing
precondition, and `ANNZARRO_FAIL_ON_SKIP=1` turns a skip into a failure.

| Job | Runner | Runs | Precondition switch | Queue item |
|---|---|---|---|---|
| `macos-listeners` | macOS | listeners, guards and owner tests without `127.0.0.2`, then with it | `ANNZARRO_REQUIRE_LO0_ALIAS` | LQ12 |
| `two-users` | Ubuntu | `test_two_real_identities`, the second user's page | `ANNZARRO_REQUIRE_SECOND_USER`, `ANNZARRO_REQUIRE_BROWSER` | LQ11 |
| `macos-queued` | macOS | rapid settle (large, three plots); the listing signature tests five times | `ANNZARRO_REQUIRE_BROWSER` | LQ2, LQ3 |
| `stock-zlib` | Ubuntu | the bundle's gzip budget | `ANNZARRO_REQUIRE_STOCK_ZLIB` | LQ1 |
| `macos-agents` | macOS | the agents' helper and server tests, drawing, the agents' pages in Chromium and WebKit | `ANNZARRO_REQUIRE_BROWSER` | |
| `windows-agents` | Windows | `test_access_windows.py`, then the same helper and server tests in parts with a time limit each, every failure printed at once (`annzarro/tests/failures_at_once.py`); may fail, blocks nothing | | |
| `desktop-app` | Linux | the desktop app's own tests (`annzarro/desktop/electron/test/`) and the port test, from the checkout with npm's Electron; `build.yml` runs them on the packaged app for macOS, Windows and Linux, on a tag or by hand | | |

`two-users` uses `sudo` for the second account (`useradd`), its passwordless `sudo -n -u` rule, and, only if that
account cannot read the checkout, `chmod o+x` on the folders above it. The runner is thrown away afterwards.

In the run without the alias a failure is expected only where the test's failure says `needs 127.0.0.2`; none does today, so
all must pass. The result is in the job summary.

L3 runs on a pull request only if its head branch ends in `-integration` or it carries the label `full-suite`. A pull
request from `dominik/v0100-agents` needs the label; without it only `Tests` runs.

## Targeted runs (`targeted.yml`)

For a new test, or one that needs macOS, Windows, two users or stock zlib. Keep each run small. It is not a gate.

1. Branch from the integration head: `git switch -c ci/targeted-<topic> <head>`.
2. Edit `.github/targeted-tests.txt` (the format is at its top) and commit.
3. Push the branch. GitHub runs the workflow file of the pushed commit. No other workflow fires on `ci/targeted-**`.
4. Read the result (`gh run list --branch ci/targeted-<topic>`, `gh run view <id> --log-failed`).
5. Delete the branch: `git push <remote> --delete ci/targeted-<topic>`.

One section of the list is one job:

```
[macos-latest lo0-alias]
annzarro/tests/server/test_listeners.py
[ubuntu-24.04 second-user browser]
annzarro/tests/server/test_agent_owner.py::test_the_second_users_page_shows_only_the_lock
```

`zarr2` runs the section on Python 3.11 with zarr pinned below 3, as `tests.yml`'s `l1-zarr2` job does; use it for a change
that touches stores.

For a flake's rate, `repeat=N` (2 to 40) runs a section's pytest N times and prints `REPEAT passed K of N`; one failed run fails
the job. K counts runs in which every listed test passed, not one test's rate: list one test per section for a per-test rate, or
read the per-run failures in the log. A section that drives a browser runs at `-n 2`, so the rate is under that load.

A skipped test fails the job unless the section has `may-skip`. An empty or malformed list fails the run, as does one
over 50 ids, 3 runners or 6 sections. A listed file that drives a browser gets one, in whatever folder it is. Never merge a
changed list into the integration branch.
