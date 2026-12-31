# Amendment 4 to design-092-agents.md: loopback is not proof of the user

2026-12-11, operator-approved direction. Amendments 1 to 3 stay as written. This one **replaces every place where
they trust loopback**: amendment 1's rule "no agent connections without login beyond loopback" and its question 9,
its desktop note that page routes "rest on the Origin check alone", the loopback branches of amendment 2's prompt,
and amendment 2's rule that `hello` answers where agents are off. Milestones are named M1 to M4 (release 0.10.0)
from here on: M1 was "0.9.2", M2 "0.9.3", M3 "0.9.4", M4 "0.9.5". Read against `0e2bbcfb`; nothing was run.

## Summary

1. `127.0.0.1` says which machine a request came from, never which person. On a compute node, a login node, a
   shared workstation or sandboxes that share a network namespace, every local user reaches every loopback port.
2. The rule becomes: **an agent feature needs a signed-in user, or proof that the requester is the operating-system
   user who started this AnnZarro.** The network address grants nothing, anywhere.
3. The proof is a per-run secret in a file only that user can read. It is never sent: both sides prove they know it.
4. **The page needs the proof too**, not only the agent. Without login, anyone local can open the page; if the page
   alone could make a pairing code or press Allow, the attacker would simply use the page. An unproven page has no
   Agents button.
5. The proof reaches the page as a one-time key: in the address `annzarro start` opens, or from `annzarro agent
   unlock`, pasted into the page. It is kept in the page's own storage, which is separate per port, and sent as a
   header. No cookie is used: cookies on `127.0.0.1` are shared by every port of the machine.
6. A same-machine agent of the same user connects with `annzarro agent connect --local`: no code in the chat at all.
7. Agents with login off and a TCP listener are allowed, because the channel now adds nothing to what such a server
   already exposes. The panel says what that is: "Other users of this machine can open this AnnZarro and see its
   data."
8. A Unix socket for `/mcp` is not worth building in M2. Reasons below.
9. One limit to state plainly: a process running as the user is the user. The Allow step cannot protect a user from
   an agent that runs under their own account and can read the file.
10. Cost: 2.5 agent-days in M2, not 1 to 1.5, because of point 4.

## The attack this closes

AnnZarro runs without login on a shared node. Another local user opens `http://127.0.0.1:<port>`. With amendments 1
to 3 as written they could then make a pairing code in the page, pair an agent, press Allow, tick Images, receive
drawings of the victim's data, and push proposals into the victim's page. The instance id of amendment 2 does not
help: they reach the real instance. An SSH tunnel does not help either: its far end is loopback on the node, like
everyone else's connection.

What stays true and is not changed by this design: a server without login on a shared machine already shows its
data to every local user who finds the port. The agent channel must not make that worse, and after this amendment
it does not: an unproven visitor sees exactly what they see today, and nothing of agents, proposals, drawings or
the activity log.

## Who may do what

| Requester | Proof | May use agent features |
|---|---|---|
| A signed-in user (login on) | the session, with its CSRF token, as amendment 1 | yes, as that user |
| The desktop app's own window | the app adds the owner header itself; other programs cannot | yes |
| A page that was unlocked (login off) | the owner header from a one-time key | yes, as the owner |
| Any other page (login off), from loopback or not, tunnelled or not | none | no: no button, the routes answer 403 |
| An agent with a token | the token, as amendment 1 | its tools only |
| A same-user process on the server's machine | the run file | may start a pairing and make an unlock key; nothing else |

With login off there is exactly one agent user, the owner. Proposals and drawings are delivered only to unlocked
pages.

## The run file

At start, when `agent.connections` is on and login is off, the server writes

```text
<state_dir>/run/agent-<instance>.json      {"instance", "url", "port", "pid", "started", "secret"}
```

- The directory is created 0700 and the file 0600, exclusively, owned by the server's user. If the state directory
  or `run/` is owned by someone else or is open to group or others, the server logs why and starts **with agent
  features off**. It never loosens or repairs permissions.
- `secret` is 32 random bytes, new at every start, removed at a clean stop. A file left by a crash is dead: its
  secret belongs to no running server.
- With several workers the file is written once by the starting process; workers read it.
- With login on the file is not needed and not written (a later option: let a same-user agent of the account that
  runs a personal server with login use it; not proposed now).

**The secret never travels.** Loopback ports are reused, and another user's program can sit on a port a stale file
names, answering with a copied instance id. So the local handshake is a proof in both directions:

1. the client sends a random nonce to `POST /api/v1/agent/local/hello`;
2. the server answers with its own nonce and `HMAC(secret, "server" ‖ instance ‖ client nonce)`. A program that does
   not hold the secret cannot produce it, and the client stops with "This is not the AnnZarro that wrote the file";
