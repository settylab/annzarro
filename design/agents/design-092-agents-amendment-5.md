# Amendment 5 to design-092-agents.md: a token goes only to a server that proved itself; `panel-sets open` starts nothing by itself

Fable design agent, 2026-12-11, after review M1-r2 (findings H1 and M5). Amendments 1 to 4 stay as written. This
one **adds** a rule for every use of a saved token (amendment 4 covered the pairing handshake, not what follows it)
and **replaces** the "Open it now, in the browser" row of the original design's hand-off table (1e), which predates
amendment 4. Nothing was run. Points I could only reason about are marked "to verify". It ranks above amendment 4 in
HANDOVER section 2 once the operator has seen the question at the end; until then the conservative options named
below hold.

## Part A. Using a saved token (H1)

### The defect

The instance id is public and stable (amendment 2). The bridge checks it and then sends `Authorization: Bearer`. On
plain loopback anyone who holds the port gets the token: another user binds the port a stopped or moved server left
and answers `hello` with the copied id (reproduced by the reviewer). A token lives 30 days and survives a restart.
The transport also reopens a closed connection without any check.

### The rule

**A token is sent only on a connection whose far end has proved, on that same connection, that it is the AnnZarro
the token belongs to. Every new connection repeats the proof. Nothing reconnects silently.**

| Record in the token file | The proof | Notes |
|---|---|---|
| `https://`, verified by the system's authorities, `--ca`, or the pinned fingerprint | TLS: the certificate and the host name, then the instance id | as amendments 1 and 2. The agents page says that for such a record the certificate **is** the proof |
| loopback, and this user can read the run file of that instance | amendment 4's two-way handshake (`local/hello`), with the **address taken from the run file**, not from the record | the `--local` case. A server that restarted on another port is found; a stale port is never dialled. No relay is possible, by amendment 4's argument: the run file names the live server's port, which nobody else can hold |
| loopback, no readable run file (the near end of an SSH tunnel, another account, a container) | the **grant proof** below | closes the copied-id attack; a relay remains (residual risks) |
| plain HTTP beyond loopback | none: no token is sent | amendment 1's transport rule, unchanged |

**The grant proof.** Both sides can derive one key from the token, and the server needs no new secret from the agent:

- `K = HMAC-SHA256(key = the token's text, message = "annzarro server proof v1")`, lowercase hex. The server computes
  it once when it makes the grant and keeps it in the grant beside the token's hash. `K` is not the token and does
  not open `/mcp`.
- New route `POST <root>/api/v1/agent/prove`, an open route (no sign-in, cookies ignored, no `Authorization`): in
  `{"grant": <id>, "nonce": <32 lowercase hex>}`, out
  `{"instance", "proof": HMAC-SHA256(K, "grant\0" + instance + "\0" + grant + "\0" + nonce)}`. Encodings as
  M2-CONTRACT section 4a. For an unknown, revoked or expired grant the answer has the same shape, computed with a key
  made at random at start, so the route does not say which grants exist. *(Amended 2026-12-13: "30 requests a
  minute per address" is dropped. The route costs one HMAC and writes nothing, and a count by address on loopback or
  a tunnel would let one caller keep every agent from proving its server. M2-CONTRACT 3h item 7; DECISIONS
  2026-12-13; QUESTIONS Q21.)*
- The client makes a fresh nonce for every connection, verifies the proof in constant time, and only then sends the
  first request with the token **on the same socket**. A wrong proof ends with: "The program at `<url>` is not the
  AnnZarro this agent was paired with. The token was not sent. Tell the user."
- A grant made before this amendment has no `K`; the server derives none (it does not have the token). Such a token
  file works only where another row of the table gives a proof; otherwise the bridge says: "Pair again: this record
  cannot prove its server."

**The bridge.**

- `Forwarder._open` runs the row's proof, then keeps that socket. `Connection.request` never reopens: a closed
  connection raises to the caller, which opens a new one **through the proof**.
- The token file's `url` is not trusted for loopback when a run file is readable (the run file wins). The file gains
  nothing; no wire shape of M2-CONTRACT 3a or 4a changes; `prove` is one added route under section 3.
- `agent connect` with a **code** on plain loopback still sends the code after the instance check alone (amendment
  2). Where the run file is readable the bridge refuses the code and says "Use `annzarro agent connect --local`: it
  needs no code." Elsewhere see the residual risks.

### Residual risks

| Risk | Why it remains |
|---|---|
| Relay on plain loopback without a run file: an attacker who can **both** hold the port the record names on the agent's machine and reach the real server passes `prove` through and then reads the token | no proof survives a plaintext channel the attacker sits on. It needs an account on both ends of a tunnel that is down. The cure is HTTPS, or running the agent where it can read the run file. The agents page says so |
| A code spent on a squatter (plain loopback, no run file): the squatter can redeem it at the real server under the agent's name | amendment 1's second confirmation is the stop: the user's own agent reports that pairing **failed**. The agents page and the Allow dialog say: "Allow only after your agent says it is waiting for you" |
| Whoever can read `agents.json` can answer `prove` | that is the server's own user or the machine's administrator, as for the run file |

### Tests

- **The reviewer's proof of concept, turned round**: a stub that copies the instance id and lacks the secret and `K`
  receives no `Authorization` header, for a `--local` record and for a code-paired loopback record. Fails before the
  fix.
- **Restart on another port** with a readable run file: the bridge reaches the new port; a stub on the old port
  receives nothing at all.
