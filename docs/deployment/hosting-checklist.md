# Hosting checklist

Go through this list before you give a lab server's address to anyone. Each item names the
setting or command that checks it. Background is in {doc}`lab-server` and {doc}`authentication`.

## Before the first user

- **TLS in front.** The server listens on `127.0.0.1` and is reached only through an HTTPS
  proxy. Plain HTTP sends passwords and session cookies in clear text.
- **Login is on.** `curl -s -o /dev/null -w '%{http_code}\n' https://<host>/api/v1/datasets`
  returns `401`. The startup log contains no `SECURITY` banner.
- **No "No login" badge.** If the header shows it, the server is shared with login off
  (`--auth-disabled`, `ANNZARRO_AUTH_DISABLED=true` or `auth.enabled: false`). Anyone who reaches the
  port can then open every dataset under the data directory and delete every panel set.

  ```{figure} ../_static/screens/deployment/header-no-login.png
  :class: screenshot
  :alt: Header with the yellow No login badge

  The warning badge of a shared server without login.
  ```

- **Login key unset and private.** `auth.secret_key` is not in any configuration file;
  `annzarro_secret_key` beside the users file exists with mode 0600 and is not in a backup that
  others can read. Anyone holding it can sign in as any user.
- **Users file private.** `auth.user_file` points outside the data directory, mode 0600,
  owned by the service account.
- **Admins are few.** `annzarro user list` shows "Admin: Yes" only for people who should
  manage users, data directories and settings in the admin interface ({doc}`admin`) and delete or
  overwrite anyone's panel sets.
- **Data directory and allowed directories are what you mean to share.**
  `annzarro config show --config <file>` lists `server.data_dir` and `server.allowed_dirs`. Every
  readable store under those trees can be opened by every unrestricted user, linked or not ({doc}`authentication`).
- **Admins can read any file the server process can.** By default
  (`server.arbitrary_paths: admins`) an admin may open any path the service account can read,
  and each such open is logged with the admin's name; other users stay confined to the trees
  above. Keep the admin list short, or lock admins in too with `server.arbitrary_paths: none`.
- **Links in the data directories are followed.** By default a symlink in a data directory or inside a
  store is followed wherever it points, so anyone who can write there can make the server read any file
  its account can read, apart from AnnZarro's own (state, cache and configuration folders, users file,
  log), which are never read as dataset content (files named individually are caught even through a hard link; any other
  hard link into those folders relies on the operating system, `protected_hardlinks` on Linux). Run it under an account with
  the least permissions it needs, or set
  `server.follow_symlinks_outside: false` ({doc}`authentication`).
- **Threaded workers.** The bundled gunicorn configuration, which `annzarro serve` runs, uses
  `gthread` (`server.threads`, default 4); keep it if you start gunicorn with your own options.
- **The server does not stop itself.** `server.idle_stop_min` is `0` (the default): a server that people use stays up. A value above 0 ends `annzarro start` after that many minutes without a request, which `annzarro panel-sets open --start` uses (120) for the short-lived, sign-in-free server it starts for one dataset; never set it on a hosted server.
- **Stores read-only for the service account** (the recommended state). Nothing under the data
  directory is written; panel sets go to `<state_dir>/panel-sets/`. If `annzarro paths` shows panel
  sets in `<data_dir>/sessions` (legacy), run `annzarro panel-sets migrate` first.
- **Writing panel sets into datasets is off, or you mean it.** `dataset.panel_sets.write`
  ({ref}`policy <policy-dataset-panel-sets-write>`; `server.dataset_panel_sets.write` in the YAML, the Settings
  page, or `--allow-dataset-writes`) is `off` on a server by default. Set to `admins` (needs login) or
  `all`, those users can save panel sets into a dataset itself (`uns/annzarro/panel_sets`) and delete
  any set stored there, also one someone else saved; the startup log warns. Before you turn it on:
  - The service account needs write permission on every store that should take panel sets; the
    stores are then no longer read-only for it.
  - A set saved there is seen by everyone who opens that dataset, on this server and on any other
    AnnZarro the file is copied to, and it travels with the file. Its name and layout are visible to
    all of them.
  - The data is never changed, but the store is: back it up first, and keep it on storage with file
    locking (an .h5ad file is saved only when no other program has it open).
