"""Grants and tokens (amendment 1 "Who is who", amendment 3 scopes). Pure operations on the store's dict, so that a route can compose
several in one locked update; ``store.update`` is where they run.

A grant ties one agent to one user. The user key is ``user:<name>`` where login is on and, where it is off, ``owner`` or ``visitor:<id>``.
Only the SHA-256 of a token is stored. A token opens ``/mcp`` only; the user's decisions are made by page routes only.

**The order of the user's decisions** (M3 contract section 8.6). Requests may be late, lost or overtaken, and the user may have two tabs, so
the order is kept here: every decision moves a count, the grant's (``grant["decided"]``) or the user's (``data["decided"][user]``: pause all,
resume all, revoke all, Lock). The page gets both as one opaque ``version`` and sends back the one the user saw (``seen``). What raises what
an agent may do is refused (``state_moved``) unless ``seen`` is the version now; what lowers it, or changes nothing, always applies. Raise or
lower is judged against what is in force, under the store's lock. A missing ``seen`` is an old one.

**What becomes of a row** is the state machine's (:mod:`.machine`): :func:`state` names the state a row is in and :func:`move` is the one
place that changes it. A grant with a ``key`` is of an agent that proves itself by its key (:mod:`.key_grants`); the others have a token.
"""
from __future__ import annotations

import base64
import collections
import hashlib
import hmac
import os
import secrets
import time
from datetime import datetime, timezone

from annzarro.agent.messages import NAME_CHARS, clean_name, own_name  # noqa: F401  (their old home)

from annzarro.server.policy import agents as settings

from . import every, levels, machine, pages
from . import outside

#: At most this many agents per user (amendment 1, limits).
MAX_AGENTS = 5
TOKEN_DAYS = 30           # absolute lifetime (amendment 1, question 12)
IDLE_DAYS = 7             # unused for this long ends it
SESSION_HOURS = 12        # a grant made by the bare ``pair`` tool (it has no MCP session to end with, so this cap is its end)
TOUCH_S = 30              # "last used" is written at most this often per grant
SEEN_S = 60               # an address recorded this recently is not written again
MAX_SEEN = 16             # addresses remembered per grant for that (chosen)
STATUSES = ("awaited", "pending", "allowed", "denied", "revoked")      # awaited: a pasted request whose agent has not come yet
IMAGE_SCOPES = ("off", "ask", "on")
FOLLOW = "follow"         # in a choice, never stored: the user takes their own word for Images back, and the agent's level counts (:mod:`.levels`)
OWNER = "owner"
VISITOR = "visitor:"         # and 16 hex characters (:mod:`.visitors`)
VISITOR_LEFT = "visitor_left"
MARK_CHARS = 16           # of the mark that stands for one dataset of a grant (:func:`mark`)
MARK_PATTERN = r"^[0-9a-f]{16}$"

clock = time.time          # tests move the clock here


class GrantError(Exception):
    """A refusal with a code (an ``error`` string of the API) and an HTTP status. ``keeps``: what was changed before it stands
    (``store.update`` writes it), for a choice whose lowering part applies and whose raising part does not. ``lowered``: the grant with
    that part applied, or None."""

    def __init__(self, code, status=400, keeps=False, lowered=None):
        super().__init__(code)
        self.code, self.status, self.keeps, self.lowered = code, status, keeps, lowered


MOVED = "state_moved"


def user_version(data, user) -> str:
    return str(data["decided"].get(user, 0))


def version(data, grant) -> str:
    """What the page sends back with a choice that raises; nobody but this module reads into it."""
    return f"{user_version(data, grant['user'])}.{grant.get('decided', 0)}"


def current(data, grant, seen, raises=True):
    """Refuse a raise decided on an older state. Asked before anything else is judged, so that the page is told why."""
    if raises and seen != version(data, grant):
        refused(grant)


ENCRYPTED = "encrypted"         # the way that nobody but AnnZarro and the agent can read; the others are in key_check.py


def decided(grant):
    """The user has decided something on ``grant``, whether or not it changed anything."""
    grant["decided"] = grant.get("decided", 0) + 1


def refused(grant, lowered=False):
    """A raise on an older state. It is the user's last word all the same: the version moves, so that an older and wider one still on its way
    is refused too. ``lowered``: a part of it took something back, which stands."""
    decided(grant)
    raise GrantError(MOVED, 409, keeps=True, lowered=grant if lowered else None)


def user_decided(data, user):
    data["decided"][user] = data["decided"].get(user, 0) + 1


def user_key(name) -> str:
    return OWNER if name is None else f"user:{name}"


def is_visitor(user) -> bool:
    return user.startswith(VISITOR)


def visitors_with_agents(data) -> set:
    """The visitors who have an agent here, or one that asks."""
    return {g["user"] for g in data["grants"].values() if is_visitor(g["user"]) and g["status"] in ("awaited", "pending", "allowed")}


