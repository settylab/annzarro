# Review M2-bridgefix-2: delta review of the bridge lane's fixes (`f9aac5b9..16d802a2`)

Fresh independent reviewer, 2026-12-12. No code changed. Scope: `git diff f9aac5b9 16d802a2` (2 commits, 12 files),
answering review M2-bridgefix (M1, M2, M3, L1 to L4) and DECISIONS 2026-12-12 (Q8 meanwhile (b) now gates the code too).

## Verdict

**0 high, 1 medium, 2 low, 2 nits. Merge.** All four security fixes hold under attack, and each one is held by a test
that fails when the fix is removed. **N1 must land before the 0.10.0 tag.** The L2 fix removed the resend after a
break, and with it the recovery from a kept-alive connection that the server closed while idle. With waitress
(`WAITRESS_CHANNEL_TIMEOUT = 300`), an agent that pauses for more than 5 minutes now gets an error on its next tool
call. This is not a security defect. It is a usability regression introduced by this lane.

## Evidence

| What | Where | Result |
|---|---|---|
| pytest `annzarro/tests/agent`, `utils/test_server_record.py`, `server/test_idle_stop.py` at `16d802a2` | Slurm `13978023` | 554 passed, 6 skipped, rc 0 ("annzarro from job checkout") |
| Node gate (lint and node suites) at `16d802a2` | Slurm `13978024` | lint 0 errors, **178 warnings (cap 178)**, node_rc 0 |
| 7 mutations removing each fix, on a `git archive 16d802a2` copy | host, `ulimit -v 8 GiB; timeout 300` | **7/7 killed**, each by its own new test (table below) |
| Idle keep-alive probe (stub handler `timeout = 0.3`, two messages 1 s apart) | host, same | `16d802a2`: second message → `broke (broken pipe)`; `f9aac5b9`: answered (N1) |

| Mutation | Killed by |
|---|---|
| a: connect without `or proxy` (M2) | `test_a_code_is_not_sent_to_plain_loopback_through_a_proxy_either` |
| b: connect without the `PROVE_ON_LOOPBACK` gate (M3) | `test_while_q8_is_b_a_code_on_plain_loopback_without_a_run_file_is_refused_before_anything_is_sent` |
| c: no pin/`--ca` refusal on http (L1) | `test_a_pin_or_an_authority_file_on_an_http_address_is_refused_not_saved` |
| d: Forwarder without `or self.proxy` (L3) | `test_a_proxy_makes_plain_loopback_plain_http_beyond_loopback_for_the_token_too` |
| e: old predictable `server.json.<pid>.tmp` opened with `O_TRUNC` (M1) | `test_a_link_planted_at_the_old_temporary_name_is_never_followed` |
| f: record written 0644 (L4) | `test_the_record_is_mode_0600_and_leaves_no_temporary_file` |
| g: `f9aac5b9`'s `mcp_stdio.py` (resend loop restored) (L2) | `test_a_message_the_server_may_have_received_is_never_sent_again` (and d's test) |

The L4 hand-off link test was not mutated here: the archive copy cannot spawn a server, since `static/` is not in the
archive. Its own `_running(...) is None` assertion after the re-point reads directly as m04's kill.

## What I tried to break, and what held

- **M1 writer.** `tempfile.mkstemp` opens with `O_RDWR|O_CREAT|O_EXCL|O_NOFOLLOW`, mode 0600, under a random name.
  A symlink or a hard link planted at any predictable name is never opened. A link at `server.json` itself is
  replaced by `os.replace`, not followed (tested). The race between mkstemp and rename: an account that can write
  to the directory can unlink the temporary file and plant a link or its own file under that name. `os.replace`
  then installs the planted entry as `server.json`, and `read()` refuses it as a link or as a file another account
  owns. The victim's own files are never written. The state directory is still created with the default umask
  (`server.py:178`, not in scope). The writer is now safe without that fix, and the reader carries the trust check.