- **Refresh dataset is open to the users you mean.** `dataset.refresh`
  ({ref}`admin-dataset-refresh`; `server.dataset_refresh`) is `all` by default: every user can make
  the server reread a dataset from disk. `admins` keeps the button for administrators, `off` hides it
  for everyone. AnnZarro's own checks for changed files keep running either way.
- **Agent connections are off, or you mean them.** `agent.connections`
  ({ref}`admin-agent-connections`; `agent.connections` in the YAML) is `false` by default: the server has no agent
  address, the page shows no Agents button, and nothing is stored for agents. It is read at start, so check the
  running server's configuration, not the file you meant to deploy. Keep it off on a public site. If you turn it on:
  keep login on (without it only a page unlocked by the owner works, or every visitor's where `agent.visitors` is on, and every user of the machine can still open the
  server and see its data); let the agents' computers reach the encrypted port (set `agent.port` and open it; what the way without it leaves readable is under
  {ref}`the two ways <checklist-agent-ways>`); serve HTTPS where you can; set `agent.public_url` when the proxy serves AnnZarro under a name that is not the machine's own (agents are refused as `unknown_host` under any name AnnZarro does not know; `server.allowed_hosts` adds more); the proxy passes the client's `Host` on (as `Host` or `X-Forwarded-Host`) and itself answers only for its own server names (a proxy that sends its upstream address as `Host` and no `X-Forwarded-Host` hides the browser's name from AnnZarro, and then its own server-name check is the only one); let `<prefix>/mcp` and `<prefix>/api/v1/agent/`
  through any sign-in wall in front; have a declared proxy (`server.proxy_count`) send `X-Forwarded-For`, because a
  request without it is not taken as coming from this machine, and declare any proxy that speaks plain HTTP (one that
  adds no header at all cannot be seen, and every client behind it looks local); set `server.proxy_count` behind any proxy, also one
  on the same machine that holds the certificate, because an agent counts as on HTTPS only where AnnZarro terminates TLS itself
  or the proxy is declared, and otherwise gets the plain-HTTP lifetimes (without sign-in it is refused); and decide `agent.images` and `agent.values` (drawings, exact coordinates and the numbers of plots leave
  the server to wherever the agent runs; `agent.values` is off by default with sign-in and on without it, and each user's tick per dataset starts off); decide `agent.max_level` (with sign-in nothing
  above asking is offered until you raise it). A drawing is made by the user's own browser, one at a
  time, and the server keeps the images only for `agent.render_keep_min` minutes: check `agent.renders_per_hour`,
  `agent.render_plot_s` and `agent.render_max_mb` against the data and the disk of the state directory. An upload carries its image
  base64-encoded, about 1.4 times its size (43 MB for the default 8 MB image when it is four times over), so `agent.render_max_mb` must stay
  well inside `server.max_request_mb` (64 by default) and the proxy's own body limit.
(agents-plain-http)=
- **Agents over plain HTTP, the old way.** This item is about agents with a one-time code and a token ({ref}`the old way <agents-old-way>`); an agent that
  connects with a prompt has a key, which nobody can read on the way ({ref}`the two ways <checklist-agent-ways>`). With sign-in, an agent may pair and work over plain HTTP, as your users' browsers already sign
  in over it. Campus networks often cannot get a trusted certificate, and the login protects against other users. It does not
  protect against someone who can read the network traffic: they could read an agent's token, as they can already read passwords
  and session cookies, and the session cookie reaches further than the token. Over plain HTTP, someone on the path can also change
  what the agent is told, not only read it; HTTPS or a tunnel prevents that. So a token that has gone over plain HTTP lasts a
  shorter time: 24 hours from its first use over plain HTTP, and 2 hours without a request (`agent.http_max_age_h`,
  `agent.http_idle_h`), instead of 30 days and 7 days. The panel and the Allow dialog say "over plain HTTP", and the agent is told
  so. To keep the normal lifetimes:
  - **Serve HTTPS with your own certificate.** A self-signed one is enough: set `server.https_enabled`, `server.cert_file` and
    `server.key_file`, and the Connect text carries the certificate's fingerprint (`--cert-sha256`), which `annzarro agent connect`
    checks before it sends anything. Browsers warn about a self-signed certificate. Where a proxy holds the certificate, give the
    agent the fingerprint yourself (`openssl x509 -noout -fingerprint -sha256 -in cert.pem`).
  - **Or use an SSH tunnel** from the agent's computer. `annzarro agent connect` sends no pairing code to plain loopback without
    the run file, and a server with sign-in writes none, so through a tunnel the agent connects with an MCP client at
    `http://127.0.0.1:<port>/mcp` and its `pair` tool. The code has to be made in a page opened at the server's network or HTTPS
    address: a page reached through a tunnel offers none.

  `auth.cookie_secure: true` refuses sign-in over plain HTTP, and agents with it. Without sign-in, nothing changes: tokens and
  pairing codes are refused over plain HTTP from another machine.
- **Agent limits and workers.** Limits on agents (calls a minute, waits, drawings, and how often a pairing code may be tried) hold
  for the whole server, whatever the number of workers. A code can be tried 10 times a minute, only by someone who already holds its
  first half; a code has 2^80 values and lives ten minutes.
- **Pairing codes and shared agent computers (the old way).** An agent with a file-writing tool hands its code over in a private file
  (`annzarro agent connect --code-file`). An agent whose only tool is a shell cannot keep it out of the process list: another
  user of the agent's computer who watches that list can spend the code first, and the owner then sees the request they expect
  while their own agent reports that the code was not accepted. A file tool that itself runs a shell line is the same case.
- **Without sign-in, the server's names.** A shared server without sign-in answers only to `localhost`, IP addresses, the machine's own names, `server.host`, `agent.public_url`'s host and `server.allowed_hosts`; a request for any other name is `403 unknown_host`. If a proxy passes its public name on as `Host`, list that name in `server.allowed_hosts`. A server that listens on a loopback address behind a proxy must set `server.hosted: true`; without it only `localhost`, names ending in `.localhost` and IP addresses are answered, so a hosts-file alias, LAN name or tunnel name for such a server is refused until you set it. Agents are checked against the same names, with sign-in too.
- **The name a proxy sends to `annzarro start`.** This concerns a server that is not shared: `annzarro start` on a loopback address, or an explicit `server.hosted: false`. `annzarro serve` and the container image count as shared, and there only the forwarded name counts. Behind a declared proxy (`server.proxy_count`), such a server also checks the `Host` the proxy itself sends to it, because a web page can send the forwarded name itself. A proxy that passes its public name on, or sends an IP address, needs nothing, as long as AnnZarro knows that name. With sign-in, if the proxy sends a name of its own, add that name to `server.allowed_hosts`, or agents are refused with `403 unknown_host` and `reason: "proxy_host"`. Without sign-in a listed name does not help there: set `server.hosted: true`.
- **A plain-HTTP front adds `X-Forwarded-For` and is declared.** `Forwarded`, `X-Real-IP`, `Via` and `X-Forwarded-*` all count as proxy headers
  (`server.proxy_count` above 0). A front that adds none of them cannot be seen, and a request through it looks like one from the
  machine itself, so a front that speaks plain HTTP must add `X-Forwarded-For` and be counted in `server.proxy_count`.
- **Pages that share an origin share page storage.** Two AnnZarro instances under one host name and port (different paths) share the
  browser's page storage (local storage), so each can read what the other keeps there. Give each instance its own name or port when the
  users of one must not touch the other's pages.
- **Visitors' agents are off, or you mean them.** {ref}`agent.visitors <policy-agent-visitors>` is `false` by default. With `true`, everybody
  who can open a server without sign-in can have agents work on it, up to `agent.max_visitors` people at a time.
- **A server without sign-in is not for a shared machine.** Every user of the machine can open it, with or without a tunnel (a tunnel
  protects the way to the machine, not the port on it). To use agents on it, `annzarro agent unlock` prints the port the key belongs to; paste
  the key only into a page that reaches that port, and after a restart of AnnZarro make the tunnel again first.
- **Remote stores.** Either `remote_stores: deny`, or a `remote_allowlist` of the exact
  bucket or URL prefixes you serve. Never `allow` without an allowlist on a shared server (the
  server logs a warning if you do). Admins can change the state in the browser under Admin > Data
  sources > Remote datasets; what the YAML sets is the upper limit, and `policy.locked:
  [feature.remote_stores]` takes the card away from them. It is separate from the Gene Set Analysis
  switch on the Settings page. Use `remote_credentials: environment` only if the service
  account's cloud credentials may be read by every user.
- **`proxy_count` matches the number of proxies** in front (1 for nginx alone). It is 0 by
  default; without it the login cookie is not marked `Secure` behind a TLS proxy. A higher value
  lets clients forge `X-Forwarded-For`, `X-Forwarded-Proto` and `X-Forwarded-Host`.
- **Secure login cookie.** Signed in over HTTPS, the browser's `session` cookie shows the
  `Secure`, `HttpOnly` and `SameSite=Lax` flags (developer tools, Application or Storage tab).
  Leave `auth.cookie_secure` at `auto`.
- **Session timeout.** `auth.session_timeout` (default 28,800 s, 8 hours idle) suits your users.
- **Branding.** `branding.contact_info` names your lab and a contact who answers questions
  about accounts. Without it the login page shows no contact.
- **Open to the public?** Then you also owe your visitors an imprint (Germany and Austria), a
  privacy notice, a log retention period, `site.robots: noindex` unless you want search engines,
  and a licence for every dataset you show. Set `site.imprint`, `site.privacy` and
  `site.accessibility` so the links appear on every page, and read {doc}`public-site` first.
- **Proxy keeps connections and speaks HTTP/2.** nginx has `upstream { server 127.0.0.1:8000;
  keepalive 128; keepalive_timeout 4s; }` (4 s: shorter than gunicorn's 5 s idle close),
  `proxy_http_version 1.1;` and `proxy_set_header Connection "";`, and the `listen` line has HTTP/2
  (`http2 on;`, or `listen 443 ssl http2;` before nginx 1.25.1). `curl -sI --http2 https://<host>/login`
  starts with `HTTP/2 200`. Without the first, every request opens a new connection to gunicorn
  on nginx before 1.29.7 ({doc}`lab-server`).
- **The first visit is about 580 small files; HTTP/2 is what makes that fast.** AnnZarro sends
  each script, style and font under a token of its release and tells the browser to keep it for a
  year, so every later visit and reload asks for none of them. It cannot shorten the first visit,
  which is limited by how many requests one connection may have in flight; HTTP/2 at the proxy
  (the previous item) removes that limit.
- **Upgrade by stopping, installing, starting.** A page and its files must come from the same
  release, so a request for a file under another release's token is refused with `410` (the open
  page tells its user to reload). Never replace the files under a running server. Behind several
  hosts, use session affinity, or stop all of them before starting the upgraded ones: a page
  rendered by a new host whose script requests reach an old one does not start until the old
  host is gone.
- **Health check.** `curl -fsS https://<host>/api/v1/health` returns `{"status": "ok"}` without
  logging in. Point the service manager, container and load balancer probes at it, not at
  `/api/v1/status`, which asks for a login ({doc}`lab-server`).
- **Memory.** `gunicorn workers x (cache_memory_mb + compute_budget_mb)` fits the host, with room for the
  chunks being read ({ref}`compute-memory`).
- **Long URLs.** nginx `large_client_header_buffers 4 32k;` is always needed: the web client
  sends about 12 KB request lines for 2,000 genes, over the default 8 KB (414). It bounds the line (414 above
  32 KB). The bundled gunicorn configuration sets no limit of its own (`server.limit_request_line:
  0`); do not add `--limit-request-line` to the command, as a value of 8190 or less refuses the
  long URLs the web client builds ({doc}`lab-server`).

(checklist-agent-ways)=
## Agents: the two ways, and what each leaves readable

An agent reaches AnnZarro in one of two ways. It takes the encrypted one wherever it can, so the decision here is whether it can.

- **Encrypted.** AnnZarro opens a second port for agents, with TLS 1.3 and a key of its own. The prompt tells the agent which key to
  expect, so no certificate is needed, and a program that answers in AnnZarro's place is recognised before anything is sent. To have it,
  the agent's computer must reach that port: set `agent.port`, and open it in the firewall ({ref}`admin-agent-connections`).
- **Signed, over the page's port.** The agent signs each request with its key, and AnnZarro signs each answer. Signing does not hide
  anything. Over plain HTTP, **everybody who can read the network traffic reads the whole conversation**: which datasets the agent asks about, its
  questions and proposals, and every answer with its data. `agent.plain_http: false` closes this way over plain HTTP.

| What travels over plain HTTP | Somebody who only reads it gets | Somebody who changes it gets |
|---|---|---|
| The page itself, between the browser and AnnZarro | everything the page shows, the sign-in cookie, and the password itself if the user signs in while they read. They can then allow an agent of their own, and that agent outlives the cookie: up to 30 days, until the user removes it | everything. They are the page: they press Allow, paste a code, read and change what the user sees. Nothing AnnZarro signs changes that |
| The prompt, as the page shows it | an address, a fingerprint and an invitation: nothing by reading alone | the agent trusts their program in place of AnnZarro, and what it sends goes to them. They get nothing from AnnZarro by that alone |
| A request of the agent | its content: which dataset, which question, what it proposes | nothing: a changed request is refused. They can drop or delay it |
| An answer | its content: the data the agent was allowed to read | nothing: the agent uses nothing of a changed answer. They can drop or delay it |
| The same request, sent again | nothing more | nothing: a call is done once. The agent may be left unsure whether it happened, and is told so |

Somebody on the way can also block the encrypted port, so that an agent with a new prompt takes the readable way. An agent that is already
connected encrypted never changes to it by itself, and the Agents panel names the way of each agent.

So over plain HTTP the page is the weaker part: an encrypted agent does not help a user whose password was read. Serve HTTPS, or use an SSH
tunnel, where others can read the network. Behind a site's HTTPS an agent that cannot reach the encrypted port is signed as well. The
proxy that ends TLS reads everything that passes it. It cannot act as the agent.

**What neither way protects against:**

- **A program that runs as the user.** It reads the run file, the agent's key file and AnnZarro's key, can unlock a page and allow
  itself. The operating system does not separate a user from their programs.
- **The first prompt is a command the agent runs.** Whoever can change it can make the agent run something else.
- **A page or a first prompt changed on a plain-HTTP way:** the first two rows of the table.
- **A copied state folder.** It holds AnnZarro's key, and, if it was copied while a server without sign-in ran, the secret that makes
  its holder the owner until that server stops. With the key they can pose as this AnnZarro to its agents and read what the agents send. The cure for both is
  `annzarro agent new-key --now` ({ref}`AnnZarro's key <agents-new-key>`).
- **A copied agent folder** (`~/.annzarro-agent/` on the agent's computer) is those agents, at every AnnZarro they are connected to, until
  **Revoke** or the end of the 30 days. The folder lies outside the state folder, so a copy of one is not a copy of the other; a copy of the
  whole home folder is both.
- **A request code changed on its way to the user**, by somebody who reads the chat as it happens and rewrites the answer, or by a model
  that was misled into another command.
- **The machine's administrator**, and somebody who keeps a port busy. A stranger who reaches the encrypted port can do that and nothing else.

## Sign-in cookies on a shared host without HTTPS

A browser keeps cookies by host name, not by port: the sign-in cookie of `http://node.example.org:8000` is also sent to
whatever listens on `http://node.example.org:9000`. On a host where other people can run programs, one of them can
listen on another port, get your browser to request it (following a link there is enough) and use the cookie it
receives to act as you, an administrator's rights included.

- **Put HTTPS in front** of a sign-in server on such a host. The cookie is then marked `Secure` and a plain HTTP port
  never receives it. Set `auth.cookie_secure: true` to refuse sign-in over plain HTTP altogether.
- **Through an SSH tunnel** the browser's host is `localhost`, so the cookie goes to every port on your own computer
  that the browser requests, not to the other users of the server.
- A cookie mounted under a path (`server.url_prefix`) is sent to that path only, on every port.
- **If a cookie may have been seen**, change the password (`annzarro user passwd`): that ends the user's existing
  logins. Signing out clears the cookie of your browser, not a copy of it.

## What users can and cannot do

| A signed-in user can | A signed-in user cannot |
|---|---|
| list and open every dataset under `data_dir` and `allowed_dirs` (a restricted user: only their grants) | open files or list directories outside those trees (admins can, unless `server.arbitrary_paths` is `none` or `local-only`) |
| read every slot of those datasets (X, layers, obs/var, obsm/varm, obsp/varp, uns), one vector or a bounded slice at a time | download a whole matrix: a reply larger than `max_response_elements` is refused with 413, and a pairwise (`obsp`/`varp`) read that would hold more than `max_read_mb` (5% of RAM by default) in server memory is refused with 413 `read_too_large`, admins included |
| save, load, export, duplicate and import panel sets | change or delete another user's panel set (admins can) |
| save and delete panel sets inside a dataset, only if `dataset.panel_sets.write` allows them (off by default) | |
| open remote stores under `remote_allowlist` (a restricted user: only those they are granted) | make the server fetch any other URL |
| | clear the server's dataset cache (admins can) |
| | write to datasets (apart from in-dataset panel sets, if allowed), convert or delete them |
| | run code on the server (admins can add users and change settings in the admin interface) |

Things to know:

- **Panel sets are shared.** Every unrestricted user sees every panel set's name, dataset and layout (a restricted user sees their own and those whose datasets they can read). Do not
  put anything in a panel-set name you would not show the whole server.
- **Panel sets and links name server paths.** They reproduce a view on the same server with an
  unchanged store, not on another installation.
- **Access logs show which datasets are opened** (the `dataset_path` query parameter). The view
  in a share link is in the URL fragment and never reaches the server or its logs.
- **Logs name usernames** of failed and successful sign-ins.
- **The server log file is private.** `server.log_file` is made with mode 0600, readable by the account that runs AnnZarro
  only: read it as that account, or through the service manager's journal.
- **Lockout.** Five wrong passwords from one client address lock that username for that
  address for 15 minutes.

## After changes

- New dataset: add a link in the data directory (plus `allowed_dirs` for its target); no
  restart needed.
- Rewritten elements of a store: **Refresh dataset** (`POST /data/refresh`); for an admin it also clears the cache for that dataset. Where `dataset.refresh` is `off`, restart the service instead. A whole store replaced behind the same link: restart the service ({doc}`lab-server`).
- New or removed user, changed admin rights or dataset access: `annzarro user ...` or the admin interface; no restart needed.
- Configuration change: restart the service, then check `annzarro config show` and the startup
  log (`Remote store policy: ...`, confinement warnings, `SECURITY` lines).