def fits_mode(config, user) -> bool:
    """Whether a grant or code of ``user`` belongs to this server's login mode: a signed-in user's with sign-in, the owner's without, and
    a visitor's where they may have agents.
    One made under the other mode is refused, and only listed for revoking (M2-CONTRACT 3h, L4)."""
    if is_visitor(user):
        return settings.visitors_on(config)
    return user.startswith("user:") if config.get("auth_enabled", False) else user == OWNER


def iso(when):
    return None if when is None else datetime.fromtimestamp(when, timezone.utc).isoformat()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return "azagt_" + base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


def live(grant, now) -> bool:
    """Whether the grant (its token, its key, its request) still holds: not ended, not past its lifetime, not idle too long."""
    if grant["status"] not in ("awaited", "pending", "allowed"):
        return False
    if now >= grant["expires_ts"] or now >= grant.get("request_ends_ts", now + 1):
        return False
    return now < (grant.get("last_used_ts") or grant["created_ts"]) + IDLE_DAYS * 86400


def is_request(grant) -> bool:
    """Whether the row is a pasted request that no agent has collected: it has a code and nothing else of an agent."""
    return bool(grant.get("pasted"))


def state(grant, now, page_open=False) -> str:
    """The state of the machine the row is in."""
    if not live(grant, now):
        return "ended"
    if grant["status"] != "allowed":
        return grant["status"]
    return "paused" if grant["paused"] else "attached" if page_open else "detached"


#: why a row ended: the reasons an agent can be told. Where an event has two, it is by the state it met
REASONS = {"deny": {"awaited": "taken_back", "pending": "not_allowed", None: "removed"}, "pause_all": "taken_back", "lock": "taken_back",
           "page_gone": "page_closed", "request_timeout": {"awaited": "not_collected", None: "not_allowed"}, "restart": "not_allowed",
           "expire": "expired", "replaced": "replaced", "new_key": "new_key"}

#: every word of ``ended_by``
WHY_ENDED = tuple(dict.fromkeys([word for said in REASONS.values() for word in (said.values() if isinstance(said, dict) else (said,))]
                                + ["unused", "session", "name_refused", VISITOR_LEFT]))


def move(data, grant, event, now, page_open=False, why=None) -> machine.Step:
    """What ``event`` does to the row, as the machine has it. Returns the step: its state, and the words for the user and the agent."""
    before = state(grant, now, page_open)
    if before == "ended" and grant["status"] not in ("denied", "revoked"):
        before = {"allowed": "detached"}.get(grant["status"], grant["status"])          # its time is over, and this is the event that says so
    done = machine.step(before, event, page_open)
    if done.state == "ended" != before:
        grant["status"] = "revoked" if grant["status"] == "allowed" else "denied"
        data["tokens"].pop(grant["token_hash"], None)
        reason = REASONS.get(event)
        grant["ended_by"], grant["ended_ts"] = why or (reason.get(before, reason[None]) if isinstance(reason, dict) else reason), now
    elif done.state in machine.ALLOWED:
        grant["status"], grant["paused"] = "allowed", done.state == "paused"
    elif done.state != before:
        raise ValueError(f"{event} cannot lead a row from {before} to {done.state}")       # a new request is a row of its own
    return done


_LOOK_ALIKE = str.maketrans({"I": "l", "1": "l", "|": "l", "0": "o"})


def _alike(name) -> str:
    """``name`` with the glyphs that are easily read for one another made equal: ``I l 1 |``, ``O 0`` and ``rn m``."""
    return name.translate(_LOOK_ALIKE).replace("rn", "m").casefold()


def same_name_as(data, grant, now):
    """The id of an older pending or allowed agent of the same user with this name, or None. Case and spaces are set aside, and so
    is the difference between characters a sans-serif font draws alike (``_alike``)."""
    def keys(entry):
        name = " ".join(str(entry["name"]).split())
        return name.casefold(), _alike(name)
    mine = keys(grant)
    older = [g for g in data["grants"].values()
             if g["user"] == grant["user"] and g["id"] != grant["id"] and live(g, now) and any(a == b for a, b in zip(keys(g), mine))
             and (g["status"] == "allowed" or g["created_ts"] <= grant["created_ts"])]
    older.sort(key=lambda g: (g["status"] != "allowed", g["created_ts"]))
    return older[0]["id"] if older else None


def scope_of(config, user_name, grant, dataset) -> dict:
    """What the agent may receive of ``dataset``. What the user chose for that file by name counts, whatever path leads to it, and of several entries
    of one file the stricter; else, under the rule (:mod:`.every`), its one choice for Images, and never Values. ``apart``: the user chose Images
    themselves, so no level lifts an Ask; their Ask or Off for all under the rule is such a choice for one given by name too, and stays one when the
    rule ends, until they say for that dataset that a level counts (``apart: False`` in its row). That the agent may read the dataset at all is
    asked elsewhere (``datasets.refusal``)."""
    from . import datasets
    return _scope(grant, dataset, datasets.file_of(config, user_name, dataset), {entry: datasets.file_of(config, user_name, entry) for entry in grant["datasets"]})