3. the client sends `HMAC(secret, "client" ‖ instance ‖ server nonce ‖ purpose)` with its request. Nonces are single
   use and live 30 seconds.

A relay gains nothing: while the real server runs, no other user can listen on its port, and when it does not run
there is nothing to relay to.
*(2026-12-12: this paragraph is wrong as written. See Correction 1 at the end of this file.)*

The two things the proof buys, and nothing more:

- `annzarro agent connect --local [--name NAME]`: starts a pairing without a code. The grant is **pending** and the
  owner still presses Allow in an unlocked page.
- `annzarro agent unlock`: prints a one-time key for a page (below).

It cannot allow an agent, change a scope, accept a proposal or read a drawing.

## Unlocking a page

- `annzarro start` already opens the browser. With agents on and login off it opens
  `http://127.0.0.1:<port>/#owner=<key>`. The key is in the fragment, so it reaches no log and no server but this
  one. It is 128 bits, valid 5 minutes, usable once.
- Later, or through a tunnel, or for a detached server: `annzarro agent unlock` (on the machine where AnnZarro runs,
  as the user who started it) prints a key. The user pastes it into the page.
- The page exchanges the key (`POST /api/v1/agent/owner`) for an owner token, keeps it in its storage under the
  instance id, removes the fragment from the address, and sends the token as `X-AnnZarro-Owner` on every agent
  route. A header a page sets itself cannot be sent by another site, so no further forgery check is needed. The
  stage frame of amendment 3 is the same origin and uses the same token.
- The token ends when the server stops, or with **Lock** in the panel.

**Why not a cookie.** Browsers send a cookie for `127.0.0.1` to every port on `127.0.0.1`. On a shared machine
another user's server on another port would receive it. Page storage is separate for each port. (The sign-in cookie
of a login server has the same property on a shared host without HTTPS; that is an existing matter for the hosting
checklist, not for this design.)

**The locked state.** With agents on, login off and no owner token, there is no Agents button. In its place, only on
a page whose address is loopback, a small lock icon opens:

> **Agents are locked on this page.**
> AnnZarro has no sign-in here, so it needs to know that you are the person who started it.
> On the computer where AnnZarro runs, as the same user, run `annzarro agent unlock` and paste the key here.
> [ key field ] **Unlock**

*(Amended 2026-12-13: this read "Wrong keys are limited to 5 a minute per address." The limit is dropped: the key
has 128 bits, and a count by address on loopback is one count for every user of the machine, so anyone could keep
the owner from unlocking. M2-CONTRACT 3h item 7; DECISIONS 2026-12-13; QUESTIONS Q21.)* On an address that is not
loopback nothing is shown at all.

## Is the state allowed: agents on, login off, TCP listener

Allowed, without an extra setting. With the proof in place the agent channel is closed to other local users; what
remains open is the page itself, which is today's behaviour and which a setting on the agent feature would not
change. Refusing would push people on clusters, the main users of the tunnel recipes, away from the safer of the
two things. Instead the state is always named:

- In the Agents panel, at the top, whenever login is off and this is not the desktop app:
  "**This AnnZarro has no sign-in. Other users of this machine can open it and see its data.** Agents work only on
  pages you unlocked. [Learn more]"
- At start, in the log, the same sentence once.

Beyond loopback, amendment 1's transport rule still holds: no pairing and no token over plain HTTP from another
machine. A server without login that listens on a network address is therefore usable by agents only through
HTTPS in front or a tunnel, and only from unlocked pages.

## A Unix socket for `/mcp`: not in M2

What it would give: access decided by the kernel, no secret, no port to collide with. What stands against it:

- The browser cannot use it. The TCP listener stays for the page, so the exposure of the page is unchanged, and the
  page still needs the unlock. The socket would replace only the agent's local handshake, which the run file
  already covers.
- Only our own bridge could speak to it; other MCP clients expect an address.
- Python has no Unix sockets on Windows, so the file path would have to exist anyway. Two mechanisms for one job.

If wanted later: `agent.socket`, Linux and macOS, an extra bind of the same app at `<state_dir>/run/agent.sock` in
the 0700 directory, with the peer's user id checked as well. About 1 day. Recommended only if the two-way proof
turns out to be a burden.

## Off means absent

`agent.connections: off` (the default on servers): no blueprint is registered, no agent route exists, including
`hello`; the page ships no Agents button, lock icon or polling; nothing is written to `run/`. This revises
amendment 2: `annzarro agent check` reports a 404 at `hello` as "No agent interface at this address: it is switched
off, or this is not AnnZarro 0.10 or later."

## Revisions to earlier amendments

