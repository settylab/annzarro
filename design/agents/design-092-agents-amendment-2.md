# Amendment 2 to design-092-agents.md: how the Connect prompt says where this AnnZarro is

2026-12-11, after the operator's point: "the server may be using a proxy (like SOCKS5) or other peculiarities for
reaching the server. Anything the interface can know should be considered in the prompt it may provide to hook up a
new agent." Amendment 1 is unchanged; this replaces only the fixed Connect text of its panel (item 3) with a text
that is composed from facts, and adds one route, one command and one stored id. Read against `0e2bbcfb`; nothing run.

## Summary

1. The address in the browser is right for the browser, not necessarily for the agent. The prompt is composed from
   what the page and the server know, plus at most two questions to the user about what neither can know.
2. The key case is a loopback address (`http://localhost:8765`): the desktop app aside, it means "same computer" or
   "an SSH tunnel", and the page cannot tell which. It asks where the agent runs and writes the route for that answer.
3. Every instance gets a stable id. The prompt carries it, the agent's program checks it **before** it sends the
   code, so a code is never spent on, or leaked to, a different server.
4. A check without any secret, `annzarro agent check URL --instance ID`, says which hop failed in a sentence the
   agent can act on.
5. Some placements cannot work (a cloud agent and a server on loopback). The prompt says so and points at the
   0.9.2 route: write the set offline, hand over a file or a link.
6. Cost: 3 agent-days, all in 0.9.3.

## What can be known

| Fact | Source | Certain? |
|---|---|---|
| The origin the browser uses: scheme, host, port | `window.location` | yes, for the browser |
| The path prefix | `<meta name="annzarro-root">` (`server.url_prefix`, or `X-Forwarded-Prefix` from a trusted proxy), `utils/app-url.js` | yes |
| The page is the desktop app | the app's frame flag | yes |
| Secure context | `window.isSecureContext` (true for HTTPS and for loopback) | yes |
| What the server listens on: host, port, own TLS | `server.host`, `server.port`, `https_enabled` | yes |
| A reverse proxy is declared | `server.proxy_count`, `url_prefix` | yes |
| A proxy is there but not declared | `X-Forwarded-*` on the request with `proxy_count` 0 (`metrics.py` already notes it) | a strong hint |
| The browser's port differs from the server's | `location.port` against `server.port` | certain sign of a tunnel, a port mapping or a proxy |
| The browser says a public or private host while the server listens on loopback only | the two above | certain sign of a proxy on the server's machine |
| The server runs inside a batch job, a container or an SSH session | `SLURM_JOB_ID` and its like, `APPTAINER_CONTAINER`, `/.dockerenv`, `SSH_CONNECTION` in the server's environment | hints |
| The server's machine name | `socket.gethostname()` | yes; shown only to an administrator or on a server without login on loopback, as `/status` is |
| The server's own certificate fingerprint | the configured certificate file | yes, when the server terminates TLS itself |
| Login on or off | `auth.enabled` | yes |
| The host is private | loopback, RFC 1918 and link-local addresses, a name without a dot, `.local`, `.internal` | a heuristic |

What nothing in AnnZarro can know, and why it asks or tests instead:

- **A SOCKS proxy, a VPN or a PAC file in the browser.** A page cannot read the browser's proxy settings.
- **Whether a loopback address is this computer or the far end of an SSH tunnel.** Both arrive from `127.0.0.1`.
- **Whether the browser was told to accept an untrusted certificate**, and whether a proxy in front uses a private
  certificate authority.
- **A sign-in wall in front** (SSO, a proxy that wants its own cookie). The server sees only requests that passed.
- **Where the agent runs.**

## The two questions

Asked in the Connect section before the code is made, only when the answer changes the text. Each is one choice.

**Q1, when the browser's address is loopback and this is not the desktop app:**
"Where does your agent run?"
- **On this computer** (the one showing this page)
- **On the computer where AnnZarro runs** (`<machine name>`, when it may be shown)
- **Somewhere else** (another computer, or a cloud service)

**Q2, when the browser's address is not loopback:**
"Can your agent open `<origin>` the way this browser does?"
- **Yes**
- **Only through a proxy or VPN** (then one field: "Proxy address, if you know it", for example
  `socks5h://127.0.0.1:1080`; left empty, the text tells the agent to ask)
- **Not sure** (the text leads with the check)

The answer is kept in this browser for the next time. Nothing is asked in the desktop app.

## Which placements work

| AnnZarro is reached by the browser at | Agent on the browser's computer | Agent on AnnZarro's computer | Agent on another computer | Cloud agent |
|---|---|---|---|---|
| Desktop app | yes, through the endpoint file | the same computer | no | no |
| `localhost`, server on this computer | yes, same address | the same computer | needs its own tunnel | no |
| `localhost` through an SSH tunnel (personal-server and cluster recipes) | yes, same address, while the tunnel is up | yes, at the server's own address, no tunnel | needs its own tunnel | no |
| A container's mapped port (`-p 9000:8765`) | yes, the mapped address | inside the container: the inner port; on the host: the mapped one | by the host's address, if it is published | no |
| A lab address on a private network | yes | yes, at the local address | if it is on that network or VPN | no |
| A public HTTPS address | yes | yes | yes | yes |
| Behind a sign-in wall in front | only if the wall lets `/mcp` through | yes, at the local address behind the wall | as the first column | as the first column |
| Plain HTTP over a network | no: pairing is refused (amendment 1) | yes, at loopback | no | no |