def _scope(grant, dataset, real, files) -> dict:
    """``files``: the file of each dataset the grant has by name."""
    chosen = [grant["scopes"].get(entry) or {} for entry, file in files.items() if entry == dataset or (real is not None and file == real)]
    rule = grant.get("every") or {}
    if chosen:          # the user's word for all counts for these also once the rule has ended: to take away a right never gives another
        return {"apart": any(scope.get("apart", _all_apart(grant)) for scope in chosen),
                "images": min((scope.get("images", "off") for scope in chosen), key=lambda images: CAP_RANK.get(images, 0)),
                "values": all(scope.get("values") for scope in chosen)}
    return {"images": every.images(grant) if rule.get("until") else "off", "values": False, "apart": bool(rule.get("until") and rule.get("apart"))}


def _all_apart(grant) -> bool:
    """Whether the user's last word for all the datasets of the rule sets apart one that has no word of its own."""
    return every.images(grant) == "off" or bool((grant.get("every") or {}).get("apart")) and every.images(grant) != "on"


def images_stand(scope, cap, mark) -> str:
    """How the images of a dataset stand for the agent: ``off``, ``ask`` (the user's press for each drawing), ``level`` (none while the level
    holds that has ``mark``) or ``always``. ``scope``: :func:`scope_of`; ``cap``: ``agent.images``. ``renders.may_draw`` decides by it."""
    rank = min(CAP_RANK.get(scope["images"], 0), CAP_RANK[cap])
    if rank == CAP_RANK["ask"]:
        return "level" if mark and cap == "on" and not scope["apart"] else "ask"
    return "always" if rank else "off"


def _shared_files(config, user_name, grant) -> dict:
    """The file of each dataset the grant has by name where another of them can be the same file, else None. The page asks every few seconds, so
    the full look (``datasets.file_of``) is only for those: two names of one file have one inode."""
    from . import datasets
    entries = grant["datasets"]
    if len(entries) < 2:
        return dict.fromkeys(entries)
    inodes = {entry: _inode(entry) for entry in entries}
    seen = collections.Counter(inodes.values())
    return {entry: datasets.file_of(config, user_name, entry) if inode is None or seen[inode] > 1 else None for entry, inode in inodes.items()}


@outside.looks(config=False)
def _inode(path):
    """What two names of one file share, or None where it cannot be told from the text alone."""
    try:
        found = os.stat(path) if os.path.isabs(path) else None
    except (OSError, ValueError):
        return None
    return found and (found.st_dev, found.st_ino)


def images_told(config, data, grant) -> dict:
    """:func:`images_stand` for the user's page: ``now``, and ``by_level``, as it would be under a level. Each has ``datasets``, every one the grant
    has by name, ``others``, all else under the rule (:mod:`.every`), None where it does not hold, and what a press would bring: ``added``, a dataset
    given by name, ``ruled``, the rule set or renewed. ``follow``: ``by_level`` once the user has the images of all under the rule follow the level, which counts for
    those given by name without a word of their own too. ``follow_one``: for each given by name what its own "as above" changes of ``by_level``, other
    names of its file included. ``always`` and ``always_one``: the same of Always, against ``now``. ``lifted``: a level lets images through now. The page says what a press does by these, and works out none of it."""
    from . import datasets
    files = _shared_files(config, datasets._user_name(grant), grant)
    twins = {entry: real for entry, real in files.items() if real}
    cap, mark = settings.setting(config, "agent.images"), levels.images_mark(config, data, grant["id"], clock())
    ruled = every.in_force(config, grant, clock())

    def scopes(grant):
        return {entry: _scope(grant, entry, real, twins if real else {entry: None}) for entry, real in files.items()}, _scope(grant, None, None, {})
    now = scopes(grant)

    def for_all(images, apart):
        return scopes({**grant, "every": {**_set_apart(dict(grant["every"]), apart), "images": images}}) if ruled else now
    renewed = _scope({**grant, "every": every.new(clock(), grant.get("every"))}, None, None, {})
    added = {"images": default_images(cap), "apart": _all_apart(grant)}

    def stand(mark, those=now):
        named, others = those
        return {"datasets": {entry: images_stand(scope, cap, mark) for entry, scope in named.items()}, "others": images_stand(others, cap, mark) if ruled else None,
                "added": images_stand(added, cap, mark), "ruled": images_stand(renewed, cap, mark)}
    same = collections.defaultdict(list)
    for entry, real in twins.items():
        same[real].append(entry)
    held, by_level = stand(mark), stand("a level")

    def alone(dataset, images, apart, mark, before):
        own = dict(grant["scopes"].get(dataset) or {})
        back = images == every.IMAGES and own.get("images") == "on"          # Always taken back leaves it to the word for all, as in _set_scope
        group = {entry: files[entry] for entry in same.get(files[dataset], [dataset])}
        after = {**grant, "scopes": {**{entry: grant["scopes"].get(entry) or {} for entry in group}, dataset: _set_apart({**own, "images": images}, None if back else apart)}}
        words = {entry: images_stand(_scope(after, entry, real, group), cap, mark) for entry, real in group.items()}
        return {entry: word for entry, word in words.items() if word != before["datasets"][entry]}
    return {"now": held, "by_level": by_level, "lifted": bool(mark and cap == "on"),
            "follow": stand("a level", for_all(every.IMAGES, None)), "always": stand(mark, for_all("on", True)),
            "follow_one": {entry: changed for entry in files if (changed := alone(entry, every.IMAGES, False, "a level", by_level))},
            "always_one": {entry: changed for entry in files if (changed := alone(entry, "on", True, mark, held))}}


