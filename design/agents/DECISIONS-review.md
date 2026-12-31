# Review of DECISIONS.md: implementation decisions that are design gaps

Fable design agent, 2026-12-11. Only the entries of "Implementation decisions" that settle something the design left
open are listed; lane splits, test-gate mechanics, docs tooling, the dedupe and the corpus counts are implementation
and stand. The provisional answers table stands as it is. "Contract" means a user-visible contract: a share link, a
panel set file, the filter intent, a command's output or option, text the user reads.

## Decided differently

| # | Entry | Instead | Why | Contract? |
|---|---|---|---|---|
| D1 | **view-diff: a panel's changes come from its summary only**; a setting no summary lists is not shown as changed | When the summaries are equal, compare the two configurations in **saved form**: keys the schema marks `transient` removed, values at their schema default removed. If they differ, the panel is **Changed** with one row, "Other settings", naming up to five differing keys by their schema names (no values), then "and n more". If the two layouts' normal forms (`savedLayout`) differ, the view rows gain "Layout: arrangement changed" | the card is the user's defence against a proposal that misdescribes itself (amendment 1: "the diff is computed by the page, not described by the agent"). As decided, an agent can change anything no summary shows and the card says Unchanged. The false alarms that motivated the decision came from runtime state, which the schema now identifies; the schema did not exist when the decision was taken. Review M1-r2 M3 found the same | yes: the cards say Changed more often. Needed before M3; do it in M1's fix lane |
| D2 | **A share link's view may carry `description`**, to confirm at validation | Keep the field. Two additions: (a) it is the **only** place a link carries the text, and `link` / `open` copy the set's top-level `description` into it (review M1-r2 M1: it is lost today); (b) it goes to QUESTIONS.md now, not to VALIDATION.md at the end: the link format is main's contract (HANDOVER 9a), and the laptop should see it before more is built on it. Meanwhile: kept, since an older page ignores it (to verify: that 0.9.2's `normalizeView` drops an unknown key without refusing the link) | a format change to a sacred contract is the laptop's to see early | yes: one optional text field in the link format |
| D3 | **`agent.connections` is not shown in the admin UI** | Shown in Settings as a read-only row: its value and "Set in the configuration file; takes effect at the next start." The restart rule stands (off means absent) | amendment 1 declares the key in the registry "so that Settings and its tests pick them up". An administrator must be able to see whether agents are on without reading a file | yes: one Settings row |
| D4 | **bridge: `--instance` takes 8 to 32 hex characters**; the Connect text gives the first 8 (amendment 2) | The Connect text, the commands in it and the token file carry the **full** 32 characters. `--instance` keeps accepting 8 or more for hand typing, and says "a short id is a weak check" below 32 | the id is the only check before a **code** is sent (amendment 5 covers tokens, not codes). An id with a chosen 8-character prefix can be made in seconds, so a hostile address passes the short check. The id is not a secret and the text is pasted, not typed; length costs nothing | yes: the Connect text |
| D5 | **bridge: the default grant name is "agent of <user>"** | "Agent", with no account name (an agent's name is never AnnZarro's) | the name is sent to the server and shown to whoever reads the grant list; an operating-system account name is none of a remote server's business, and "of <user>" reads as a claim about who is asking, which only the pairing proves | yes: the Allow dialog's default text |
| D6 | **open: a running server is used when `/api/v1/health` answers on the configured port** and the data directory holds the dataset; else one is started | replaced by amendment 5 Part B: the user's own state directory decides what is running; nothing starts without `--start`; one dataset; an idle stop | review M1-r2 M5; amendment 4 | yes: `open`'s behaviour and result |
| D7 | **check tier 2: a subset column the dataset lacks is `field_missing`, an error** (inside "check tier decisions") | `subset_not_in_dataset`, a warning; the rest of `design-0100-filter-intent.md` section 3 | HANDOVER 9b; the page opens such a set on the default, it does not refuse it | yes: a finding's code and level |
| D8 | **check: obsm columns are checked by position only** | Keep, and say so: a note `column_name_not_checked` when a data reference names an `obsm` / `varm` column by name, so an agent knows the name was not verified and looks at the render | a silent pass on an unchecked name is the failure the validator exists to prevent (original design, gap 2) | yes: one new note code |

## Agree

| Entry | Remark | Contract? |
|---|---|---|
| describe: `matrix_kind` from metadata only, saying what it rests on | the design's "metadata only" outranks its wish for the kind | output wording only |
| describe: the "Load all?" line reported as decided in the browser | true, and an invented number would mislead | no |
| link and save pass the set through `clean_set` | with the filter-intent rule added: `subset` passes whole | no |
| `annzarro.agent` loads lazily; names parked (Q1) | Q1's meanwhile names are right: the MCP tool names | parked |
| view-diff: panels matched by id only | right for the user's own work. For M3, `get_view`'s description tells agents to keep the ids of panels they keep; a proposal that shares no id with the open view while holding panels of the same types gets a note `ids_all_new`, so the card's "all New, all Closed" is explained | no |
| view-diff: a view silent about focus or subset claims nothing | this is the filter-intent rule R2 | no |
| Description notices cut at 300 characters; cards show all | | no |
| Saved-set "what will change" in the strip pop-over, then on the section cards | | no |
| check: `null` accepted as "not set"; `hierarchy_not_normal` and `panes_sum` warnings; 25 findings per code; `--write` writes nothing on errors; names read up to 3,000,000 entries and within the memory `core/names_gateway.py` allows | each follows what the page does; the parity classes hold them to it | no |
| check --render: `not_in_view` a note; `panel_not_ready` an error; `--yes` answers only "Load all?"; `--timeout` as `export` | `--timeout` is an option name the design did not give, but it copies an existing one | no |
| Parity classes U, K, R, S; class S closed | the stated limit (a `top_level` factor with an unusable source) is acceptable: the render tier catches it | no |
| M1 policy keys: only `agent.connections` in M1 | | no |
| Off-means-absent test and route-reach classification | extended by M2-CONTRACT invariant 1 and review C1 (the session header) | no |
| bridge: environment proxies never for loopback; `--proxy` always; `--local` never through a proxy | | no |
| Q3 route names, Q4 `ANNZARRO_AGENT_HOME` | Q3 gains the two admin routes of M2-CONTRACT review C9 and `prove` of amendment 5 | parked |

## What the integrator should do with this

1. D1, D7 and D8 go to the M1 fix lane with the filter-intent work; D2(a) with them (review M1-r2 M1).
2. D4 and D5 go to the bridge and page lanes (the Connect text, its Node tests, the bridge's default).
3. D3 goes to server-core's settings rows.
4. D2(b) is a new QUESTIONS.md entry; D6 is amendment 5.
5. Each of D1 to D8 gets a DECISIONS.md line that names this file, since each changes an earlier entry.