"No" for a cloud agent on a private address is stated in the prompt itself, with the alternative: the agent writes
the panel set with the 0.9.2 tools and the user opens the file or link.

## What the server exposes

**An instance id.** 128 random bits, made at the first start and kept in `<state_dir>/instance-id`, the same in
every worker and across restarts. It is not a secret. It generalises the `X-AnnZarro-Instance` header that a run of
`annzarro export` already sets for its private server (`core.py`); every answer of the agent routes carries it.

**`GET <root>/api/v1/agent/hello`**, no sign-in, cookies ignored, answered the same to everyone:

```json
{"annzarro": true, "instance": "3f9c21ab6d0e4c57a1b2c3d4e5f60718", "mcp": "/annzarro/mcp",
 "pairing": "open", "protocol": 1}
```

`pairing` is `open`, `off` (agent connections are not enabled) or `insecure` (this request came over plain HTTP
from beyond loopback). No version, no machine name, no dataset: a public site gives nothing away with it. Where
agent connections are off the route still answers, so that the check can say "not enabled" instead of "not found".

**The code is bound to the instance on the client side.** The prompt gives the first 8 characters of the id. The
agent's program reads `hello`, compares, and only then sends the code. A code can only ever be redeemed where it was
made, so the server side needs no change; what the binding adds is that a mistaken or hostile address fails with
"this is another AnnZarro" before the code leaves the agent's machine. The saved token file records the full id (and
the certificate fingerprint when one was pinned); a later mismatch stops with the same message.

**For administrators**, two settings in the policy registry: `agent.public_url` (the address to advertise instead
of the browser's, for sites whose agents use another name or port) and `agent.reach_note` (one plain-text line for
the prompt, for example "Agents outside the campus network need the VPN"). The hosting checklist gains a paragraph:
a proxy that asks for its own sign-in must let `<prefix>/mcp` and `<prefix>/api/v1/agent/` through, because these
authenticate themselves.

## The check

```console
$ annzarro agent check https://lab.example.org/annzarro --instance 3f9c21ab
```

It needs no code and sends no secret. It tries, in order, and stops at the first failure with one sentence:

| Step | Failure says |
|---|---|
| Name | "`lab.example.org` does not resolve from this machine. It may be a name that exists only on the user's network." |
| Connection | "Nothing answers at `127.0.0.1:8765` from this machine. If the user reaches AnnZarro through an SSH tunnel, the tunnel exists on their computer, not here. Ask where AnnZarro runs, or for a tunnel of your own." |
| Proxy | "The proxy `socks5h://127.0.0.1:1080` did not accept the connection." |
| TLS | "The certificate of `lab.example.org` is not trusted here (`<reason>`). Do not turn verification off. Ask the user for the certificate authority file (`--ca FILE`), or use the fingerprint from the Connect text (`--cert-sha256`)." |
| AnnZarro | "`<url>` answered, but not as AnnZarro: a sign-in page of `<host of the redirect>`. Something in front of AnnZarro asks for its own sign-in; an agent cannot pass it. Ask the administrator to let `/mcp` through, or run on AnnZarro's own machine." Or: "`<url>` is a web server without AnnZarro at this path. Check the path prefix." |
| Instance | "This is AnnZarro, but another one (`a81b…`) than the Connect text names (`3f9c…`). A tunnel or port may point at a different server. The code was not sent." |
| Pairing | "Agent connections are not enabled on this AnnZarro." Or: "This address is plain HTTP over a network; AnnZarro does not pair over it. Use HTTPS or an SSH tunnel." |
| All pass | "Reached AnnZarro `3f9c21ab` at `<url>`. Pairing is open." |

`annzarro agent connect` runs the same steps first. Without the package, the prompt's fallback is one line,
`curl -sS <url>/api/v1/agent/hello`, and the agent compares the id itself. The bridge honours `HTTPS_PROXY` and
`ALL_PROXY`, and `--proxy`; SOCKS needs the extra `annzarro[socks]` (PySocks), and the message says so when it is
missing.

## The prompt

*(Amended 2026-12-13, M2-CONTRACT 3k: the "To connect" line is the three steps of 3k item 1, since a code on a
command line can be read by other users; the "Without the annzarro package" line is printed only for an `https`
address without a pinned certificate, and no longer offers the public instance id as a check.)*

One template; the UI fills the placeholders and keeps only the lines whose condition holds.