def follow_widens(config, data, grant, dataset) -> bool:
    """Whether "as above" for ``dataset`` (None: for all under the rule) lets images through now that are not let through before it. From Always it
    mostly takes away, but another name of the same file may have held the Always back."""
    told = images_told(config, data, grant)
    after = told["follow"] if dataset is None else {"datasets": told["follow_one"].get(dataset, {}), "others": None}
    before, drawn = told["now"], ("level", "always")
    return told["lifted"] and (any(word in drawn and before["datasets"][entry] not in drawn for entry, word in after["datasets"].items())
                               or after["others"] in drawn and before["others"] not in drawn)


def scopes_now(config, grant) -> dict:
    """What the agent may receive of each dataset as it is now: a Values tick counts only while ``agent.values`` offers it."""
    offered = config is None or settings.setting(config, "agent.values")
    return {d: {**s, "values": bool(s.get("values") and offered)} for d, s in grant["scopes"].items()}


def scopes_told(config, grant) -> dict:
    """:func:`scopes_now` as the agent is told them: Images as they are in force under ``agent.images``, and nothing of who chose them."""
    cap = settings.setting(config, "agent.images")
    return {d: {"images": min(s["images"], cap, key=lambda word: CAP_RANK.get(word, 0)), "values": s["values"]} for d, s in scopes_now(config, grant).items()}


def shown(name):
    """The name of an agent as it is shown: one that took AnnZarro's before that was refused is ``agent``."""
    return name if not name or own_name(name) else "agent"


def public(grant, user_paused=False, data=None, config=None, page=None) -> dict:
    """The grant as the page sees it (M2-CONTRACT section 3a): no token hash, no internal clocks. A pending one also says how the agent
    came (``via``, ``code_made``) and, with ``data`` (the store), which other agent of the user it is named like (``same_name_as``).

    One with a key also says its ``way``, its ``page`` as seen from the page ``page`` that asks (``here``, ``open``: another one, ``closed``,
    ``none``), what its line reports (``connected``) and, once over, why (``ended``)."""
    out = {"id": grant["id"], "name": grant["name"], "status": grant["status"], "created": iso(grant["created_ts"]),
            "last_used": iso(grant.get("last_used_ts")), "last_address": grant.get("last_address"),
            "datasets": list(grant["datasets"]), **levels.of(config, grant), "see_view": bool(grant["see_view"]),
            "scopes": scopes_now(config, grant), "paused": bool(grant["paused"] or user_paused),
            "expires": iso(grant["expires_ts"]), "every": every.shown(config, grant, clock())}
    if data is not None and grant["status"] == "pending":       # the page's row; the administrator's list has none of the three
        out["via"], out["code_made"] = grant.get("via"), iso(grant.get("code_made_ts"))
        out["same_name_as"] = same_name_as(data, grant, clock())
    if grant.get("key"):
        out["way"] = grant.get("way")
        if data is not None:
            out["page"] = page_word(config, grant, page)
            out["connected"] = {**grant["told"], "at": iso(grant["told"]["at"]), "address": grant["last_address"]} if grant.get("told") else None
            out["ended"], out["same_name_as"] = grant.get("ended_by"), same_name_as(data, grant, clock())
    if data is not None:
        out["version"] = version(data, grant)
        out["images"] = images_told(config, data, grant)
        out["marks"] = marks(grant, [*out["datasets"], *(out["every"] or {}).get("read", ())])
    return out


def page_word(config, grant, asking=None) -> str:
    """Where the agent's page is: ``none``, ``here`` (it is the page that asks), ``open`` or ``closed``."""
    page = grant.get("page")
    if not page:
        return "none"
    return "here" if page == asking else "open" if config is not None and pages.is_open(config, grant["user"], page) else "closed"