**Amendment 1, question 9** now reads: *No agent connections without a signed-in user or proof of the owner. The
network address never counts, loopback included.* Recommended: yes. Its deployment table changes to:

| | Desktop app | Self-started server, login off | Server with login | Public site, login off |
|---|---|---|---|---|
| Agent connections | available; the app's window is the owner | on with `agent.connections` or `--agents`; unlocked pages only | on when an admin enables it | only for pages the operator unlocked; visitors see no trace of it |

**Amendment 2, prompt branches.** A code is made only in a signed-in or unlocked page. The loopback rows become:

| Case | Text |
|---|---|
| Agent on the machine where AnnZarro runs, same user (also the far end of a tunnel) | "Run `annzarro agent connect --local --name <you>` on {machine}. It needs no code: it proves that you run under my account. I will then allow you in AnnZarro." No address and no code are in the prompt. |
| Agent on that machine but under another account, or without access to my files (a container) | address `http://127.0.0.1:{server_port}{prefix}`, instance and one-time code, as before |
| Agent on the browser's computer, AnnZarro reached through a tunnel | the browser's address, instance and code, with the tunnel sentence |
| Agent elsewhere | unchanged (its own tunnel, or it cannot work) |

Question 1 of amendment 2 gains a choice under "On the computer where AnnZarro runs": "under my account" or "under
another account".

**Amendment 3.** Queued drawings are claimed only by signed-in or unlocked pages; Drawn for you and its images are
served only to them.

## What the docs must say

- **Hosting checklist and the personal-server and cluster pages**: a server without sign-in can be opened by every
  user of the machine it runs on, tunnel or not; a tunnel protects the way to the machine, not the port on it. On a
  shared machine use sign-in. Agents on such a server work only from an unlocked page, and the page says so.
- **The agents page**: the three ways to be trusted (sign in, the desktop app, unlock), the `--local` connection,
  and the limit below.
- Wording stays general: no site, node or scheduler is named.

## Residual risks

| Risk | Why it remains |
|---|---|
| An agent running as the user can read the run file, unlock a page for itself and allow itself | the operating system does not separate a user from their own programs; Allow protects against other people and remote agents, and the audit log records what was done |
| The administrator of the machine can read the file | as for every file |
| A state directory on a network file system with lax server-side permissions | the start-up check sees only what the local system reports |
| Other local users still see the data of a server without sign-in | existing behaviour; now stated in the panel, the log and the docs |

## Tests

- **Refused without proof**: a walk of the URL map with login off: every agent page route and the pairing route
  answer 403 from loopback without the owner header, with a wrong one, and with a cookie in its place.
- **The run file**: created 0600 in a 0700 directory; start with a group-readable directory leaves agents off and
  logs the reason; removed at stop; a second start invalidates the first secret.
- **The handshake**: a server stub that copies the instance id but lacks the secret is rejected by the client
  before any request; a replayed client proof is refused; nonces expire.
- **The key**: single use, 5 minutes, a right key accepted after any number of wrong ones (amended 2026-12-13,
  was "rate limit"; Q21); the fragment is gone from the address after the exchange; nothing
  about the owner is written to a cookie.
- **A process that cannot read the file**: `agent connect --local` and `agent unlock`, run with an empty state
  directory, end with "This AnnZarro was started by another user, or its run file cannot be read" and send nothing.
- **Two real identities** (Linux CI, where the runner has `sudo`): start as the runner; as a second user, reading
  the file fails, `--local` fails, the page loads but has no agent routes, and no pairing is possible. Skipped with
  its reason where a second user cannot be made.
- **Off means absent**: with the setting off the URL map holds no agent rule and the served page no agent script.

## Phasing

All in M2.

| Piece | Agent-days |
|---|---|
| Run file, permission checks, the two-way proof, `agent connect --local` | 0.75 |
| Owner key and token, the header on agent routes, start address, `agent unlock`, the locked state | 1 |
| Panel warning, log line, docs paragraphs, prompt branches | 0.25 |
| Tests, with the two-identity CI job | 0.5 |
| **Total** | **2.5** |

M2 grows from 27 to 29.5 agent-days. The estimate of 1 to 1.5 days covered the agent's side; the page's side is the
other half and cannot be left out.

## Open questions for the operator

1. **Proof for the page as well as the agent**, by an unlock key? Recommended: yes; without it the fix is hollow.
2. **Allow agents with login off on a TCP listener, with the standing warning**, rather than refuse? Recommended:
   yes.
3. **No Unix socket in M2.** Recommended: yes.
4. **`--local` still ends in a pending grant that needs Allow**, though a same-user agent could get around it?
   Recommended: yes. It keeps one flow and an audit record, and it is honest in the docs about what it is.