```text
Connect to my AnnZarro to help me with {dataset_name}.

Address: {agent_url}
Instance: {instance_short}
One-time pairing code: {code} (valid 10 minutes, works once)
{if cert_pin}Certificate SHA-256: {cert_sha256}{end}

{route_paragraph}

To connect:
1. Run  annzarro agent connect {agent_url} --instance {instance_short} --code-file{proxy_flag}{cert_flag}
   It makes a private file and prints its path.
2. Write the pairing code into that file with your file-writing tool. Never put the code into a shell
   command: other users of your computer can read command lines.
3. Run the same command again.
If you have no file-writing tool:  printf '%s\n' {code} | annzarro agent connect {agent_url} --instance {instance_short} --code-stdin{proxy_flag}{cert_flag}
   Other users of your computer can then read the code while the command runs.
Check first, if in doubt:  annzarro agent check {agent_url} --instance {instance_short}{proxy_flag}{cert_flag}
{if https_unpinned}Without the annzarro package: add {agent_url}/mcp as an MCP server and call its tool pair with the code.
Your MCP client must verify the server's certificate; never turn that off.{end}

{if reach_note}Note from this site: {reach_note}{end}
I will be asked in AnnZarro to allow you. If the check fails, tell me what it said; do not work around it.
Read {docs_url} first.
```

`{agent_url}` and `{route_paragraph}` by case:

| Case | `agent_url` | `route_paragraph` |
|---|---|---|
| Desktop app | none; the command is `annzarro agent connect --app` (amended 2026-12-13: it read `--app --code {code}`; `--app` needs no code, M3-CONTRACT 10.4, and no code is ever on a command line, M2-CONTRACT 3k) | "AnnZarro runs as an app on my computer. You must run on the same computer; the command finds it." |
| Loopback, agent on this computer | the browser's address | "This address is local to my computer, where you run too." With a tunnel hint (the ports differ, or the server runs in a job or an SSH session): "It is an SSH tunnel that I keep open; if it closes, the connection ends until I reopen it." |
| Loopback, agent on AnnZarro's computer | `http://127.0.0.1:{server_port}{prefix}` | "You run on the machine where AnnZarro runs ({machine}). Use its own address there, not the one in my browser." |
| Loopback, agent elsewhere | the browser's address, marked | "This address works only on my computer; AnnZarro runs on {machine or 'another machine'}. You need a tunnel of your own, for example `ssh -N -L {port}:127.0.0.1:{server_port} <user>@{machine}`, then use `http://127.0.0.1:{port}{prefix}`. If you are a cloud service and cannot open a tunnel, say so: you can instead write a panel set file for me to open." |
| Network address, agent can reach it | `agent.public_url`, else the browser's address | nothing, or for a private host: "This address is on a private network; you must be on it." |
| Network address, through a proxy | the same | "I reach this through a proxy. Use {proxy}" or "Ask me for the proxy address." `{proxy_flag}` is ` --proxy {proxy}`. |
| Network address, not sure | the same | "I do not know whether you can reach this address. Run the check first." |
| Plain HTTP beyond loopback | no code is made | the section says instead: "This AnnZarro is reached over plain HTTP at {host}. An agent's token would cross the network unprotected, so agents cannot connect this way. Use an SSH tunnel to it, or ask for HTTPS." |

`{cert_pin}` holds when the server terminates TLS itself; a fingerprint behind a proxy would be the wrong one and is
left out. Login on or off does not change the text: the token is the agent's sign-in either way. With login off
beyond loopback there is no Connect section at all (amendment 1).

## Security notes

- The only secret-like thing in the prompt is the one-time code. The instance id, the fingerprint and the address
  are not secrets. A proxy address the user types is shown as typed and never includes credentials: the field
  refuses an address with a user or password part, with "Give your agent proxy credentials separately."
- Nothing ever suggests turning certificate checks off. There is no `--insecure`. A pin applies to one host, is
  recorded with the token, and a changed certificate stops with a message.
- The instance check comes before the code is sent, which closes the relay case: an address that leads to someone
  else's server gets no code to pass on.
- `hello` is the same for everyone and names nothing about the site, so it is safe on a public server. It ignores
  cookies and sets no CORS headers.
- The machine name appears only where `/status` would show it to this user.
- `agent.reach_note` is administrator text; it is shown as plain text under "Note from this site".
- A tunnel command in the prompt is a template with `<user>` left open. AnnZarro never writes a user name, a key
  path or a jump host it guessed.

## Effect on phasing

0.9.2 is unchanged (17 days). 0.9.3 grows from 19 to 22:

| Piece | Agent-days |
|---|---|
| Instance id, `hello`, the id on agent answers and in the token file | 0.5 |
| Reach facts on the server and the page, the two questions, the composed prompt and its cases, with a Node test per case | 1 |
| `annzarro agent check`, its messages, proxy and certificate pin handling, the `socks` extra | 1.25 |
| `agent.public_url`, `agent.reach_note`, the hosting-checklist paragraph | 0.25 |

## Open questions for the operator

1. **Ask at most two questions rather than guess** where the agent runs? Recommended: yes. A wrong guess costs the
   user a failed pairing they cannot diagnose.
2. **Show the machine name in the prompt** only where `/status` would? Recommended: yes.
3. **Support SOCKS in the bridge through an optional extra**, not a core dependency? Recommended: yes.
4. **No `--insecure`, ever; pin or CA file only?** Recommended: yes.
5. **`hello` answers on every server, also where agents are off?** Recommended: yes; it reveals only that this is
   AnnZarro, which the page already does.