def listed(config, data, user, now=None, page=None) -> list:
    """Every grant of the user as ``GET state`` gives it to ``page``."""
    return [public(g, data["paused"].get(user, False), data, config=config, page=page) for g in user_grants(data, user, now)]


def user_grants(data, user, now=None):
    """The user's agents that are still of interest: live ones, and ended ones for a day (so the panel can say what happened). Pasted
    requests are not among them."""
    now = clock() if now is None else now
    return sorted((g for g in data["grants"].values() if g["user"] == user and not is_request(g) and (live(g, now) or now < g["expires_ts"] + 86400)),
                  key=lambda g: g["created_ts"])


def places(data, user, now, without=()) -> int:
    """How many of the user's ``MAX_AGENTS`` places are taken. A request that replaces an agent takes none beside it."""
    held = [g for g in data["grants"].values() if g["user"] == user and live(g, now) and g not in without]
    replaced = {g["replaces"] for g in held if g["status"] == "awaited" and g.get("replaces")} & {g["id"] for g in held}
    return len(held) - len(replaced)


def create(data, user, name, address, now, *, session=False, secret=None, via=None, code_made=None, account=None):
    """A pending grant and its token, or with ``secret`` (an MCP session id) bound to that instead and no token (``None``).
    ``GrantError('too_many_agents', 403)`` at the limit.

    A request that came from an agent's program (``via``) replaces the pending one of the same name from the same address: it is the
    same agent asking again, and its saved token is the new one. ``grant["replaced"]`` says how many ended."""
    if secret is not None and token_hash(secret) in data["tokens"]:
        raise GrantError("already_paired", 409)
    again = [g for g in data["grants"].values() if via is not None and g["user"] == user and g["status"] == "pending"
             and not g.get("key") and g["name"] == name and g.get("made_from") == address and g.get("account") == account]     # a later account of the name is another
    if places(data, user, now, without=again) >= MAX_AGENTS:
        raise GrantError("too_many_agents", 403)
    for older in again:
        move(data, older, "deny", now)
    token = secret if secret is not None else new_token()
    gid = secrets.token_hex(8)
    lifetime = SESSION_HOURS * 3600 if session else TOKEN_DAYS * 86400
    data["grants"][gid] = {**new_row(gid, user, name, address, now, via=via, account=account), "expires_ts": now + lifetime,
                           "token_hash": token_hash(token), "session": bool(session) or secret is not None,
                           "code_made_ts": code_made, "made_from": address, "replaced": len(again), "hosted": True}
    data["tokens"][token_hash(token)] = gid
    _forget_dead(data, now)
    return data["grants"][gid], (None if secret is not None else token)


def end_older(data, now) -> int:
    """At a start: end what an AnnZarro before 0.10 allowed, which is every live row without a key, and return how many. Not those with a
    token of this version (``hosted``), nor those bound to an MCP session that never used it over plain HTTP."""
    older = [g for g in data["grants"].values() if not g.get("key") and not g.get("hosted") and live(g, now)
             and not (g.get("session") and g.get("http_since_ts") is None)]
    for grant in older:
        move(data, grant, "deny", now)
    return len(older)


def new_row(gid, user, name, address, now, via, account) -> dict:
    """What every row of the store has, asking and with nothing given yet."""
    return {"id": gid, "user": user, "name": name, "status": "pending", "created_ts": now, "last_used_ts": None, "last_address": address,
            "datasets": [], "see_view": False, "scopes": {}, "paused": False, "token_hash": None, "session": False, "via": via, "account": account}


def _forget_dead(data, now):
    """Drop grants a week past their end, and token index entries of ended grants."""
    for gid in [g for g, v in data["grants"].items() if v["token_hash"] and now > v["expires_ts"] + 7 * 86400]:
        data["tokens"].pop(data["grants"][gid]["token_hash"], None)
        del data["grants"][gid]
    for h in [h for h, gid in data["tokens"].items() if gid not in data["grants"] or data["grants"][gid]["status"] in ("denied", "revoked")]:
        del data["tokens"][h]


def find(data, token, now):
    """The live grant a bearer token belongs to, or None."""
    gid = data["tokens"].get(token_hash(token))
    grant = data["grants"].get(gid) if gid else None
    return grant if grant is not None and live(grant, now) else None


def owned(data, user, gid):
    """The user's own grant ``gid``; anyone else's is as if it did not exist (404)."""
    grant = data["grants"].get(gid) if isinstance(gid, str) else None
    if grant is None or grant["user"] != user:
        raise GrantError("not_found", 404)
    return grant


CAP_RANK = {"off": 0, "ask": 1, "on": 2}


