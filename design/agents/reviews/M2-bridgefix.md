# Review M2-bridgefix: bridge and page follow-ups (`8e7b560f..f9aac5b9`)

Fresh independent reviewer, 2026-12-12. No code changed. Scope: `git diff 8e7b560f f9aac5b9` (44 files), against
amendments 2, 4 and 5, M2-CONTRACT 3c/3e/4a/6, DECISIONS (Q12 (a), Q8 meanwhile (b), D4, D5) and review M1-r2.

## Verdict

**0 high, 3 medium, 6 low. Merge after M1 is fixed** (two lines; it is a write this lane added). M2 and M3 can
follow as tracked issues, but both belong to this lane's mandate and should not be lost.

The core of the lane holds up under attack: I found no path on which a **token** reaches a server that has not proved
itself on that connection, or reaches the wrong instance. The pin path is sound (Q12 (a)): no request byte before the
compare, `CERT_NONE` reachable only with a pin, no fallback to an unpinned connection, no insecure mode, TLS 1.2
minimum (Python 3.13.18 `PROTOCOL_TLS_CLIENT`). The weak points are the **code** (M2, M3) and the new `server.json`
writer (M1).

## Evidence

| What | Where | Result |
|---|---|---|
| Node gate (lint + node suites) at `f9aac5b9` | Slurm `13977986` | lint 0 errors, **178 warnings (cap 178)**, node_rc 0 |
| pytest `annzarro/tests/agent`, `server/test_idle_stop.py`, `server/test_agents_off_means_absent.py`, `static/test_md_build_incremental.py` at `f9aac5b9` | Slurm `13977987` | 563 passed, 6 skipped, rc 0 ("annzarro from job checkout") |
| Mutation baseline: bridge, handoff, handoff_start, idle_stop on a `git archive f9aac5b9` copy, `PYTHONPATH` = copy | host, `ulimit -v 8 GiB; timeout` | 233 passed |
| 15 mutations of guards **not** in the lane's table | same | 13 killed, **2 survive** (m04, m11; see L4) |
| Probes P1, P4, P7 (stub server, stub proxy) | host, scratch test file | all three reproduce (M2, L1, M3) |
| Symlink probe on `server_record.write` | host | reproduces M1: target file overwritten |

Mutations: m01 record read without regular-file/owner check, m02 `_yours` without `process_is_mine`, m03 `listens_on`
ignored, m05 user config findable by the hand-off child, m06 `tokens.load` without `_check_dir`, m07 run file without
per-file privacy check, m08 health probe resets the idle clock, m09 remote open without the instance check, m10
`Connection: close` not honoured (the silent-reconnect hole through `http.client` auto-open), m12 hand-off binds
`0.0.0.0` (killed by a test error, not an assertion), m13 agents left on, m14 run file not winning, m15 code refusal
with a readable run file removed: all killed. **m04** (`_running` without the link-target check) and **m11**
(`server.json` written 0644) survive.

## Medium

### M1. `server_record.write` follows a planted symlink: another account can make your server overwrite a file of yours

`annzarro/utils/server_record.py:32-33`. The temporary name is predictable (`server.json.<pid>.tmp`) and is opened
with `O_CREAT|O_TRUNC`, without `O_EXCL` or `O_NOFOLLOW`. The state directory is created with the default umask
(`annzarro/server/server.py:178`, `mkdir(parents=True)`), so under umask 007 it is group-writable: the premise
M1-r2 L4 already accepted for `~/.annzarro/agents`. Scenario: a group member plants
`~/.annzarro/server.json.<pid>.tmp -> ~/.bashrc` for a range of pids; the next `annzarro start` truncates `.bashrc`
and writes the record JSON into it, then renames the symlink to `server.json`. Reproduced: the victim file's content
became `{"pid": 22387, "host": "127.0.0.1", ...}`. (`read()` then refuses the symlink record, so the effect is the
overwrite, not a forged record.) Every foreground server runs this write (lane decision), so it ships to everyone.
**Fix:** `tempfile.mkstemp(dir=..., prefix=".server.json.")` (it uses `O_EXCL`, mode 0600), or add `O_EXCL | O_NOFOLLOW`
and unlink a pre-existing name first; plus a test that plants a symlink at the temporary name.

### M2. A pairing code goes over plain HTTP beyond loopback whenever the far end says `pairing: "open"`

`annzarro/agent/bridge/connect.py:42` via `reach.py:103`. The client never applies amendment 1's transport rule
itself: it refuses plain HTTP beyond loopback only when the *server* answers `pairing: "insecure"`. A
machine-in-the-middle, or anything that holds the host, answers `"open"`. Probe P1: `connect_with_code
("http://annz.example:<port>", ..., proxy=<stub proxy>)` sent `{"code": "K7QF-2MXD", ...}` and saved the returned token,
which crossed the network in plain text. `mcp` would then refuse to use that token (`NO_PROOF_OVER_HTTP`), so the
bridge's own rules already call this address unusable; only the code path ignores it. The same holds for a plain
`http://127.0.0.1` target reached through an explicit `--proxy`: the hop to the proxy is plain text, and "loopback"
is the proxy's loopback. The behaviour predates this lane, but "only pairing open sends a code" (3c) and amendment 5's
row "plain HTTP beyond loopback: none" are this lane's items. **Fix:** in `connect_with_code` (or `check_reach` with
`keep_open=True`), refuse before opening when `scheme == "http"` and (`not is_loopback` or a proxy applies), with the
existing "plain HTTP over a network" sentence. Test: P1 with an assertion that `stub.requests` holds no `/pair`.

