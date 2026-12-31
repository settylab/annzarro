# The admin interface

A server with login on has an admin page at `/admin`. It changes, while the server runs and
without editing YAML, what an administrator is responsible for: which directories the server
reads from, which panels and external services users get, the texts a public site shows its
visitors, the server's health, a handful of features (Refresh dataset, saving panel sets into datasets, the
paste rules for focusing, the point style new plots start with), and (in the
Users section and its Access panel) who may sign in and which datasets they see. Every change is
written to an audit log. The API behind the page is documented in {ref}`http-admin`.

The page is for people you trust with the server. It never writes the operator's YAML: what it
stores goes into one small directory. Where the two disagree, the rule depends on the setting:

- For a setting of the policy registry (the Settings, Public site and Remote datasets pages), a
  value an admin sets **overrides** the YAML, unless the key is listed in `policy.locked`: then
  only the YAML decides and the page shows the setting read-only with a lock.
- A **restrict** key (panels, outbound hosts, remote datasets) can only be narrowed: the most
  restrictive of the YAML, the admin and the user wins, so an admin never widens what the YAML
  forbids ({ref}`admin-policy`).
- A setting that only the YAML owns, such as a resource limit read when the server starts, is shown
  read-only. An environment variable that names a setting beats both the YAML and the admin.
- Data directories an admin adds are added to the YAML's; the YAML's cannot be removed on the page.

## Setup

1. **Login must be on.** The admin routes exist whether or not login is on; with login off every
   one answers `404` `admin_requires_login`, and the `annzarro` command line is the only way to
   manage users ({doc}`authentication`). There is one exception, and it is not a way to administer a server: the
   {ref}`desktop app <desktop-settings>` runs its own server for one person and shows 73 of the settings in a Settings
   window. That server lets the holder of its per-run token, sent in the header `X-AnnZarro-Token`, use five routes of
   this interface and nothing else ({ref}`http-admin-owner`). It does so only when the desktop app started it
   (`ANNZARRO_ELECTRON_MODE=1` with `ANNZARRO_REQUIRE_TOKEN`), login is off, it is not shared (it listens on loopback, with no
   `server.hosted` and no `proxy_count`) and its users file has an absolute location. A server you run with `annzarro start`,
   `annzarro serve` or a container never does, whatever its configuration.
2. **Make a first admin** with the command line, as the account that runs the server and with
   the same configuration:

   ```bash
   export ANNZARRO_CONFIG=/etc/annzarro/site.yaml
   annzarro user add --username alice --admin
   ```

   Admins can then be made and removed in the browser, and the last admin cannot be removed or
   demoted by mistake.
3. **Tell the server about its proxy.** Behind a reverse proxy that terminates TLS or rewrites
   `Host`, set `server.proxy_count` to the number of proxies (1 for nginx alone) and have the
   proxy send `X-Forwarded-Proto` and `X-Forwarded-Host` ({doc}`lab-server`). Every change in
   the admin interface is refused with `403 csrf_failed` unless the `Origin` header the browser
   sends equals the address the server believes it has, and without `proxy_count` the server
   sees its own `http://127.0.0.1:port`. A server that listens on loopback with login on and
   `proxy_count: 0` logs a warning at start-up that says so, and the refusal names this setting
   in the log.
4. **Open `/admin`** after signing in (`https://your-host/admin`, or under `server.url_prefix`).

The page has eight sections: Users, Data sources, Server health, Panel sets, Shared links, Settings, Public
site and Audit log.

### Where the state lives

All the admin interface stores is in `annzarro_admin/` in the directory of the users file
(`auth.user_file`), created with mode 0700. Back it up with the users file; it is also what tells
two servers apart.

| File | Content |
|---|---|
| `overlay.json` | Data directories an admin added, and the admin layer of the policy ({ref}`admin-policy`). |
| `access.json` | Per-user dataset access and per-user policy overrides. |
| `audit.jsonl`, `audit.head`, `audit.jsonl.1` to `.5` | The audit log ({ref}`admin-audit`). |
| `health/<host>-<pid>.json` | One snapshot per server process, rewritten every 2 seconds, read by Server health and by `/metrics` ({doc}`monitoring`). Ephemeral. |

**Kept gene statistics.** The z-score mean of a cell group on a CSR or dense layer is made against each gene's mean and SD over all
cells, which the server sums once per layer and keeps in `<state dir>/cache/moments/<dataset>/` (or under `server.cache_dir`; never inside a dataset). They are
a cache: delete the folder, or use **Clear cache**, and they are made again on the next request. A file is at most
`limits.moments_cache_mb`, all together at most `limits.moments_cache_total_mb` ({doc}`resource-limits`); the least
recently used goes first. Only one process makes a file at a time (a lock file beside it, kept alive every 5 seconds and
taken over after 60 seconds without a sign, or at once when it names a process of this host that no longer exists), and the others wait for it and show its progress. A build that is stopped
keeps the chunk groups it has done. See {ref}`long-computations-reference`.

Every file is replaced atomically (a temporary file renamed over the old one) and changed under
a lock, so two admins and the command line never overwrite each other. A request waits for the
lock `server.lock_timeout_s` (10 seconds), then answers `503 busy`.

**Several workers.** A gunicorn server has several processes. Each one `stat`s these files at most
once per request and re-reads one that changed, so a change made by any admin, or by the command
line, or by editing a file by hand, reaches every worker on its next request, with no signal and no
restart. This needs the directory to be on a local file system: on NFS the client's attribute
cache (`actimeo`) delays a change by up to its timeout.

### Safeguards on every change

| Rule | Setting | Default |
|---|---|---|
| The admin's password was entered within this many minutes, else `403 reauth_required` and the page asks for the password again. Reading needs no password. | `server.admin_reauth_minutes` (0 = never asked) | 30 |
| At most this many changes per minute per admin and worker (reads get eight times as many), else `429 admin_rate_limited` with `Retry-After`. | `server.admin_rate_per_minute` (at least 1) | 30 |
| The audit log rotates at this size. | `server.admin_audit_max_mb` (0 = never) | 50 |
| Directories an admin may add as data directories lie inside one of these. Empty: adding is off. | `server.admin_data_roots` | `[]` |