def default_images(images_cap="on"):
    """What a dataset starts with at Allow: ``ask`` (each drawing shows the consent card), or ``off`` under the cap ``off``."""
    return "ask" if CAP_RANK[images_cap] >= CAP_RANK["ask"] else "off"


def mark(grant, path) -> str:
    """What the page sends back to say which dataset of this grant it means, whatever the dataset is called there and whether or not the user can
    still open it. It is made with a key that stays in the store: it tells nobody anything of the path, and another grant's is another."""
    return hmac.new(bytes.fromhex(grant["mark_key"]), path.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:MARK_CHARS]


def marks(grant, paths) -> dict:
    return {path: mark(grant, path) for path in paths} if grant.get("mark_key") else {}


def make_mark_keys(config, user) -> None:
    """A grant that an earlier version made gets its key when the user's page first asks for the state."""
    from . import store

    def lacking(data):
        return [grant for grant in data["grants"].values() if grant["user"] == user and grant["status"] == "allowed" and not grant.get("mark_key")]

    def run(data):
        for grant in lacking(data):
            grant["mark_key"] = secrets.token_hex(32)
    if lacking(store.read(config)):
        store.update(config, run)


def given(datasets, see_view, images_cap, called, rule=None) -> dict:
    """What an allowed agent may have, as its row keeps it. ``rule``: the user ticked "every dataset I can open" (:func:`.every.new`)."""
    return {**({"every": rule} if rule else {}), "mark_key": secrets.token_hex(32), "datasets": list(datasets), "see_view": bool(see_view), "called": dict(called or {}),
            "scopes": {d: {"images": default_images(images_cap), "values": False} for d in datasets}}


def allow(data, user, gid, datasets, see_view, now, images_cap="on", called=None, seen=None, page=None, rule=None):
    """``called``: ``{dataset: the name the agent is told}`` at this moment; a dataset the user loses has no name of its own any more.
    ``page``: the page the user pressed in, to which an agent with a key then belongs."""
    grant = owned(data, user, gid)
    if is_request(grant):
        raise GrantError(MOVED, 409)            # it is allowed already, for the agent that comes with its code
    if grant["status"] == "allowed" and grant["see_view"] and not see_view and seen != version(data, grant):
        grant["see_view"] = False         # an earlier Allow was heard first: what the later one leaves out is taken back
        refused(grant, lowered=True)
    current(data, grant, seen)
    if grant["status"] != "pending" or not live(grant, now):
        raise GrantError(MOVED if grant.get("key") else "not_pending", 409)
    if rule and not grant.get("key"):
        raise GrantError("every_not_offered", 403)            # whoever reads a token is the agent
    paused = grant["paused"]
    move(data, grant, "allow", now, page_open=page is not None)
    grant["paused"] = paused                  # an agent with a token may have been paused while it waited, and Allow is no Resume
    grant.update(given(datasets, see_view, images_cap, called, rule))
    if grant.get("key"):
        del grant["request_ends_ts"]
        known = grant["way"] == ENCRYPTED        # the question names no other way: the card that asks says it
        grant.update(page=page, expires_ts=now + TOKEN_DAYS * 86400, last_used_ts=now, told={"what": "allowed" if known else "connected", "at": now})
        if known:
            grant["shown"] = grant["last_address"]        # the question named it: held against the first use (key_check.py)
    decided(grant)
    return grant


def deny(data, user, gid, now):
    """No access for this agent, and a pasted request is taken back. An Allow that was there first is taken back: the grant is revoked."""
    grant = owned(data, user, gid)
    if grant["status"] == "allowed":
        return revoke(data, user, gid)
    if grant["status"] not in ("awaited", "pending"):
        raise GrantError("not_pending", 409)
    move(data, grant, "deny", now)
    decided(grant)
    return grant


def revoke(data, user, gid, now=None, why=None):
    """End the grant whatever it was. A grant that asked and was never allowed counts as revoked here too."""
    grant = owned(data, user, gid)
    if grant["status"] in ("denied", "revoked"):
        raise GrantError("already_ended", 409)
    move(data, grant, "deny", clock() if now is None else now, why=why)
    grant["status"] = "revoked"
    decided(grant)
    return grant


def set_paused(data, user, gid, paused, seen=None):
    grant = owned(data, user, gid)
    current(data, grant, seen, raises=grant["paused"] and not paused)
    if grant["status"] not in ("awaited", "pending", "allowed"):
        raise GrantError("already_ended", 409)
    if grant["status"] == "allowed":
        move(data, grant, "pause" if paused else "resume", clock())
    elif is_request(grant) or grant.get("key"):
        raise GrantError("not_allowed", 409)
    else:
        grant["paused"] = bool(paused)          # an agent with a token may be paused before it is allowed
    decided(grant)
    return grant