### M3. Under Q8 (b), a code is spent on plain loopback without a run file for a token the bridge will never send

`annzarro/agent/bridge/connect.py:38-42` with `mcp_stdio.py:PROVE_ON_LOOPBACK = False`. Probe P7: `connect --code` on
`http://localhost:<port>` with no readable run file pairs, the user presses Allow, the token is saved, and the first
`mcp` message answers "The token was not sent: this connection is to plain loopback ...". So the tunnel recipe fails
**after** the user's Allow, and the code went to a server that proved nothing (amendment 5 residual risk 2) for no
benefit. Design gap: amendment 5 says the code is still sent "after the instance check alone", written before Q8's
meanwhile (b). **The design would need:** while Q8 is (b), `connect --code` on plain loopback without a readable run
file refuses before anything is sent, with the `NO_PROOF_ON_LOOPBACK` sentence, gated by the same
`PROVE_ON_LOOPBACK` switch so answering (a) re-enables both. Route to the design agent / integrator.

## Low

- **L1. A pin on an `http://` address is silently ignored and saved.** `transport.py:410,416`: `--cert-sha256` with
  `http://` normalises the pin, never uses it, and `connect` records it beside the plain URL (probe P4). The person
  meant TLS. Fix: refuse a pin (and `--ca`) when the scheme is `http`.
- **L2. `Forwarder.forward` resends a JSON-RPC message after a break mid-request** (`mcp_stdio.py:134-142`;
  predates the lane). A server that processed `tools/call` and dropped the connection before answering gets it twice
  (two draws, two proposals). The retry now re-proves, so it is safe for the token, not for effects. Fix: retry only
  when the connection was already closed before this message was written (no byte sent), never after a send.
- **L3. The dormant `prove` path, and the code path on loopback, honour `--proxy`.** `mcp_stdio._open_with_prove`
  passes `self.proxy`; when Q8 flips to (a), a token for a plain loopback record could cross a proxy link in plain
  text. Same fix as M2 (plain HTTP plus any proxy = beyond loopback); worth doing now so the one-condition switch
  stays one condition.
- **L4. Two guards no test holds** (mutations m04, m11): `handoff.py:260` (the hand-off record counts only if its
  link still points at this dataset) and `server_record.py:33` (record mode 0600). Add a test that re-points the link
  and expects `_running` → None, and one that asserts `S_IMODE == 0o600`.
- **L5. `_yours` accepts `listens_on` = None** (`handoff.py:241`): where psutil is denied connection data (macOS
  without root), a stale record whose pid was reused by another process of yours, plus any program answering health
  on that port, counts as "your running AnnZarro". Narrow; note it in the docstring or require the run-file check
  where agents are on (the report already lists that as open).
- **L6. The uploader re-sends on every poll while the server keeps saying `view_held: false`**
  (`static/js/agents/view-upload.js:72`, identity compare on the state object). Bounded by the poll rate and the
  intended behaviour after a Lock elsewhere, but a server that keeps refusing the view sees one PUT per poll. Accept,
  or floor re-sends at a few seconds.

## Decisions the lane made where the design was silent

| Decision | Verdict |
|---|---|
| Q8 (b) sentences (`NO_PROOF_ON_LOOPBACK`, `NO_PROOF_OVER_HTTP`) | accept |
| `CERT_NONE` only in `make_pinned_context`; pin wins over `--ca` | accept (source-scan test holds it) |
| `PROVE_ON_LOOPBACK` as the single Q8 switch; `K` as raw bytes | accept; but see M3 and L3: the switch must also gate the code path and refuse proxies |
| Run file needs a live pid, also with `--instance` | accept |
| Re-prove on every new connection (one hello per message on close-per-request servers) | accept |
| Short-id note under 32 characters | accept |
| `error_word` snake_case only; redirect host cut to `[a-z0-9.:-]`, 80 | accept |
| Ambiguous prefix counts as "not readable", so the code still goes | accept with a note: refusing ("name one with `--local --instance`") would be safer and costs nothing; design to say |
| `server.json` written by every foreground server | accept, conditional on M1 |
| Hand-off env: `arbitrary_paths none`, `allowed_dirs` = dataset, no `ANNZARRO_*`, `XDG_CONFIG_HOME` redirected, agents off, cwd = private folder | accept (m05, m13 killed; the cwd `./config.yaml` case is closed by the private cwd) |
| System file `/etc/annzarro/config.yaml` still applies to the hand-off server | accept as the admin's word, but the design should say so: a site file with `dataset_panel_sets.write` reaches a server without sign-in |
| `ANNZARRO_EXIT_WITH_PARENT` and `ANNZARRO_HEADLESS` inherited | accept; note that an inherited `EXIT_WITH_PARENT` makes the detached server die with `open` |
| Folder `<state>/hand-off/<sha256[:16]>`, 0700, owner and not-a-link checked | accept |
| `--print` / `--start` exclusive; second `--start` returns `running`; comma refuses `--start` | accept |
| L5 as a refusal only (no flag) | accept |
| Page: https fingerprint required only on the two loopback rows that write a server address | accept |

## Not reviewed / not run

Browser tests (the lane changed no browser test; integrator list in its report). Server-side `prove`, `view_held`,
`unknown_host` are not in this tree; tested here only against stubs, as the lane says. Real-server `local/hello` over a
close-per-request server not run.