Besides the password, every change needs the CSRF token the page carries (`X-AnnZarro-CSRF`), an
`Origin` equal to the server's own and a JSON body. Admin pages are sent with `Cache-Control:
no-store`, `X-Frame-Options: DENY` and a Content-Security-Policy that allows scripts from the
server only. A request from an account that is not an admin is refused with `403 admin_only`
before anything is read, and the refusal is audited (at most 6 per minute and worker, so one
account cannot fill the log).

(admin-users)=
## Users

The Users section lists the accounts with their last request, last sign-in, number of panel sets
and any lockouts. An admin can add a user (with a typed password or a generated one, shown once and
then gone), reset a password, grant or revoke admin, clear a lockout for one address or all, and remove
a user. Resetting a password or removing a user ends that user's logins and their agents (a user who
changes their own password ends their agents too), and a running server sees every change without a
restart.

(admin-user-fields)=
### Fields

| Field | Meaning |
|---|---|
| [**Username**]{#user-field-username} | The name the person signs in with: letters, digits and `. _ @ -`, up to 64 characters. |
| [**Password**]{#user-field-password} | **Generate a password** makes a random one, shown once; **Set a password** takes one you type, at least 10 characters and different from the username. Resetting a password ends the user's other logins. |
| [**Administrator**]{#user-field-admin} | Whether the account may open the admin pages. Off by default. The last administrator and your own account cannot lose the right in the browser. |
| [**Hand the panel sets to**]{#user-field-reassign} | On removal, the user who takes over the removed user's saved panel sets. Default: keep them under the old owner's name, where only an admin can change them. |

- **The last admin stays.** A change that would leave the server without an admin is refused with
  `409 last_admin`, on the web and on the command line alike (`annzarro user remove`, `set-admin
  --no-admin`; `--force` skips this rule only). It is checked on the stored file under its lock, so two
  admins demoting each other at the same moment cannot both succeed.
- **Not yourself.** You cannot remove your own account or revoke your own admin right in the
  browser (`409 self`); ask another admin or use the command line.
- **Panel sets of a removed user.** The removal dialog can pass the user's panel sets to another
  user in the same step (audited as `panel_sets.reassign`). Otherwise they keep the old owner's name and only
  an admin can change them; the Panel sets section reassigns them later.
- **Passwords.** At least 10 characters, different from the username. Everyone changes their own at
  `/account/password` (the header's **Change password**), which asks for the current one and ends their other logins.
  A wrong current password counts toward the same lockout as sign-in.
- **Audit.** `user.add`, `user.remove`, `user.password`, `user.set_admin`, `user.unlock` and
  `account.password`, and the refusals. Command-line changes are recorded too, with `via: cli:<account>`.
  `annzarro admin audit verify` checks the chain ({doc}`../reference/cli`).

(admin-access)=
## Dataset access for external collaborators

By default every signed-in user can open every dataset in the server's data directories. To give
a collaborator only some of them, **restrict** that user and **grant** what they may see:

- a **folder** (`dir`): its whole subtree;
- a **store** (`store`): one dataset;
- a **remote prefix** (`remote`): an `s3://`, `gs://` or `https://` prefix that is inside
  `server.remote_allowlist`.

A restricted user with no grant sees nothing; admins are never restricted. The grants are in
`annzarro_admin/access.json`, next to the per-user policy overrides, and are written under the same
lock as the other admin files, so every worker follows a grant or a revocation on its next request. The
command line manages them as well (`annzarro user access carol --restrict --grant /srv/atlases/pbmc`,
{doc}`authentication`) and both are audited.

### The Access panel

In the Users section, **Access** on a user's row opens their panel above the table. The table's
**Access** column says `all`, or `restricted: 2 grants` (with `(1 inactive)` when a grant does not
apply), `unknown` while `access.json` cannot be read, and a red **reads nothing** badge for a
restricted user with no active grant; a blue badge counts the user's own settings.