def set_all_paused(data, user, paused, seen=None):
    """Pause all or resume all. An agent's own pause stays. Pause all takes back the requests that wait for their agent."""
    if not paused and data["paused"].get(user) and seen != user_version(data, user):
        raise GrantError(MOVED, 409)
    if paused:
        end_requests(data, user, "pause_all", clock())
    data["paused"][user] = paused
    user_decided(data, user)


def end_requests(data, user, event, now):
    """``event`` (Pause all, Lock) for every pasted request of the user that waits."""
    for grant in data["grants"].values():
        if grant["user"] == user and grant["status"] == "awaited":
            move(data, grant, event, now)


def set_every_images(data, user, gid, images, *, images_cap, seen=None, widens=False):
    """The one choice of Images for all that the agent has under the rule, while it has it. A new one counts for each dataset the user let follow before."""
    grant = owned(data, user, gid)
    rule = grant.get("every") or {}

    def put(scope):
        _set_apart(rule, scope.get("apart")).update(images=scope["images"])
        for one in grant["scopes"].values():
            if one.get("apart") is False:
                del one["apart"]
    return _set_scope(data, grant, {**rule, "images": every.images(grant), "values": False} if rule.get("until") else None, images, None, images_cap, False, seen,
                      put=put, widens=widens)


def set_scope(data, user, gid, dataset, images=None, values=None, *, images_cap="on", values_on=False, seen=None, widens=False):
    """The user's choice for one dataset of an allowed grant. ``images_cap`` is ``agent.images`` (``on`` lets the user choose any,
    ``ask`` refuses ``on``, ``off`` refuses all but ``off``, save a choice below the stored one); ``values`` can be turned on only where
    ``agent.values`` is on. Where one of the two lowers and the other is refused, the first applies and the refusal is for the second.
    ``FOLLOW`` as ``images``: what a dataset starts with, and the agent's level counts for it, also against the user's word for all; it raises unless
    the choice was Always. ``widens``: :func:`follow_widens`, then it does from Always too."""
    grant = owned(data, user, gid)
    return _set_scope(data, grant, grant["scopes"].get(dataset), images, values, images_cap, values_on, seen, all_apart=_all_apart(grant), widens=widens)


def _set_apart(row, apart) -> dict:
    """``apart`` stands in a row only where the user chose Images themselves; False: they let this dataset follow against their word for all."""
    row.pop("apart", None)
    row.update({} if apart is None else {"apart": apart})
    return row


def _set_scope(data, grant, scope, images, values, images_cap, values_on, seen, put=lambda scope: None, all_apart=False, widens=False):
    """:func:`set_scope` for ``scope``, what the grant holds now (None: nothing to choose for); ``put`` is given it as it was changed;
    ``all_apart``: :func:`_all_apart`, which counts where the scope has no word of its own."""
    if images is not None and images not in (*IMAGE_SCOPES, FOLLOW):
        raise GrantError("bad_images", 400)
    if values is not None and not isinstance(values, bool):
        raise GrantError("bad_values", 400)
    if grant["status"] != "allowed":
        scope = {"images": "off", "values": False}
    if scope is None:
        raise GrantError("dataset_not_in_grant", 404)
    follows, own = images == FOLLOW, scope.get("apart")
    images = default_images(images_cap) if follows else images
    in_force = min(CAP_RANK[scope["images"]], CAP_RANK[images_cap])
    # below the stored choice it lowers, also where the administrator's cap holds even less for now: the cap may rise again
    less = images is not None and CAP_RANK[images] < CAP_RANK[scope["images"]]
    raises = {"images": widens or images is not None and not less and (CAP_RANK[images] > in_force or follows and (all_apart if own is None else own)),
              "values": bool(values) and not (values_on and scope["values"])}
    asked = {key: value for key, value in (("images", images), ("values", values)) if value is not None}
    chosen = True if not follows else False if all_apart and not less else None          # Always taken back gives nothing: the word for all counts again
    moved = [key for key in asked if raises[key] and seen != version(data, grant)]
    if moved and len(moved) == len(asked):
        refused(grant)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    barred = "images_not_offered" if images is not None and CAP_RANK[images] > CAP_RANK[images_cap] and not less else \
        "values_not_offered" if values and not values_on else None
    if barred:
        kept = {key: value for key, value in asked.items() if not raises[key]}
        _set_apart(scope, chosen if "images" in kept else own).update(kept)
        put(scope)
        if kept:
            decided(grant)
        raise GrantError(barred, 403, keeps=bool(kept), lowered=grant if kept else None)
    _set_apart(scope, chosen if "images" in asked and "images" not in moved else own).update({key: value for key, value in asked.items() if key not in moved})
    put(scope)
    if moved:
        refused(grant, lowered=True)
    decided(grant)
    return grant