- **Codes over plain HTTP.** A non-loopback `http` address is refused before any socket, whatever proxy applies.
  For a loopback target an environment proxy never applies (`proxy_from_environment` returns None for loopback
  before it reads `NO_PROXY`), so only `--proxy` matters there, and it is refused. `[::1]` and `::ffff:127.0.0.1`
  count as loopback; `0.0.0.0` does not. Redirects are never followed (`Connection.request`). Under (b) every code
  on plain loopback is refused before a byte goes out: `LOCAL_INSTEAD` where the run file is readable,
  `NO_PROOF_ON_LOOPBACK` elsewhere. Under (a) the same call pairs. Both positions are tested, and connect reads
  `mcp_stdio.PROVE_ON_LOOPBACK` at call time, so it remains one switch.
- **Token over a proxy (L3).** The Forwarder refuses before it dials when `--proxy` is given on plain http. Env
  proxies cannot reach a loopback target (see above).
- **Forwarder single attempt.** Nothing is ever sent twice (mutation g). The opposite failure mode remains: see N1.

## Medium

### N1. The L2 fix also drops the recovery from an idle keep-alive close: after 5 minutes idle the next message fails

`annzarro/agent/bridge/mcp_stdio.py:134-140` with `transport.Connection.is_open` (a local flag only). The server
serves the bridge with waitress, which keeps connections alive and closes one after `WAITRESS_CHANNEL_TIMEOUT = 300`
s of idle time (`server/server.py:310`). `is_open` still says True, so the next message is written into the dead
socket. It fails with `broke (broken pipe)` or `remote end closed connection`, and the agent receives a JSON-RPC
error. A notification (no `id`) is dropped silently. At `f9aac5b9` the resend loop hid this, through a fresh proof.
Probe (stub `_Handler.timeout = 0.3`, two `forward` calls 1 s apart): `16d802a2` errors on the second call and
`f9aac5b9` answers both. Agents commonly pause for more than 5 minutes while the user thinks, so most sessions will
hit this.

`ConnectionClosed.sent` is **dead code**. It is set to True in `Connection.request` and read nowhere. It is also set
for a write-time `EPIPE`, where nothing reached the server. In practice the docstring's distinction is not implemented.

**Fix (small):** before reusing a kept-alive connection, check it for EOF: `select` with timeout 0, then
`recv(1, MSG_PEEK) == b""` or `ECONNRESET`, which is urllib3's `is_connection_dropped`. If it is dead, close it and
open a new one through `_open()` (the proof). No byte of this message has been sent at that point, so L2's guarantee
stands. Either read `sent` for this or delete it. Test: the probe above, asserting a result and exactly one `/mcp` per
message. Keep L2's `drop_mcp` test as is.

## Low

- **N2. L3's check also refuses the run-file path when `--proxy` is given** (`mcp_stdio.py:67`). `LocalSession`
  never uses the proxy: it dials the run file's address directly after the two-way handshake. So the check blocks a
  proven local connection, with the misleading "plain HTTP beyond this computer" sentence. Safe to fix by moving
  `or self.proxy` into the `PROVE_ON_LOOPBACK` branch (only the prove path dials the record's URL through
  `self.proxy`), or by keeping the check with its own sentence ("`--proxy` is not used for a local server; drop it").
- **N3. (pre-existing, dormant until Q8 (a)).** `is_loopback_host` trusts the names `localhost` and `*.localhost`
  without checking what they resolve to. Where `*.localhost` is not mapped by NSS (no `nss-myhostname` or
  systemd-resolved), it goes to DNS. Under (b) this is closed: codes are refused on any loopback target, and tokens
  go only through the run file's own address. When (a) is answered, `_connect_direct` should refuse a "loopback"
  target whose resolved addresses are not all loopback. Record this against the switch so it is not lost.

## Nits

- `server_record.write`: if `os.fchmod` raises, `fd` leaks, because `fdopen` has not taken it yet. `mkstemp` already
  creates the file 0600, so the `fchmod` can go, or it can sit inside the `fdopen` block.
- A token record saved by a dev build with `http://` and a pin (the L1 bug) would raise `ValueError` out of
  `Forwarder.forward` under (a) (`_open_with_prove` → `Connection`), and that ends `serve`. Dormant under (b), and
  dev builds only. Catch `ValueError` in `_open` alongside `StepError`.

## Not reviewed / not run

Browser suites (no browser change). Real waitress run for N1: the stub's handler timeout stands in for
`channel_timeout`. The mechanism is identical (the server closes an idle HTTP/1.1 connection), but I did not run it
against a real `annzarro start`.