- [**Restricted to these datasets**]{#access-field-restricted} is a checkbox. Restricting a user who has an active grant takes one
  click. Anything that could cut someone off or open everything asks first, in a box with a second
  button: restricting a user without an active grant says "*carol* has no active grant, so *carol* will lose
  access to everything now, until you add a grant." (**Restrict now**), and un-restricting says "*carol* will be able to read
  every dataset in the data directories." (**Allow everything**). **Cancel** leaves it as it was.
  Un-restricting keeps the grants, so restricting again brings them back.
- [**Grant**]{#access-field-grant} adds a grant in one of four modes: *this folder* (the whole subtree), *every store in this
  folder* (one store grant for each, for a folder of links), *one store*, or *remote prefix*. Type the path, or
  **Browse data directories** (the directories the server reads from, folder by folder). The grants table
  lists each grant with an *inactive* line with the reason (outside every data
  directory, remote stores off, outside the remote allowlist, not a valid URL) when it does not apply, and a **Revoke** button.
- **Effective** says how many grants are active and how many stores they add up to
  ("at least 5,000 stores" when the count stopped at its limit), and lists the stores a page at a time (**Show more**).
- [**Check a path**]{#access-field-check} asks the server whether this user can read a path or URL and why: covered by
  which grant, covered only by an inactive one, outside every data directory, or no grant at all.
- **Settings for the user** are the per-user overrides of the settings ({ref}`admin-policy`) for that user.
- An admin is never restricted. If a user who was restricted is made an admin, the panel says
  "Administrators read every dataset the server serves. They cannot be restricted. Stored as restricted: that
  applies again if their admin right is revoked."

The **Data sources** table of local directories has a **Granted to** column: the restricted users with an active grant in or
below that directory (`-` for none). It is the quick check that a directory an admin is about to remove or
re-point is not what a collaborator depends on.

While `access.json` cannot be read, the Users table says `unknown` for everyone and the panel refuses
changes (`503 store_unreadable`) instead of overwriting the file.

What a restricted user sees, and how the check works:

- **Not there, not allowed: the same answer.** A dataset, folder or search outside the grants
  answers exactly as a store that does not exist (`404 not_found`), also outside every data
  directory, and no reply names the data directory or the folders above a grant. The dataset
  browser (its root is the list of their grants), its search and panel-set lists show the
  grants and nothing else ({ref}`http-restricted`).
- **Real paths.** A grant is matched on real paths: a symbolic link inside a granted folder that
  leads out of it is not covered (grant the target store, or use `--grant-stores-in` for a folder of
  links), `/data/a` does not cover `/data/ab`, and a grant is active only while its real path is inside a data
  directory (a removed directory or a re-pointed link switches it off; `--show` says which are active).
- **Case and Unicode spellings.** On a case-insensitive or normalising volume (the default
  macOS file system, APFS), `/Data/A.zarr` and `/data/a.zarr` are the same directory to the
  operating system. A variant of a granted path in another case or Unicode form is allowed when
  it names the same file on disk (the server checks it with `samefile`, and matches nothing by
  folding strings). A variant of anything that is not granted is refused, and so is a variant that is a
  different directory, as on a case-sensitive volume (Linux), where names that differ in case are different
  directories.
- **Open tabs.** A link or panel set naming a dataset outside the grants opens the layout with a
  "Dataset not available" notice. Where it names the dataset by a short name (`pub/d.zarr`), the notice says that it is not available
  to them, or no longer exists *under this name*: another grant can make a name longer, so the dataset may be in the list under its longer name. A grant revoked while a dataset is open turns the next read into the dataset browser, with a banner saying
  the dataset is not available; what the browser already holds cannot be recalled.
- **Panel sets.** A set a restricted user saves keeps a dataset of the data directory by its path from
  there, which every reader opens it by, so the set names the folders above their grant (`team/pub/d.zarr`
  where their list says `pub/d.zarr`). A dataset of another directory keeps the name they were shown, by
  which other users may not find it. A path another user typed into a set's text is shortened for them only
  where it is written in full.
- **Fail closed.** If `access.json` cannot be read, the server cannot tell who is restricted, so every
  non-admin gets `503 access_unavailable` on the data routes, and their policy falls back to the most
  restrictive values, until an admin repairs or removes the file. Admins keep working, and the
  Settings page shows a red banner naming the file.
- **Audit.** Grants, restrictions and revocations are audited; command-line changes with
  `via: cli:<account>`.

(admin-data-roots)=
## Data sources

The section has two parts: the local data directories the server reads from, and the **Remote
datasets** card, which says whether it may also read stores from URLs.

### Local data directories

By default the server reads from `server.data_dir` and `server.allowed_dirs`, set in the YAML.
Write both as full paths without links (`/srv/annzarro/data`, not `data`, `../data` or `~/data`): on a
server with login a relative data directory serves no dataset, and restricted users are shown names that
open only where the directories are written in full.
With [`server.admin_data_roots`]{#data-field-parents} (the **allowed parents**, default none) an
admin can [add more in the browser]{#data-field-add-directory}: the section lists the
directories the server reads from (where each comes from, whether it is active, how many stores
it holds), and **Add** browses below the allowed parents and adds one.

```yaml
server:
  admin_data_roots:
    - /srv/atlases        # an admin may add /srv/atlases/lab2, not /home/someone
```

A directory counts only while its real path (after `..` and symbolic links) lies inside a parent,
and this is checked again on every request. So a link swapped in later, or a parent dropped from
the YAML, switches the directory off at once and the datasets in it answer `403`. The section
shows it as inactive, with the reason. Adding is refused for a path that is not absolute,
outside every parent, not a directory, already readable, an allowed parent itself, one that
holds the server's own state (the users file's directory, the admin state, the saved panel
sets), or one inside a folder that only AnnZarro writes. At most 100 directories can be added. Removing one takes it away from the dataset browser
and from reads at once, and the answer says how many saved panel sets name a dataset in it.
Directories from the YAML cannot be removed here.

Keep the parents writable by trusted accounts only: whoever can write there can swap a directory
for a link between the check and the read.

(policy-follow-symlinks-outside)=

By default the server follows links (symlinks) in the data directories, inside stores too, wherever
they point, because datasets are often provided as links. The server reads with its own account's
permissions, so anyone who can write into a data directory can make it read any file that account can
read. The exception, with this setting on or off, is AnnZarro's own: nothing in its state, cache or
configuration folders, nor its users file or log, is ever read as dataset content; a link that leads
there is refused. A data directory that lies inside one of those folders is served as data, and in one that is such a folder the
datasets are. The
section says so in a notice while this is on. Run the server under an account with the
least permissions it needs, or set `server.follow_symlinks_outside: false` and restart: every local
read for a dataset must then resolve inside `data_dir`, `allowed_dirs` or an added directory, and a
dataset that is itself a link to somewhere outside them is refused as well
({doc}`authentication`).

(admin-remote-datasets)=
### Remote datasets

Opening an `s3://`, `gs://`, `gcs://` or `http(s)://` store makes the server fetch a URL a user
chose, so the server decides whether to do that at all ({doc}`authentication`). The **Remote
datasets** card of the Data sources section sets it for everyone, without a restart, in every
worker. It is a setting of its own: the Gene Set Analysis switch on the Settings page
(`outbound.allow_external`) does not affect it.

| State | Meaning |
|---|---|
| **Off** | The server opens no remote dataset; a remote URL is refused with `403`. |
| **Only these locations** | The server opens remote datasets whose URL starts with one of the listed locations. |
| **Any location** | The server opens any remote URL a user gives it, including addresses on its internal network (cloud metadata services, other machines behind the firewall). The card shows a warning while this is chosen. |

A location is a URL prefix with one of the schemes `s3`, `gs`, `gcs`, `http` or `https`. It is
checked when it is added and again by the server: no credentials in the URL, no query string or
fragment, no `.` or `..` segment. It is stored normalised (lower-case scheme and host, ending in
`/`, so `S3://Lab/atlases` is kept as `s3://lab/atlases/`), and a location matches whole path
segments only: `s3://lab/atlases/` allows `s3://lab/atlases/mouse.zarr`, not `s3://lab/atlases-old/`.
Duplicates are removed. HTTP redirects are not followed while a list is in force.

Without an admin value the default applies: **off** on a shared server (login on, a network
address or a proxy) and **any location** on a single-user local one. The key is
[`feature.remote_stores`]{#policy-feature-remote-stores}, a restrict key like the others ({ref}`admin-policy`):

- `server.remote_stores` and `server.remote_allowlist` in the YAML, or the environment variables
  `ANNZARRO_REMOTE_STORES` and `ANNZARRO_REMOTE_ALLOWLIST` (which beat the YAML in both
  directions), are the operator's decision and the **upper limit**. `deny` leaves nothing to
  change: the card is shown locked, with the reason. `allow` leaves all three states open. A
  `remote_allowlist` leaves **Off** and a narrower list; locations outside it, and **Any
  location**, are refused with `409 config_ceiling`. The shipped `remote_stores: auto` with no
  allowlist is not a decision, so an admin may widen it.
- `policy.locked: [feature.remote_stores]` takes the card away from the admins altogether.
- The card shows the effective state and where it comes from: default, configuration file,
  environment or administrator. **Reset to the default** removes the admin value.
- Credentials for private buckets (`remote_credentials`) are configuration only and are not shown.
- A restricted user's access does not widen: they still open only the remote prefixes they were
  granted, and a grant is inactive while remote datasets are off or outside the list
  ({ref}`admin-access`).

Every change is audited as `policy.update` with the old and new value and the locations added and
removed; a URL with credentials in a refused request is logged with them hidden. Changing it needs
the same password confirmation as other admin changes. A page that is already open picks the change up at its next load.

## Settings

The Settings section is generated from the **policy registry**: one list of keys, each with a
type, a default and a description, grouped by area (panels, outbound, data, limits, features, site and plot display).
A number is saved when you leave its field or press Enter. If a change is refused, a message names the setting and says why.

Every setting on the admin pages, here and in the other sections, has an info mark and a **Guide**
link. Hover over the mark, or tab to it, for what the setting does, its default and what it
affects (Escape closes the tip); Guide opens the part of these docs that explains it.

(admin-policy)=
### The layers

A setting has a value in up to four places, highest first:

| Layer | Set by | Stored in |
|---|---|---|
| user | an admin, for one user (keys that allow it) | `access.json` |
| overlay (the "admin" badge) | an admin, for everyone | `overlay.json` |
| config | the operator | the YAML, an environment variable, `--config` |
| default | the code | |

Most keys take the highest layer that sets them. A **restrict** key is one that widens what a
user can do or what leaves the server: a panel, an external service, a feature. It takes the most
restrictive value of user, overlay and config, so an admin can narrow what the operator allowed
and can never widen it. (A default is not a decision of the operator: an admin can switch on a
service that is off by default.) The Settings page shows where each value comes from, what it
would be if the admin value were removed (**reset**), and refuses a change the operator's file
forbids with `409 config_ceiling`.

The operator can take keys out of the admins' hands. Keys in `policy.locked` ignore the overlay
and the per-user overrides, and show a lock:

```yaml
policy:
  locked: [outbound.allow_external, panel.gene-set.services]
```

(admin-limits)=
#### Limits

The **Limits** area lists every limit under four headings: **When to ask and refuse** (the seconds a
computation may be estimated to take before it asks first, and before it is refused), **Groupings,
matrices and grids**, **Drawn and exported in the browser**, and **Server resources** (the `server.*`
limits of {doc}`resource-limits`). Every cost limit and every server limit read per request can be
changed here without a restart; the server applies it at the next request, every worker
alike, and an open page at its next request to the server. A limit that is not at its default says its default under the value.
A limit set in the YAML (`limits:`, {ref}`config-limits`) is a ceiling (for `refresh_min_interval_large_s`, where a higher value is stricter, a floor: the page refuses a lower one): the page refuses a higher
value with `409 config_ceiling`. The time tiers keep their order (ask first ≤ refuse):
a change that breaks it is refused on its row, naming the other limit, with `400 out_of_order`, and
nothing is stored. **Reset all** clears every limit set here in one change; each returns to the
YAML's value or its default.

The limits read when the server starts (the memory ledger, the read and subset budgets with their
waits and shares, gunicorn's request bounds) are listed read-only with their effective values;
change them in the YAML and restart. So is the longest name-search pattern
(`name_search_max_regex_chars`), a bound on what a search parses rather than a cost: only the YAML
sets it. Names in a stored layer that this version does not declare are kept, listed as
unknown and can be removed one by one; a stored value the registry cannot use (wrong type, a layer
its scope does not allow) is ignored, flagged and kept, never deleted by an unrelated write. If a
stored file does not parse, the page shows a red banner and refuses writes with `503
store_unreadable` until it is repaired.

### Panels

`panel.<type>.enabled` exists for every panel type, on by default. The `<type>` part is the id
that `ui.enabled_panel_types` takes (`cell-plot`, `gene-plot`, `cell-table`, `gene-table`, `gene-set`,
`gene-signature`, `cell-grouping`, `cell-gene`, `cell-count`):

| Key | Panel |
|---|---|
| [`panel.cell-plot.enabled`]{#policy-panel-cell-plot-enabled} | Cell Plot |
| [`panel.gene-plot.enabled`]{#policy-panel-gene-plot-enabled} | Gene Plot |
| [`panel.cell-table.enabled`]{#policy-panel-cell-table-enabled} | Cell Table |
| [`panel.gene-table.enabled`]{#policy-panel-gene-table-enabled} | Gene Table |
| [`panel.gene-set.enabled`]{#policy-panel-gene-set-enabled} | Gene Set Analysis |
| [`panel.gene-signature.enabled`]{#policy-panel-gene-signature-enabled} | Gene Signature |
| [`panel.cell-grouping.enabled`]{#policy-panel-cell-grouping-enabled} | Cell Grouping |
| [`panel.cell-gene.enabled`]{#policy-panel-cell-gene-enabled} | Cell-Gene Plot |
| [`panel.cell-count.enabled`]{#policy-panel-cell-count-enabled} | Cell Count Plot |

**`ui.enabled_panel_types` sets the default of these keys.** When the server's own configuration lists
panel types there ({doc}`../reference/configuration`), every type it leaves out starts switched off, exactly as
if its key were off: it is not offered in "Create new panel", on the Distribution buttons or in any
"Make a ..." action, and a panel set or link that holds one opens the placeholder below. A key set on the
Settings page for a type (or for a user) decides instead of the list, so listing a type is the default and
the key is the override. Without a list of your own every type is on. The configuration file cannot set
these keys, only the list and the Settings page can.

A disabled type is missing from the panel menu. A saved panel set or
`#view=` link that holds one opens with a placeholder, "Disabled by the administrator", and keeps
the panel's saved JSON, so saving the layout again loses nothing and enabling the panel restores
it.

(admin-plot-display)=
### Plot display

The **Plot display** group of the Settings page holds the point style a new plot starts with, under two headings: **Crowded plots**
and **Small plots**. All four keys are server settings: an admin sets them for everyone, there is no per-user value, and a change
needs no restart (open pages read it again). A size or an opacity a user sets on a plot, or that a link names, is never changed by
them.

Under **Crowded plots**, [`ui.defaults.auto_opacity_level`]{#policy-ui-defaults-auto-opacity-level} (**Opacity level**, default 0.2,
from 0.02 to 2) sets how opaque the automatic opacity draws crowded plots. The automatic opacity is chosen so that the densest parts
of a plot, where about ten times the average number of points overlap, show about 86% of full colour; the level is that target.
Doubling it about doubles the opacity of a dense plot, and a small plot reaches the cap sooner. Above 2 nothing under a million points
is translucent. The Settings page refuses a level outside the range.

[`ui.defaults.auto_size_scale`]{#policy-ui-defaults-auto-size-scale} (**Point size scale**, default 1, from 0.25 to 4) multiplies the
automatic size curve of crowded plots: `size = point_size * min(1, scale * curve)`. A scale above 1 draws larger points, never above
`point_size`, and plots with few points keep the default size. As the automatic opacity reads the size drawn, larger points are drawn
fainter: the amount of ink stays the same.

Under **Small plots**, [`ui.defaults.point_size`]{#policy-ui-defaults-point-size} (**Point size**, default 5, from 0.4 to 20) and
[`ui.defaults.point_opacity`]{#policy-ui-defaults-point-opacity} (**Point opacity**, default 1, from 0.002 to 1) are the size and
opacity of a plot of up to about 1,000 points. A plot of more points shrinks its automatic size from the first and never goes above
either: the opacity is a cap. The file's names are the four keys above; a value outside the range is refused by the Settings page
and, in the file, at start.

(admin-text-search)=
### Searching descriptions

[`datasets.text-search.enabled`]{#policy-datasets-text-search-enabled} is on by default. It governs the
search over the attribution, the READMEs and the field names (columns, layers, embeddings and `uns` paths: {doc}`../user-guide/search`) of the datasets (`GET /api/v1/datasets/text-search`: {doc}`../reference/http-api`). Off for a user, the route answers
`403 disabled_by_policy` to them; off in the config file (`server.text_index_enabled: false`) or for
everyone, no crawl runs either. It is a restrict key like the others: the narrowest value of config, admin
and user applies.

The server reads the attribution, the first 64 KB of the README and the names of the fields of every local store it can list, one crawl at a
time for the whole server, into a gzipped index in the cache directory (`server.cache_dir`, shared by all
workers). It needs no setup: each server process runs a keeper that starts the first crawl a few seconds after it
starts (15 s), continues a crawl that stopped partway, and reads the datasets again for changes once the index is older than
`server.text_index_ttl_s` (30 minutes). A search never starts a crawl. A dataset with neither a README nor an
attribution has only its names read, from its consolidated listing (a metadata read, without checking the listing against the files, so a store whose files were
edited without rewriting the listing keeps its old names until it is consolidated again); a dataset that has not changed costs a few `stat` calls on every later round. The names are capped at 500 per kind and 16 KB for a dataset, and the index says which datasets were cut. The index version rose with field names, so the first crawl after an upgrade reads every dataset once more, and the dataset browser says field names are still being indexed meanwhile. Remote datasets are
not indexed. A search shows a user only the stores they can open, and a restricted user is told the path of what they
may open (as in their listings), nothing above a grant, and not how many stores the server holds. **Clear cache**
marks the index stale, so the keeper refreshes it on its next round; it does not delete it. Each crawl logs a line at INFO
when it starts and one when it ends, with its counts. The limits are in {doc}`resource-limits`.

The **Description search** block on the Server health section ({ref}`admin-health`) shows the state and has **Rebuild now**.

(admin-paste-focus)=
### Paste to focus

Pressing Ctrl+V or Cmd+V on the page, outside a text box and a dialog, reads the clipboard text and, if a rule
recognises it, sets the focused cell or gene ({ref}`paste-to-focus`). The page reads the text from the browser's
`paste` event, so it needs no clipboard permission and works over plain http. Two settings, on the **Settings**
page under Features:

* [`ui.paste_focus.enabled`]{#policy-ui-paste-focus-enabled}, on by default.
* [`ui.paste_focus.rules`]{#policy-ui-paste-focus-rules}, the rules, tried in order. The first rule whose
  pattern matches and names a cell or a gene wins. The default is one rule that takes the first line of the trimmed text, when it is a
  single word, as a name and tries it as a cell, then as a gene; further lines are ignored, so the hover label copied with **C** works. Remove it to stop plain names from being recognised.

A rule has three fields:

| Field | Meaning |
|---|---|
| `pattern` | A regular expression in JavaScript's flavour with the named groups `(?<cell>...)`, `(?<gene>...)` and optionally `(?<dataset>...)`. At least one of `cell` and `gene` is required. With both, the cell is tried first, then the gene. At most 500 characters. |
| `dataset_match` | How the `dataset` group is compared with the names of the stores, without folder and extension: `prefix` (the default), `exact` or `contains`. |
| `enabled` | `true` (the default); `false` keeps the rule in the list without using it. |

A list holds at most 20 rules. The pasted text is trimmed first, and text over 4,096 characters is ignored.

The `dataset` group works like this. If it refers to the open dataset, the cell or gene is focused. If it refers
to exactly one other dataset in the listing, a notice asks "... is in `<store>`. Open it?" and opens the dataset on
**Open**, then focuses the cell. If it refers to several, the notice lists up to five and the user picks one. If it
refers to none, the group is ignored and the open dataset is tried. A paste never changes the dataset on its own.
When a rule matched but the cell or gene is not in the dataset, the user sees a notice saying so; text that no rule
matches is ignored silently.

For a row copied from another platform, such as

```text
BL_1697	5127.7	7483.4	hdfihbcc-1	Endothelial	LSEC	LSEC	onboard
```

whose first field starts the name of the store (`BL_1697_spatial_annzarro.zarr`) and whose fourth field is the cell:

```yaml
ui:
  paste_focus:
    enabled: true
    rules:
      - pattern: '^(?<dataset>[^\t]+)\t[^\t]*\t[^\t]*\t(?<cell>[^\t]+)'
        dataset_match: prefix
```

The **Settings** page edits the list: add, remove and reorder rules, set the pattern and the match mode, and
paste a sample into the **Test** box to see which rule takes it and what it extracts (the box runs on the form, saved
or not). A pattern is checked when saved: it must compile as a JavaScript regular expression (lookbehind needs a
fixed width, and syntax JavaScript lacks, such as `(?i)`, atomic groups and possessive quantifiers, is refused),
name `cell` or `gene`, and be at most 500 characters.

The patterns run in each user's browser, on at most 4,096 characters. A pattern that backtracks badly (nested
quantifiers such as `(a+)+$`) slows only the page of the user who pastes, never the server; keep patterns anchored
and simple. The desktop app has no admin page: set `ui.paste_focus` in its configuration file
({doc}`../reference/configuration`), as above.

### Saving panel sets into datasets

A panel set can be saved inside the dataset itself, in `uns/annzarro/panel_sets`, so it travels with the data and its
default set is offered when the dataset opens. This is the one thing AnnZarro writes into a dataset, so it is off unless
it is turned on:

```{warning}
Turning `dataset.panel_sets.write` on (`all` or `admins`) lets those users (every user, or only administrators)
**write into your datasets**, with the file permissions of the service account: the account
then needs write permission on the stores, which the rest of this guide keeps read-only. A save
changes the stored file (an .h5ad is rewritten by a locked, flushed update or a swapped copy; a zarr store
gets a swapped directory), a crash while a user saves can leave an .h5ad marked "open for writing"
(`annzarro store repair --clear-write-flag`), and a copy of the data (backups, a mirror) does not see
the new sets until it is synced. Prefer `admins`, which needs login, on a shared server; with `off` nothing
is ever written to a dataset. The desktop app has it on for its own user. A read-only mount stays the safest
setting and makes the key moot. Each save and delete is written to the audit log with the user, the dataset
and the set's name.
```

(policy-dataset-panel-sets-write)=
`dataset.panel_sets.write`: `off`, `admins` or `all`. On in the desktop app, off
everywhere else. `annzarro start` and `annzarro serve` without login turn it on with `server.dataset_panel_sets.write: all`
or `--allow-dataset-writes` (a warning is printed at start); with login, an admin sets it here or in the YAML. `admins`
needs login. Where it is off, users can neither save nor confirm a save on storage without file locking.

(policy-dataset-panel-sets-offer-default)=
`dataset.panel_sets.offer_default`: whether a dataset's default panel set
is offered when it opens (`ui.defaults.offer_default_panel_set`), on by default.

(admin-dataset-refresh)=
### Turning Refresh dataset off

A Refresh walks a dataset's files and makes every user's next read of it start from disk. On a shared site you may
not want every user to be able to do that.

- [`dataset.refresh`]{#policy-dataset-refresh}: `all` (the default), `admins` or `off` (`server.dataset_refresh`).
  `off` hides the **Refresh dataset** button for everyone, administrators included, and the request is refused;
  `admins` shows it to administrators only and needs login.
- The configuration file is a ceiling: the Settings page can narrow it and never widen it.
- Without login there is no admin page: set `server.dataset_refresh` in the configuration file, or start with
  `--no-dataset-refresh`. The desktop app reads it from its configuration file only, and it cannot change while the
  app runs.
- A refresh is rate limited per dataset: once per `server.refresh_min_interval_s` (10 s). For a user who is not an
  admin on a shared server, a dataset of more than `limits.refresh_large_cells` (10,000,000 cells) is refreshed at most once
  per `limits.refresh_min_interval_large_s` (60 s); a refresh inside the interval is scheduled for its end, not refused
  ({doc}`resource-limits`). An admin keeps the 10 s.
- The refusal's reason is `refresh_off` or `refresh_admins_only`. The cache reset (`POST /cache/reset`) is not
  affected: it stays admin-only on a hosted server.

AnnZarro keeps noticing changes by itself under every setting. A rewrite that moves a group's or a file's
modification time (an anndata element written again, a changed root metadata file, any write to an .h5ad file) is
served on the next request, the gene statistics checks catch overwritten expression chunks where a statistics file
exists, and a restart reads every dataset again. What nothing detects, whatever the setting, and where the remedy with
`all` is the button and with `off` a restart or an admin's cache reset:

1. Zarr chunk files overwritten in place outside X and layers, and in X and layers where no statistics file exists
   or no request reads it.
2. A change below the first level that moves no top-level modification time (a new key in `uns/a/b`, an array's own
   metadata file rewritten).
3. An element added or retyped without re-consolidating the metadata.
4. Remote stores (`s3://`, `gs://`, `http(s)://`): there is no fingerprint at all.
5. File systems whose modification times are wrong or coarse.

(admin-agent-connections)=
### Agent connections

[`agent.connections`]{#policy-agent-connections}: `false` (the default) or `true`, set as `agent.connections` in the
configuration file, or for one run with `annzarro start --agents`. Off, the server has no agent address (no route is registered,
so there is nothing to refuse), the page carries no Agents button, lock icon or agent script, and nothing is written for agents in
the state directory. The file is read when the server starts, so a change there needs a restart. Leave it off on a public site.

**No agents**, a switch in **Admin ▸ Settings**, turns agents off while AnnZarro runs, and on again. It needs login and an administrator. The
file goes before it: where the file does not say `true`, the switch cannot turn agents on, and the page says so. While it is off:

- It holds at once and for everybody: agents and the helper get the answer of an address that does not exist, also for a call that was under
  way, and connections to the encrypted port are ended. The port stays reserved until a restart; nobody is answered on it.
- Open pages lose the Agents button and the panel, at the latest after half a minute, and tell a user who had agents why.
- What waited ends: proposals, drawings, guides and requests that wait for their agent.
- What users allowed is kept and runs out as usual. You still see every user's agents under **Users**, and can revoke them.

When you turn agents on again, every agent is paused, and its user goes on with **Resume all agents**. Nobody has to connect anew. The change
is in the audit log, as every setting is.

On, an agent can do something only for a user who has allowed it in AnnZarro. The server checks who that user is in one of four
ways, and the address a request comes from never counts, loopback included:

- **Login on:** the signed-in user, with the same forgery check as every other change.
- **Login off:** the *owner*: a page unlocked with a one-time key. `annzarro start --agents` opens the browser at an address that
  carries the key (in the fragment, which no log sees); later, `annzarro agent unlock` on the machine where AnnZarro runs, as the user
  who started it, prints a new one to paste into the page. The proof that the requester is that operating-system user is a per-run
  secret in `<state_dir>/run/`, a folder only that user may read: AnnZarro makes it with mode 0700 and closes it again when it is the
  user's and open. The state directory itself must belong to that user and not be writable by group or others (0755 is fine), and
  AnnZarro never changes its mode. Otherwise agent features stay **off**: the start says why, and the Agents button shows the reason
  and the command that fixes it (to an administrator, or to a page opened on the same machine). An unlocked page stays unlocked for 7 days at most, and 24 hours unused
  ({ref}`agent.owner_max_age_h <policy-agent-owner-max-age-h>`, {ref}`agent.owner_idle_h <policy-agent-owner-idle-h>`).
- **Login off, and `agent.visitors` on:** also every visitor. A visitor is one browser: it gets a secret of its own when the person
  chooses **Go on as a visitor**, and keeps it. Over plain HTTP others on the network can read that secret
  and then act as that visitor: see their agents, remove them and allow others in their name. A visitor cannot unlock or lock a page and cannot make a new key. The setting is off by default.
- **The desktop app:** its own window.

**The encrypted port.** AnnZarro opens a second port for agents, beside the page's. The start prints it:

```text
Agents connect to https://127.0.0.1:8001  key AZS1-...
```

The line names the loopback address where there is one; AnnZarro listens on every address the page has. Agents learn the port from
the prompt, so nobody types it. Four things to do:

- **Set `agent.port`** on a server that stays. Without it AnnZarro takes the port it used last, or the next free one after the page's, and a
  firewall rule or a published container port needs one that does not change.
- **Open that port** for the computers agents run on. It carries TLS that ends in AnnZarro: do not put it behind the web proxy; where a
  proxy host stands in front, forward the port as plain TCP, with the same number, since agents use the host of the page's address. An agent that cannot
  reach it uses the page's port, signed but, over plain HTTP, readable ({ref}`what each way leaves readable <checklist-agent-ways>`).
- **Back up `<state_dir>/agent-identity/`.** It is how agents recognise this AnnZarro. Keep the copy as private as a password: whoever has it can
  pose as this server to its agents. `annzarro agent new-key --now` replaces the key when a copy got lost; with login only an administrator can do it from the browser
  ({ref}`AnnZarro's key <agents-new-key>`).
- **Keep the state directory on a local disk** if many agents use the page's port. Each signed call writes a line there. On a network disk (NFS) that made a
  call about 21 ms longer in our test, which limits all such agents together to about 70 calls a second (calculated). The encrypted port does not pay this.

(agents-new-key)=
#### AnnZarro's key

Agents know AnnZarro by its key, which lies in the state directory's `agent-identity/` folder. `annzarro agent fingerprint` prints
how agents recognise it, as the start does. Two commands change it, both on the machine where AnnZarro runs and without a restart:

- `annzarro agent new-key` announces a new key that takes over in {limit}`identity.ANNOUNCED_S|/86400` days. An agent that connects in that time learns it by itself, and
  no agent has to be connected again.
- `annzarro agent new-key --now` is for when somebody may have copied AnnZarro's files. The new key holds at once, every agent has to
  be connected again, a pairing code made before it no longer works, and open pages lock. Where it stops in the middle, run it again: it
  is completed then.

It also ends every agent when no page answers, whether AnnZarro runs or is stopped. Give it the `--state-dir` or `--config` that AnnZarro was
started with: else it means another folder, and the agents read on. If it says that another program holds AnnZarro's files, nothing has
ended: stop AnnZarro, then give this command again; start AnnZarro only after it has said how many it ended. Stopping AnnZarro alone is no
**Revoke**: an agent that is allowed reads on after the next start.

Make a new backup of the folder after either. An older one that is put back while AnnZarro runs is refused, and agents stay off until you
restore the newer folder or run `annzarro agent new-key --now`; a restart takes the key that is there, so an older one brings the old key
back then. Where the folder is lost, AnnZarro makes no new key by itself while agents were allowed with the old one: restore the folder, or
run `annzarro agent new-key --now`.

**Putting a backup of the state directory back.** Stop AnnZarro first, put the files back, start it, then have every user press **Revoke all agents** (or
run `annzarro agent new-key --now`, which ends all agents of everybody). The files say who was allowed when the copy was made: an agent that was revoked since would
be allowed again, and on a running AnnZarro without sign-in a page that was locked since would be open again.

**A file that cannot be read.** Where `agents.json` or another file of the agents in the state directory is damaged, for example by a full disk, or was put back by another user so that AnnZarro may not read it, AnnZarro runs and no agent works.
The log and, for an administrator or on the computer where AnnZarro runs, the **Agents** button say which file it is. AnnZarro leaves it as it is. Put back a copy
that is whole and readable for the user AnnZarro runs as, or move it away; after a start with such a file, restart AnnZarro.

#### Codes, shared machines and settings

**One-time codes.** A program without the `annzarro` program connects with a one-time code and then has a session or a token
({ref}`how <agents-one-time-code>`). AnnZarro gives and takes these on a hosted site over HTTPS only, and refuses them everywhere else.

A server without login can be opened by every user of the machine it runs on, with or without a tunnel (a tunnel protects the way to
the machine, not the port on it). On a shared machine use login. The Agents panel says so while login is off.

The settings below are read at start: a change needs a restart.

| Key | Meaning |
|---|---|
| [`agent.images`]{#policy-agent-images} | `on`, `ask` or `off` (default `on`): the most a user may give an agent in the way of drawings of a dataset; every dataset starts at `ask` (each drawing shows a card). `ask` removes "always"; `off` sends none. |
| [`agent.values`]{#policy-agent-values} | `true` or `false`: whether a user may let an agent receive Values (exact coordinates and the numbers of plots): SVG drawings and the numbers of the plot specification. Not set, it is on without sign-in; with sign-in it is on only where AnnZarro can tell that one person alone reaches it ({ref}`the signs <agent-values-default>`). Every grant's tick for a dataset starts off, so nothing is given until the user ticks it. It holds for drawings and proposals already made: each answer follows the tick as it is then, and without Values an agent is told a stored panel set's cell names and texts only as placeholders. |
| [`agent.every_dataset`]{#policy-agent-every-dataset} | `true` or `false`: whether a user may let an agent read every dataset the user can open, for 7 days at a time, in place of naming them. Not set, it is on and off as `agent.values` is. AnnZarro asks at each call whether the user may open the dataset, and Values are never part of it. For an administrator it reaches the datasets of all users. `false` ends it at the next call for agents that have it. Visitors never have it. |
| [`agent.max_level`]{#policy-agent-max-level} | `ask`, `add` or `change`: the most a user may let an agent do without asking ({ref}`agents-levels`). Default `ask` with sign-in, `change` without. A change of the setting needs a restart, which also ends every level. |
| [`agent.guides`]{#policy-agent-guides} | `true` or `false` (default `false`): whether an agent may offer to show a user where to press ({ref}`agents-guides`). The user starts or declines each guide and presses everything. |
| [`agent.owner_max_age_h`]{#policy-agent-owner-max-age-h} | Without sign-in: hours after an unlock at which a page is locked again, used or not. A whole number from 1 to 2160; default 168 (7 days). A value outside stops the start. |
| [`agent.owner_idle_h`]{#policy-agent-owner-idle-h} | Without sign-in: hours without a request from the page after which it is locked again. A whole number from 1 to 720, not above `agent.owner_max_age_h`; default 24. A value outside, or above the other, stops the start, so lowering `owner_max_age_h` under 24 means lowering this too. |
| [`agent.renders_per_hour`]{#policy-agent-renders-per-hour} | Drawing requests per agent and hour (default 20; plots three times as many). |
| [`agent.render_plot_s`]{#policy-agent-render-plot-s} | Seconds per plot (default 120; five times as long per request). |
| [`agent.render_max_mb`]{#policy-agent-render-max-mb} | Largest image per plot in MB (default 8; four times per request). |
| [`agent.render_keep_min`]{#policy-agent-render-keep-min} | Minutes drawings are kept (default 30). |
| [`agent.public_url`]{#policy-agent-public-url} | The address agents should use, when it differs from the browser's. Its host is also accepted as the server's own name. Agent requests are accepted for any IP address, a loopback name, the configured host, the machine's own name and fully qualified name, this host and the names of `server.allowed_hosts`; with `server.proxy_count` above 0 the host the proxy forwarded is compared with that same list. Any other name is refused as `unknown_host`. Set it when a proxy serves AnnZarro under a name that is not the machine's own. |
| [`agent.reach_note`]{#policy-agent-reach-note} | One line for the text a user hands to an agent. |
| [`agent.entrance`]{#policy-agent-entrance} | `true` or `false` (default `true`): whether `annzarro start` and `annzarro serve` open an address of its own for agents beside the page, with TLS 1.3 and AnnZarro's own key. The start prints the address and the key's fingerprint; `annzarro agent fingerprint` prints it again. `false`: no such address; the key is made all the same. Without sign-in, `annzarro agent unlock` does not work then, and only the browser tab that `annzarro start` opens is unlocked. A wrong value leaves agents off. |
| [`agent.plain_http`]{#policy-agent-plain-http} | `true` or `false` (default `true`): whether agents that cannot reach that address may use the page's own port over plain HTTP. Each request is then signed by the agent and each answer by AnnZarro, so nobody on the way can change them or act as the agent. Others on the network can read them. `false`: such agents need the encrypted address, or a site with HTTPS. A wrong value leaves agents off. |
| [`agent.port`]{#policy-agent-port} | The port of that address, from 1 to 65535. AnnZarro opens it on every address the page has, and always on `127.0.0.1` and `::1` as well. `0`, the default: the port used last, else the next free one of the 16 after the page's. A port set here and in use leaves agents off, and the log says so. |
| [`agent.min_version`]{#policy-agent-min-version} | The oldest protection version agents may use, on the encrypted port and on the page's port alike. This AnnZarro has version 1 alone, so `1` is the only value; any other leaves agents off. |
| [`agent.visitors`]{#policy-agent-visitors} | Without sign-in: `true` or `false` (default `false`): whether everybody who can open this AnnZarro may connect agents of their own, and not only the person who started it. With `true` you allow people nobody identified to use this computer's processor, memory and disk through their agents, within the limits each agent has. Such an agent reads what any page of this AnnZarro shows. One visitor cannot see or end another's agents, nor yours. **Lock**, **Pause all agents** and **Revoke all** on your page reach your own agents alone; **Revoke visitors’ agents** beside them ends all of theirs, and who opens your AnnZarro can connect new ones while this setting is on. A visitor and their agents end 12 hours after their last page was closed. With sign-in it does nothing: each user has agents of their own there. |
| [`agent.max_visitors`]{#policy-agent-max-visitors} | With `agent.visitors`: how many visitors are kept at one time, from 1 to 1000 (default 32), each with up to five agents. A visitor without an agent makes room for a new one; where all have agents, a new one is refused until a place is free. One person can take all the places, by keeping that many pages with agents open; other visitors then cannot connect theirs. **New key** on your own page ends every agent and frees the places. Each visitor can fill up to 144 MB of the state directory with drawings and proposals. |

(agent-values-default)=
**When `agent.values` or `agent.every_dataset` is not set and sign-in is on**, users are offered what it allows only if all of this holds. In doubt it is off.

- AnnZarro listens on this computer only (`server.host`), or `server.hosted` is `false`.
- `server.proxy_count` is 0 and `agent.public_url` is not set.
- There is exactly one account. A second one ends it at the next request, without a restart.
- No signed-in request ever came through a proxy: none had a forwarding header (`X-Forwarded-For` and the like) or was made to another name than
  this computer's own. An SSH tunnel to `localhost` is not a proxy. AnnZarro remembers a proxy it saw by an empty file, `came-through-a-proxy`, in the
  state directory, also after a restart.

When it goes off, agents lose at once what a tick had given them: numbers and SVG drawings, those already made too, and the access to every dataset. Set `agent.values: true` to offer
Values whatever AnnZarro sees, and `false` to offer them never.

A proxy in front that asks for its own sign-in must let `<prefix>/mcp`, `<prefix>/agent` and `<prefix>/api/v1/agent/` through: these authenticate
themselves. (A proxy that sends HTTP Basic credentials is fine: AnnZarro ignores a scheme other than `Bearer` there.) Behind a proxy, set
`server.proxy_count` to the number of proxies: a request that carries `Forwarded` or `X-Forwarded-*` headers while it is 0 is not
treated as coming from this machine: without sign-in plain HTTP is then refused for it, and the owner's unlock and local pairing with it; with sign-in it counts as plain HTTP. Agents' kept
view of the page is a file in the state directory's `run/` folder (private, 30 minutes at most, removed when the server stops).

(admin-share-links)=
### Share links without sign-in

A share link opens **one dataset** to anybody who has it, without an account and for a limited time (7 days unless its owner says
otherwise, 30 at most). Whoever opens it can see and copy that whole dataset, and nothing else: no list, no other dataset, no panel sets
on the server, no agents.

- [`share.links`]{#policy-share-links} (`server.share_links`): `admins` (the default), `users` or `off`. With `users`, each account needs
  [`share.links.user`]{#policy-share-links-user} as well, which is off by default. An account that sees only granted datasets never makes
  one. `off` stops every such link at once; when links are on again, each waits until its owner presses **Resume**.
- [`share.plain_http`]{#policy-share-plain-http} (`server.share_links_http`, `false` by default): such a link works over HTTPS, or on
  this computer alone. With `true` it also works over plain HTTP, and others on the network can then read it and see the data. Behind a
  reverse proxy set `server.proxy_count`; a proxy on the same machine that is not declared and sends no header looks like this computer.
- A link ends by its date, when its owner or an administrator ends it, and for good when the owner's password changes or the account is
  removed. What somebody saved before stays with them.
- A link waits when its owner may no longer share: another role, the setting of the account or the site, restricted, or a data folder that
  AnnZarro no longer serves. When the right is back, the link still waits: its owner or an administrator presses **Resume**.
- AnnZarro notices a right that was changed by hand in `users.json`, `access.json` or `overlay.json` at the next request. One that was taken
  away and given back by hand with no request in between, or while AnnZarro was stopped, leaves the link open: to be sure, end it. The
  command line reads the configuration file: a server that was started with other settings needs the same file there. An AnnZarro that
  is started without sign-in on the same state directory puts all links on hold.
- While the share links' file cannot be written, a right that would open such a link again is not given back, and the page says so.
- A link waits for its owner when another dataset stands in the place of the shared one or its cells, genes or columns are changed where it
  stands. AnnZarro tells this at each request by the number, time and size of the dataset's files: a program that puts the old times back,
  a change deeper inside `uns`, other gene names in `raw` and new entries in its `varm` are not noticed, and names of cells or genes that are kept in more than 64 files up to a minute late. While the names of cells or genes are being written, guests are asked to try again.
- A link also waits when that cannot be told, and when a file link in
  the dataset leads out of it. A dataset with such a file link gets no share link. With **Resume** the owner lets it go on, to the dataset as it is then, or ends it.
- A view shared with the link goes along without folders and without panels' own consents. One that holds a folder's path in a title, a
  text or a condition is refused.
- Each worker answers at most 600 requests a minute of one link, and runs one calculation of a link and two of all links at a time.
- The audit log has who made and ended which link, and each opening with the network address it came from, never the link itself.
  The links' own file and the owner's list hold nothing of a guest's computer.
- After a restore of the state directory from a backup, a link that was ended after the backup is open again until its date: end all
  links then.

### Outbound hosts

Gene Set Analysis is the one panel that sends gene ids to other servers ({doc}`../user-guide/gene-set`).
Its keys:

| Key | Meaning | YAML equivalent |
|---|---|---|
| [`outbound.allow_external`]{#policy-outbound-allow-external} | "Gene Set Analysis: no external services". Off forces all the keys below to their no-outbound value. It does not govern remote datasets ({ref}`admin-remote-datasets`). | |
| [`panel.gene-set.external_requests`]{#policy-panel-gene-set-external-requests} | `on`, `ask`, `off` or `none`. `off` never sends; its Links still work. `none` never sends and removes the Links. | `integrations.external_requests` |
| [`panel.gene-set.services`]{#policy-panel-gene-set-services} | The services the panel offers (`string-enrichment`, `string-network`, `string-partners`, `gprofiler-gost`, `mygene-mapping`, `mygene-card`, `hpa`, `enrichr`, `reactome`). | `integrations.gene_set.services` |
| [`panel.gene-set.species_search`]{#policy-panel-gene-set-species-search} | Whether a typed species name is looked up at NCBI Taxonomy and the ENA (no genes are sent). | |
| [`panel.gene-set.links`]{#policy-panel-gene-set-links} | Whether the Links section, which opens third-party sites by a click, exists. | |

On a hosted server (login on, a network address or a proxy) **Enrichr and Reactome are off by
default**: they keep the gene lists they are sent where others can read them. An admin or the
operator can switch them on.

This holds on the server, not only in the page. The server puts a `Content-Security-Policy:
connect-src` on every HTML page it serves, listing exactly the hosts that requester's policy
allows (`'self'`, `data:`, `blob:` and the hosts of the enabled services). The browser then
refuses a request to any other host, even from a modified page or the console, and the login page
allows none. Each host comes from the key that declares it, so there is no second list to keep
equal. Three notes:

- A page applies the policy it was loaded with. An open tab reads the policy again before every
  Run of Gene Set Analysis, and when a reply carries a new `X-AnnZarro-Policy` version, so a tab
  that is already open stops sending as soon as it is used. A page restored from the browser's
  back/forward cache (bfcache) can keep the CSP it was loaded with, although the pages are
  `no-store`; only a modified page could still reach a host, until it is reloaded.
- The environment variable `ANNZARRO_EXTERNAL_REQUESTS` decides `integrations.external_requests`
  and beats the YAML in both directions; the Settings page shows its source as `env`. See
  {ref}`config-environment`.
- A tab opened before an admin switches external hosts off sends nothing at its next Run and
  shows the notice.

(admin-public-site-section)=
## Public site

The Public site section sets the `site` keys while the server runs: the imprint, privacy notice,
accessibility statement and terms of use (each a link or a text written there, with a live
preview), the operator, the contact and its link text, the footer, search engines, the security
contact, the language of the texts, the AnnZarro credit in About, the Fred Hutch logo in it (off unless Fred Hutch runs the copy) and whether convenience items are
kept between visits. A checklist at the top says which of imprint, privacy notice, contact and
accessibility statement are missing. A saved change shows in the footer, About and the `/site/`
pages at the next request, without a restart. A value set here wins over the configuration file
until **Reset to config file**, unless `policy.locked` names the key; a text's `file` can only be
set in the configuration file. Every field, the precedence and what each key shows where are in
{ref}`admin-public-site`.

## Panel sets

The Panel sets section lists the saved panel sets of the server, newest first, filtered by
owner, with each owner's use against the quotas (`server.max_sessions_per_user`, `max_sessions`,
`max_sessions_mb`; {doc}`resource-limits`). An admin can **reassign** sets to another user, one by
one or all of an owner's, and **delete** sets (the button asks a second time). Both are
all-or-nothing for the sets named, and are audited as `panel_sets.reassign` and
`panel_sets.delete`, with the count and the first 50 names. A reassignment may take the new owner
past their quota; the page says so. Removing a user can hand their sets over in the same step
({ref}`admin-users`).

(admin-shared-links)=
## Shared links

Every link that opens a dataset without an account ({ref}`admin-share-links`), whoever made it: on hold, open and ended apart, each with its owner,
its dataset, until when it works and how much it is used. You can end or resume each. **End all links** asks once and says how many links end
and whose they are; the audit log has it.

The use is what the links' owners see too: how often the page was opened and how much was sent, for each day. It stands in `share-usage.json`
in the state directory, without a name of what was looked at and without an address. Each worker writes at most once a minute, so a worker that is
killed loses at most its last minute. If the file cannot be read, the list says "Usage is not known", and the links work as before.

(admin-health)=
## Server health

The Server health section merges what each worker reports: the read budget in use, the size of
the result cache, the worker's memory, the requests and the refusals counted by their `reason` (`read_busy`,
`session_quota_user`, `csrf_failed`, and so on), and the users seen within the session timeout (`auth.session_timeout`). It is
the place to look when users report `503 read_busy` or `409 session_quota_*`, and to see
whether the limits of {doc}`resource-limits` are set right. For the same numbers over time, and
for alerts, use `/metrics` ({doc}`monitoring`, which also says what to point a load balancer at).

Each worker writes its own snapshot every 2 seconds, so the numbers are per process and start again when a
worker is replaced (`max_requests`). A worker that has not written for a minute is shown as stale
and left out of the totals: it is stuck, or it ran on another host and is gone (a process of this
host that is gone is dropped). **Clear cache** empties the result caches of every worker (all datasets,
or one) and is audited; it does what `POST /cache/reset` does for an admin, and removes the kept gene statistics of the z-score mean
(they are computed again by the next request that needs them).

The **Description search** block shows the state of the index the dataset browser searches: off (the switch is on the Settings page,
[Searching descriptions](#policy-datasets-text-search-enabled)), building, up to date, not complete (the server continues), or failed; how
many datasets are searchable, not yet searched (not reached, or they did not answer in time: they are read again) and unreadable; and when it was last built.
**Rebuild now** starts a crawl at once (audited as `text_index.rebuild`): it reads again what changed, and does nothing while one runs.
There is no schedule to set here; the refresh interval is `server.text_index_ttl_s`.

The page shows the version the server runs. When an administrator opens it, the server also asks PyPI
whether a newer release exists (`GET https://pypi.org/pypi/annzarro/json`, a plain request with
Python's default user agent that carries nothing about your server), and if so adds one line:
"AnnZarro X.Y.Z is available (this server runs A.B.C)", with `pip install -U annzarro` and a link to
the release notes. Pre-releases are ignored. The answer is kept for six hours per server process, so
reloading the page does not ask again; a failed request (offline, timeout, a reply that is not
understood) is remembered for 15 minutes and shows no notice. Nothing is requested at start-up, for
other users or in the background. Set `server.update_check: false` for a server that must not make
outbound requests; the page then shows only the running version. The desktop app never asks.

`GET /status` and `GET /cache/info` answer admins only on a shared server.

(admin-audit)=
## The audit log

Every change, and every refused change or re-authentication attempt, is one line of `audit.jsonl` with the
time, the actor and address, `via` (`web` or `cli:<user>`), the action (`data_roots.add`,
`policy.update`, `cache.clear`, `admin.reauth`, ...), the target, the details and the outcome.
With JSON logs or metrics on, a change made in the browser also has the `request_id` of its
request, the one on its log lines ({doc}`monitoring`); the Audit log section shows it as the
time's tooltip. Passwords, hashes, tokens and cookie values are never stored. The Audit log section shows the
newest first and the result of the check below.

Each line holds the SHA-256 of the line before it, so editing or deleting a line in the middle
is found, and the page names the first record that no longer fits. Records cut off the end of
the file leave no trace in it, so every record is also written to the `annzarro.audit` logger
(journald under systemd, which the service account cannot rewrite). The file is rotated at
`server.admin_audit_max_mb`; five rotations are kept and the chain continues across them. A
process that can write the file can also forge later records, so this is evidence of what the
admin interface did, not protection against the account that runs it. Make the file append-only
for that account with:

```bash
sudo chattr +a /path/to/annzarro_admin/audit.jsonl
```

A rotation renames the file, which the append-only attribute forbids: with `chattr +a` set
`admin_audit_max_mb: 0` and rotate by hand (`chattr -a`, move the file, create a new one, `chattr +a`).
