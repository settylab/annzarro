"""What agents and their users did: the user's own records and the audit log (amendment 1, "Repudiation, forensics").

``record`` writes two things for one event:

* an **activity record** in ``<state_dir>/agent-activity.json`` (newest 1,000 kept): ``{"id", "at", "agent", "grant", "text"}`` with
  AnnZarro's own fixed phrase and any agent- or dataset-chosen text cleaned and cut (``describe.label``), shown by the page as plain
  text; the user reads their own;
* a record in the hash-chained admin audit log (``admin/audit.py``): ``via`` is ``agent:<grant id>`` for what an agent did and ``web``
  for what the user decided, ``target`` the grant id. Never a token, a code or a key; never the content of a view or a drawing.
"""
from __future__ import annotations

import os
import time

from flask import g, has_app_context

from annzarro.agent.describe import plain_label as label          # the user's own records: a path is cut by the reply that shows them
from annzarro.server import atomic_store
from annzarro.server.admin import audit, audit_max_mb, state_dir as admin_dir
from . import datasets, forms, grants, store, tokens
from .instance import state_dir
from annzarro.utils import private_files

FILE = "agent-activity.json"
KEEP = 1000
KEEP_VISITOR = 100       # chosen: there can be many visitors, and all records are one file
PAGE = 50
TEXT_CHARS = 300          # a sentence of AnnZarro's with an agent's name and a dataset at their longest: its end is never cut off
PATH_CHARS = 1000         # a dataset as a record keeps it, by which the page names it: the longest text that is taken for one (datasets.resolve)


def path(config) -> str:
    return str(state_dir(config) / FILE)


def phrase(template: str, **values) -> str:
    """AnnZarro's fixed phrase with each inserted value cleaned and cut at 100 characters. A dataset is put in by :func:`about`."""
    return label(template.format(**{k: label(v, 100) for k, v in values.items()}), TEXT_CHARS)


def plots(count) -> str:
    return f"{count} plot{'' if count == 1 else 's'}"


def about(config, user, template: str, dataset, **values) -> dict:
    """The ``text`` and ``dataset`` of a record that names a dataset: the name ``user`` is shown first (``datasets.said``), then
    shortened."""
    name = datasets.said(config, user[5:] if user.startswith("user:") else None, dataset)
    return {"text": phrase(template, dataset=name or "", **values), "dataset": name}


def record(config, *, user, text, action, grant=None, agent=None, via="web", address=None, detail=None, outcome="ok", actor=None,
           dataset=None, render=None):
    """Write one event to the activity file and the audit log. ``render``: the drawing whose pictures the user can open from the line. ``user`` is the user key (``owner``, ``user:<name>`` or ``visitor:<id>``). Without
    sign-in a decision of the user's ("You ...") also names the page it was made on (``g.agent_page``), so a second unlocked page
    shows (M2-CONTRACT 3h item 3 (e))."""
    page = g.get("agent_page") if has_app_context() else None
    if page and text.startswith("You "):
        text = f"You (page {page}) {text[4:]}"
    directory = state_dir(config)
    if not directory.exists():
        private_files.makedirs(directory)
    # an agent's line is of the account its grant was made for, so one written late does not pass to a later account of the name
    if grant is None:
        account = tokens.account_of(config, user)
    else:
        account = (store.read(config)["grants"].get(grant) or {}).get("account")

    def add(data):
        rows = data.setdefault("records", [])
        seq = data["next"] = data.get("next", 0) + 1
        rows.append({"id": str(seq), "seq": seq, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "agent": agent,
                     "grant": grant, "user": user, "account": account, "text": text,
                     # the sentence holds the path as ``phrase`` cut it; the page shows the dataset's name in its place
                     **({"dataset": label(dataset, PATH_CHARS), "dataset_text": label(dataset, 100)} if dataset else {}),
                     **({"render": render} if render else {})})
        mine = [i for i, r in enumerate(rows) if r["user"] == user]       # 1,000 records per user, not one budget for everyone
        for i in reversed(mine[:-(KEEP_VISITOR if user.startswith("visitor:") else KEEP)]):
            del rows[i]
    atomic_store.update_json(path(config), add, default={"records": [], "next": 0}, form=forms.ACTIVITY)
    actor = actor or (user[5:] if user.startswith("user:") else user)
    audit.append(admin_dir(config, create=True), actor=actor, addr=address, via=via if via != "agent" else f"agent:{grant}",
                 action=action, target=grant, detail=detail or {}, outcome=outcome, max_mb=audit_max_mb(config))


def forget(config, user, which=None) -> None:
    """Remove the records of ``user``, or those ``which(record)`` picks: the account is gone, and a later one of the name starts
    empty. The audit log keeps its own. Writes nothing when there is none."""
    def gone(record):
        return record["user"] == user and (which is None or which(record))
    if not os.path.exists(path(config)) or not any(map(gone, atomic_store.read_json(path(config), {}, forms.ACTIVITY).get("records", []))):
        return

    def drop(data):
        data["records"] = [r for r in data.get("records", []) if not gone(r)]
    atomic_store.update_json(path(config), drop, default={"records": [], "next": 0}, form=forms.ACTIVITY)


def _shown(record):
    """An agent that took AnnZarro's name before that was refused is called ``agent``, in the sentence too."""
    name, shown = record.get("agent"), grants.shown(record.get("agent"))
    return record if shown == name else {**record, "agent": shown, "text": record["text"].replace(f'"{name}"', f'"{shown}"')}


def of(config, user, *, grant=None, before=None, limit=PAGE):
    """The user's records, newest first: ``(records, cursor)`` where ``cursor`` (an id for ``before``) is None at the end."""
    data = atomic_store.read_json(path(config), {"records": []}, forms.ACTIVITY)
    rows = [r for r in data.get("records", []) if r["user"] == user and (grant is None or r["grant"] == grant)]
    if before is not None:
        rows = [r for r in rows if r["seq"] < before]
    rows.reverse()
    page = rows[:limit]
    return [_shown({k: r[k] for k in ("id", "at", "agent", "grant", "text", "dataset", "dataset_text", "render") if k in r}) for r in page], (page[-1]["id"] if len(rows) > limit else None)