def add_datasets(data, user, gid, datasets, *, images_cap="on", most, called, seen=None):
    """More datasets for an allowed grant, which has none of them, at what Allow would have given each: Images ask (off under that cap), Values
    off. ``called``: ``{dataset: the name the agent is told}``."""
    grant = owned(data, user, gid)
    current(data, grant, seen)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    if len(grant["datasets"]) + len(datasets) > most:
        raise GrantError("too_many_datasets", 403)
    grant["datasets"] += datasets
    grant.setdefault("called", {}).update(called)
    grant["scopes"].update({dataset: {"images": default_images(images_cap), "values": False} for dataset in datasets})
    decided(grant)
    return grant


def set_every(data, user, gid, on, now, seen=None):
    """The rule "every dataset I can open here" for an allowed agent with a key: set or renewed (a raise), or switched off. What the user keeps out
    stays kept out for the next time. That it is offered here at all the caller asks (:func:`.every.offered`)."""
    grant = owned(data, user, gid)
    current(data, grant, seen, raises=on)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    if on and not grant.get("key"):
        raise GrantError("every_not_offered", 403)
    if on:
        grant["every"] = every.new(now, grant.get("every"))
    elif grant.get("every"):
        left = every.none(grant["every"])
        grant["every"] = left if left["out"] or left.get("apart") else None
    decided(grant)
    return grant


def keep_out(data, user, gid, rows):
    """The user keeps datasets out of the rule, also before it is set: ``rows`` as :func:`take_away` takes each of them. One given by name is taken
    away with it. All or none."""
    grant = owned(data, user, gid)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    if not grant.get("key"):
        raise GrantError("every_not_offered", 403)
    rule = grant.get("every") or every.none()
    if len(rule["out"]) + sum(known not in rule["out"] for _, known, *_ in rows) > every.MAX_OUT:
        raise GrantError("too_many_kept_out", 409)
    grant["every"] = rule
    for row in rows:
        take_away(data, user, gid, *row)
    return grant


def let_back(data, user, gid, meant, seen):
    """The way back for datasets kept out: ``meant``, their marks. All or none."""
    grant = owned(data, user, gid)
    current(data, grant, seen)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    rule = grant.get("every") or every.none()
    found = {of: row for row in rule["out"] for of in marks(grant, [row["path"]]).values() if of in meant}
    if len(found) != len(set(meant)):
        raise GrantError("dataset_not_in_grant", 404)
    for known in found.values():
        every.let_in(rule, known)
    decided(grant)
    return grant


def take_away(data, user, gid, entries, known, called, told):
    """The agent loses a dataset: ``entries``, what the grant calls it (none where it has it under the rule alone); ``told``: the name the
    agent is told now of each dataset of the grant (``datasets.names``). They are written down first, so that no other dataset gets the name of this one. ``known``: what it is known by
    (:func:`.every.identity`), ``called``: what the page called it; where the user ever set the rule for this agent, it stays out of it. It lowers, so it always applies."""
    grant = owned(data, user, gid)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    if not entries and not grant.get("every"):
        raise GrantError("dataset_not_in_grant", 404)
    called_so, once = grant.setdefault("called", {}), grant.setdefault("once_called", {})
    for entry, name in ((entry, told[entry]) for entry in grant["datasets"] if entry in told):          # of several, some are gone by now
        if called_so.setdefault(entry, name) != name:
            once.setdefault(name, entry)
    for entry in entries:
        grant["datasets"].remove(entry)
        grant["scopes"].pop(entry, None)
        for name in [called_so.pop(entry), *(name for name, stored in once.items() if stored == entry)]:
            once[name] = known["path"]
    if grant.get("every"):
        every.keep_out(grant["every"], known, called)
    decided(grant)
    return grant


def set_see_view(data, user, gid, see_view, seen=None):
    """The row's tick after Allow (``scope`` with ``{"see_view"}`` alone)."""
    grant = owned(data, user, gid)
    if not isinstance(see_view, bool):
        raise GrantError("bad_see_view", 400)
    current(data, grant, seen, raises=see_view and not grant["see_view"])
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    grant["see_view"] = see_view
    decided(grant)
    return grant


def _seen(grant, now) -> dict:
    return {a: t for a, t in (grant.get("seen") or {}).items() if now - t < SEEN_S}


def needs_touch(grant, address, now) -> bool:
    """Whether a use of this grant is worth writing: its last use is old, or this address was not recorded in the last minute. A caller
    that alternates addresses therefore writes once a minute for each, and at most ``MAX_SEEN`` of them."""
    if now - (grant.get("last_used_ts") or 0) >= TOUCH_S:
        return True
    seen = _seen(grant, now)
    return address not in seen and len(seen) < MAX_SEEN


def touch(grant, address, now):
    grant["last_used_ts"], grant["last_address"] = now, address
    seen = _seen(grant, now)
    if address in seen or len(seen) < MAX_SEEN:
        seen[address] = now
    grant["seen"] = seen
