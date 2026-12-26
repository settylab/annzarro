# Deployment modes

The same software runs in three arrangements (paper figure {doc}`../paper/deployment`).
They differ in where the browser, the server and the data are, and in who can reach the server.
In all three, the browser receives only the vectors on screen and the server reads only the
chunks it needs, so the data never have to be copied to the viewer's machine.

| | Desktop app | Personal server | Lab server |
|---|---|---|---|
| Who uses it | one person | one person | a lab or institute |
| Where the server runs | your laptop | a workstation or HPC node next to the data | an institutional server |
| How you start it | open the app | `annzarro start` | `annzarro serve` (gunicorn with the hosted WSGI factory), as a service or a {doc}`container <containers>` |
| How the browser reaches it | inside the app | SSH tunnel to `127.0.0.1` | HTTPS through a reverse proxy |
| Login | off | off (the server is bound to loopback) | on |
| Which paths can be opened | any on your disk | any the server process can read | only the data directory and `allowed_dirs`; admins any path (unless `server.arbitrary_paths: none` or `local-only`) |
| Remote stores (`s3://`, ...) | not supported (the app ships without the remote readers) | allowed on loopback without login; with login only from `remote_allowlist` | only from `remote_allowlist` |
| Panel sets | yours | yours | shared by all users, with owners |
| Panel sets saved in a dataset (**Save in dataset**) | on | off; `--allow-dataset-writes` turns it on for a run | off; an administrator sets {ref}`dataset.panel_sets.write <policy-dataset-panel-sets-write>` to `admins` or `all` |
| Refresh dataset | yes | yes; `--no-dataset-refresh` turns it off | `dataset.refresh`: `all` (default), `admins` or `off` |
| Admin page | no; a Settings window with a subset of its settings ({ref}`desktop-settings`) | no, unless you turn login on | yes ({doc}`admin`) |
| Set-up page | {doc}`../getting-started/desktop-app` | {doc}`personal-server` | {doc}`lab-server`, {doc}`authentication` |

## Choosing

- **Data on your laptop, only you.** Desktop app, or `annzarro start` if you have Python.
- **Data on a cluster or a big workstation, only you.** Personal server. The stores stay where
  they are; only the vectors you look at cross the SSH connection.
- **Several people should browse the same processed datasets.** Lab server. It is read-only by
  design: it never writes to datasets (except, if enabled, storing panel sets in a dataset; with `dataset.panel_sets.write` off, the default here, nothing is ever written to a dataset) and never runs user code, so giving a colleague access to
  a dataset does not give them write access or let them run anything of their own. The computations the
  panels ask for (scores, groups, counts) are a fixed set, bounded by `limits`. The one thing users write is panel sets.

## What decides "shared"

The server treats itself as *shared* (or *hosted*) when any of these is true:

- login is enabled (`auth.enabled`),
- it is bound to an address other than `127.0.0.1`, `localhost` or `::1`,
- `server.hosted: true` is set, which the WSGI entry point used by `annzarro serve` and gunicorn does by default.

A shared server confines every dataset and directory path to the data directory plus
`server.allowed_dirs`, compresses JSON replies, and applies the stricter remote-store policy.
With `annzarro start`, binding to a network address also turns login on unless you pass `--auth-disabled`
(`annzarro serve` has no such option: it is always shared); doing that
logs a `SECURITY` banner and shows a "No login" badge in the header
({doc}`hosting-checklist`).

```{note}
`annzarro start` trusts no `X-Forwarded-*` headers (`server.proxy_count: 0`). A server behind a
reverse proxy must say so with `proxy_count: 1` (or `ANNZARRO_SERVER_PROXY_COUNT=1`), see
{doc}`lab-server`. Any value above 0 also counts as "shared" for the remote-store policy.
```

(host-names)=
## Names a server without sign-in answers to

A server without sign-in answers only to its own names. This keeps other web sites from using the server through a visitor's
browser. With sign-in on, only the requests of agents are checked ({doc}`hosting-checklist`).

| How people open it | Without a setting |
|---|---|
| `localhost` on any port (also through an SSH tunnel), an IP address, the desktop app, `annzarro export` | works |
| the computer's own name, short or full | works when `server.host` is a network address, with `annzarro serve`, and with `server.hosted: true` |
| another name: a proxy, a JupyterHub, a DNS alias, `/etc/hosts`, the computer a container runs on | refused |

A refused visitor sees a page with the name to add:

```yaml
server:
  allowed_hosts: ["atlas.example.org"]
```

`ANNZARRO_SERVER_ALLOWED_HOSTS=atlas.example.org` does the same. `server.host_check: false` turns the check off. A WSGI module of your own
that builds the configuration for `create_app` itself reads neither the file nor the variables: put `"allowed_hosts"`, `"host_check"`
and, if gunicorn listens on the network, `"host": "0.0.0.0"` into that dictionary. After a move to another computer, list its new name.

Behind a reverse proxy with `server.proxy_count` of 1 or more, the name in `X-Forwarded-Host` and the one in `Host` must both be known. The
proxy must pass the visitor's name (`proxy_set_header Host $host` or `X-Forwarded-Host $host`); otherwise the check sees only its
address. A health probe has to send a known `Host` too, for example `localhost`.