5. **Owner token in page storage and a header, never a cookie.** Recommended: yes.
6. **Should the hosting checklist also warn about sign-in cookies on shared hosts without HTTPS** (found while
   reasoning about ports)? Recommended: yes, as a separate small docs task.

## Correction 1 (2026-12-12, design agent, after the M2 red-team pass: findings M1, M2, M3)

**What was wrong.** "The run file" above ends: "A relay gains nothing: while the real server runs, no other user
can listen on its port, and when it does not run there is nothing to relay to." Both halves are false as general
statements, and amendment 5 leaned on them ("No relay is possible, by amendment 4's argument").

1. *The proof does not protect what follows it.* The two-way proof shows that the party answering the handshake
   knows the secret. It says nothing about the connection. A program that sits between client and server passes
   the handshake through untouched and then reads everything sent after it in the clear: the agent's token, the
   unlock key. So the proof never was what kept a relay out.
2. *What kept a relay out was one fact about addresses, and it holds for one address only:* nobody else can
   listen on the address **the server's own listener holds**. "Its port" is not that. A server bound to a node's
   address, or to `::` with IPv6 only, does not hold `127.0.0.1:P`; a server bound to `127.0.0.2` does not either.
   The design never said which address a client dials. The code dialled `127.0.0.1` in the bridge (M1) and in the
   address `annzarro start` opens (M2), whatever the listener held. Another local user could listen there and
   relay.
3. *"When it does not run there is nothing to relay to" forgets the restart.* A server that comes back on another
   port leaves the old port free while the user's tunnel still points at it. Whoever takes the old port relays to
   the new one; the user unlocks again through the page they have open, and the key crosses the relay (M3).

**The sentence, as it now stands.** *A client sends a secret only to an address that the server's listener holds,
taken as a literal from the run file. While the server runs, nobody else can listen there, so nobody stands
between. On any other address, the same port included, the proof protects nothing.*

**The rules that make it true** (M2-CONTRACT 3h item 3 has them with their tests):

- With agents on and login off the server holds **both loopback addresses of its port**, `127.0.0.1:P` and
  `[::1]:P` where the family exists, besides what `--host` names. If it cannot, it starts with agent features off
  and says which address is taken.
- The run file's `url` is an address the listener holds, as an IP literal; with TLS, the listener's own address
  with scheme `https` and the certificate's fingerprint beside it.
- The bridge dials exactly that address. It never puts `127.0.0.1` in place of another address and never changes
  the scheme. A run file that names anything else is refused and nothing is sent.
- `annzarro start` opens the address of the run file, and makes no unlock key when there is none.
- To verify per platform: that a second user cannot bind a loopback address beside the server's listener (Linux:
  a listening wildcard socket excludes it; macOS and Windows may allow a more specific bind, which is why the
  server binds the loopback addresses itself). The two-identity test of "Tests" above is extended to this.

**The page's side has no such rule, and cannot have one.** The browser dials whatever address the user typed or
the tunnel gave it, and there is no run file in a browser. A relay in front of the page serves the page, so
whatever the page does with a key, the relay can do. For M3 the design can only make the risk visible where the
user can act:

- `annzarro agent unlock` prints the port the server listens on and says: "Paste the key only into a page that
  reaches that port. Through an SSH tunnel: the tunnel must end at 127.0.0.1:<port>; after a restart of AnnZarro,
  make the tunnel again first." The lock dialog carries the same sentence.
- A start that finds the port it used last time held by another program says so, on the terminal and in the log.
- With login off, **Lock ends every owner token**, not only the one of the page that pressed it. This revises
  "The token ends when the server stops, or with Lock in the panel": Lock is now the user's remedy after any
  doubt, and it must reach a copied token.

**Residual risks, added to the table above.**

| Risk | Why it remains |
|---|---|
| A relay in front of the user's page (a stale tunnel after a restart, a port taken while AnnZarro was down): another user of the node reads the unlock key or the owner token and acts as the owner until Lock or the next restart | plain HTTP on loopback gives the browser no way to know which program answers; the cure is sign-in, HTTPS, or checking the tunnel's port against what `agent unlock` prints |
| A platform where another user can bind a loopback address beside the server's listener | not known to exist once the server binds both loopback addresses itself; the two-identity test is the evidence per platform |

**Tests, added.** The bridge sends nothing when the run file names an address that is not a loopback literal (or
an `https` address with its fingerprint). For `--host` a node address, `::`, `127.0.0.2` and `localhost`: the run
file and the opening address name one address, and a second bind of it fails. A start with `127.0.0.1:P` taken
leaves agent features off. Lock in one page ends a token held by another.
