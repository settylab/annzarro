# CI: the jobs for what the nexus cannot run, and targeted runs

## Permanent jobs (`full-suite.yml`, part of L3)

The L3 verdict needs every one, so they gate the tag. Each fails on a missing precondition, and `ANNZARRO_FAIL_ON_SKIP=1`
turns a skip into a failure.

| Job | Runner | Runs | Precondition switch | Queue item |
|---|---|---|---|---|
| `macos-listeners` | macOS | listeners, guards and owner tests without `127.0.0.2`, then with it | `ANNZARRO_REQUIRE_LO0_ALIAS` | LQ12 |
| `two-users` | Ubuntu | `test_two_real_identities`, the second user's page | `ANNZARRO_REQUIRE_SECOND_USER`, `ANNZARRO_REQUIRE_BROWSER` | LQ11 |
| `macos-queued` | macOS | rapid settle (large, three plots); the listing signature tests five times | `ANNZARRO_REQUIRE_BROWSER` | LQ2, LQ3 |
| `stock-zlib` | Ubuntu | the bundle's gzip budget | `ANNZARRO_REQUIRE_STOCK_ZLIB` | LQ1 |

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