- **No silent reconnect**: the server answers one request with `Connection: close`; a stub then takes the port; the
  next request carries no token.
- **`prove`**: right proof for a live grant; same shape and a wrong proof for an unknown, revoked and expired
  grant; a replayed answer fails against a fresh nonce; cookies and a bearer header change nothing; no number of
  calls refuses the next one and none writes (amended 2026-12-13, was "the rate limit");
  the route is absent when agents are off; route-reach test extended.
- **Remote record**: a certificate that does not verify sends nothing (existing); the pin case likewise.

## Part B. `panel-sets open` (M5)

### The defect

With no running server, `open` starts a detached login-off server on loopback whose data directory is the dataset's
whole parent folder, with no end. Under amendment 4 every user of the machine can then open every dataset in that
folder, and the agent that ran the command told nobody. "Running" is decided by a health answer on the configured
port, which another user's AnnZarro can give.

### The design

1. **`open` starts nothing unless asked.** Without a running server of the user that holds the dataset, it opens
   nothing, prints the address it would use and the command, and returns `server: "not_running"` (exit 0; `--print`
   keeps `would_start`). `open --start` starts one. The agents page puts `--start` beside `--yes`: never without the
   user's word. The later MCP tool takes no such argument; its server is started with `--allow-start`.
2. **What "your running AnnZarro" means.** A server whose record is in **your own state directory**, whose process is
   alive and yours, and which holds the dataset in its data directory. A health answer alone never counts. (To
   verify: what the server's pid record holds today. If it lacks the port, the record gains it.) With agents on and
   login off, the run file and amendment 4's handshake are the stronger check and are used.
3. **A started server serves that one dataset.** Its data directory is a private folder (0700) under
   `<state>/hand-off/` that holds one link to the dataset, so the listing has one entry and a sibling cannot be named.
   (To verify: that the server's confinement accepts a linked store; if not, a single-dataset mode of `annzarro
   start` is the alternative, and the test below decides.)
4. **It ends.** New server option `--idle-stop MINUTES` (`server.idle_stop_min`, 0 = never, the default): the server
   stops after that long without a request. Hand-off starts with 120 (a chosen value, not measured). A second `open
   --start` for the same dataset reuses the hand-off server while it lives.
5. **It says what it is.** The note of `server: "started"` reads: "Started AnnZarro on 127.0.0.1:<port> for this one
   dataset. It has no sign-in: other users of this machine can open it and see the dataset. It stops after 2 hours
   without use, or now with: annzarro stop --state-dir <dir>". Agents are off on it.
6. **No change** to the link card: opening still needs the user's **Open**.

Not chosen: putting the whole hand-off server behind the owner key of amendment 4. The page loads documents, images
and data through routes that cannot carry a header, so it would be a new sign-in mechanism, not a flag. It is the
operator's question below.

### Tests

- Without `--start` and with no server: nothing is started (no child process, no file under `<state>/hand-off/`),
  the result is `not_running`, the browser double is not called.
- A foreign program answering `/api/v1/health` on the configured port is not taken as running.
- With `--start`: the started server's dataset listing has exactly one entry; a request for a sibling store in the
  parent folder is refused; the note carries the sentence above; agents are off.
- `--idle-stop`: with a short value the process is gone after it; a request resets the clock; 0 never stops.
- The docs' `open --print` output no longer depends on the build host's ports (review L9 goes with this).

## For QUESTIONS.md (operator; the trust model)

**Q-A5-1. Saved tokens on plain loopback.** A token is now sent only after the server proves itself: by the run file
where the agent runs as the user on AnnZarro's machine, else by a key both sides derive from the token (`prove`).
The second leaves one hole: someone with an account on both ends of an SSH tunnel that is down can relay the proof
and read the token. Choices: (a) accept it, stated in the docs (recommended: it keeps the tunnel recipe, and HTTPS
or `--local` close it); (b) refuse tokens on plain loopback without a run file, so an agent on the browser's
computer cannot use a tunnel at all and must run on AnnZarro's machine. **Meanwhile: (b)**, the integrator's
conservative default, with `prove` built so that (a) is a switch of one condition.

**Q-A5-2. A server started by `panel-sets open --start` has no sign-in**, so other users of a shared machine can open
that one dataset for up to two hours. Choices: (a) accept with the note and the single-dataset limit (recommended
for laptops; meanwhile); (b) never start on a machine with other users (it cannot be detected reliably); (c) a later
"private server" mode that puts every route behind the owner key, a design of its own.

## Correction 1 (2026-12-12, design agent, after the M2 red-team pass)

Part A's table says for the `--local` row: "No relay is possible, by amendment 4's argument: the run file names
the live server's port, which nobody else can hold." Amendment 4's argument was wrong (its Correction 1). The row
now reads: *the address is taken from the run file as an IP literal and dialled exactly; a relay is excluded
because that address is one the server's listener holds, and for no other reason.* "The address taken from the run
file" never meant its port with `127.0.0.1` put in front, which is what was built.

Part A's residual risks gain the page-side relay of amendment 4's Correction 1 (a stale tunnel after a restart).
The rule "A token goes only to a server that proved itself" is unchanged; what changed is the statement of what
the proof is worth: it identifies the server at an address nobody else can hold, and it is worth nothing in front
of a relay.

The sentence "Allow only after your agent says it is waiting for you" was to be in the Allow dialog and on the
agents page and is in neither. M2-CONTRACT 3h item 8 puts it there, with the address, the way the agent came and
the time, which amendment 1 already required of the dialog.

