"""The desktop view of the policy registry, for the Settings window (owner mode, ``desktop_owner``).

On a single-user desktop the registry is the same one, seen through a filter that ``admin/settings.py`` applies
when ``desktop_owner.is_owner_mode(app)`` (and nowhere else; the admin page of a login server is unchanged):

* **Shown keys.** Every key of the areas ``display``, ``outbound``, ``features``, ``data`` and ``limits``, except
  ``HIDDEN_NAMES`` (73 of 103). The areas ``panels`` and ``site`` are hidden whole. A hidden key is *refused*
  (``not_on_desktop``), not merely left out of the answer. ``decision`` answers ``None`` for a key whose area is in
  neither list, and the registry snapshot test (``test_desktop_policy.py``) fails on it, so a key added to the
  registry forces a decision here.
* **Choices.** ``CHOICES`` narrows an enum: ``dataset.refresh`` and ``dataset.panel_sets.write`` offer On and Off,
  because with login off there are no admins to offer the third value to. A PUT of a value that is not offered is
  refused ``not_on_desktop``; a value already stored (``admins``) is kept and left to the registry.
* **Words.** ``WORDS`` replaces ``label`` and ``description`` of the 15 keys of Plots, Privacy and Features with
  words for one person on their own computer (no "admin", "user" or "server"). The limits keep their technical text.
* **Memory budgets** are the ``config``-scope keys of ``limits``; they stay shown and read-only (the page marks
  every key whose scope is ``config`` as fixed).
"""

SHOWN_AREAS = ("display", "outbound", "features", "data", "limits")
HIDDEN_AREAS = ("panels", "site")
#: Hidden keys of the shown areas, by name: ``feature.remote_stores`` belongs to the Data sources page of a login
#: server; the five ``limit_request_*`` and ``max_requests*`` keys are gunicorn worker settings, which the desktop's
#: server does not use; ``read_user_share_percent`` divides a read budget between users.
HIDDEN_NAMES = (
    "feature.remote_stores",
    "limits.limit_request_field_size", "limits.limit_request_fields", "limits.limit_request_line",
    "limits.max_requests", "limits.max_requests_jitter", "limits.read_user_share_percent",
)
REFUSED = "not_on_desktop"
SENTENCE = "is not available in the desktop app"

ON_OFF = [{"id": "all", "label": "On"}, {"id": "off", "label": "Off"}]
CHOICES = {"dataset.refresh": ON_OFF, "dataset.panel_sets.write": ON_OFF}

WORDS = {
    "ui.defaults.point_size": (
        "Point size",
        "The size, in pixels, of the points of a new plot with few cells. A plot with many cells starts from this "
        "size and shrinks it automatically. A size you set on a plot is not changed."),
    "ui.defaults.point_opacity": (
        "Point opacity",
        "How solid the points of a new plot with few cells are, from nearly clear (0) to fully solid (1). A plot with "
        "many cells is never more opaque than this. An opacity you set on a plot is not changed."),
    "ui.defaults.auto_opacity_level": (
        "Automatic opacity level",
        "How opaque the points of a crowded plot are drawn when opacity is automatic. Higher is more opaque."),
    "ui.defaults.auto_size_scale": (
        "Automatic point size scale",
        "Scales the automatic point size of crowded plots. Plots with few points keep the point size above."),
    "outbound.allow_external": (
        "Gene Set Analysis may contact outside services",
        "Turn this off to keep gene set analysis entirely on this computer. It overrides the choices below."),
    "panel.gene-set.external_requests": (
        "Sending gene names",
        "Whether Gene Set Analysis may send the selected gene names to an outside service. On sends them without "
        "asking, Ask asks you first, Off never sends them (links still work), None never sends them and removes the "
        "links."),
    "panel.gene-set.links": (
        "Links to gene databases",
        "Whether Gene Set Analysis shows links that open other websites when you click them. Off removes the links."),
    "panel.gene-set.services": (
        "Outside services",
        "The outside services Gene Set Analysis may use. Each one receives the gene names you select, so only the "
        "ones listed here can be contacted."),
    "panel.gene-set.species_search": (
        "Species lookup",
        "Whether a species name you type may be looked up at NCBI Taxonomy and the ENA. No gene names are sent."),
    "datasets.text-search.enabled": (
        "Search descriptions and READMEs",
        "Lets you search the descriptions and READMEs of your datasets. Turning it off also stops AnnZarro from "
        "building the search index."),
    "ui.paste_focus.enabled": (
        "Paste to focus",
        "Pressing Ctrl+V or Cmd+V outside a text field sets the focused cell or gene from the text you copied, by "
        "the rules below."),
    "ui.paste_focus.rules": (
        "Paste to focus rules",
        "How pasted text names a cell or a gene: patterns with the named groups cell, gene and optionally dataset, "
        "tried in order; the first match wins. The default rule takes the whole text as one name."),
    "dataset.panel_sets.offer_default": (
        "Offer a dataset's default panel set",
        "Whether the default panel set stored in a dataset is offered when you open the dataset. Nothing opens by "
        "itself. Off keeps the stored sets in Load Panel Set but never offers one."),
    "dataset.panel_sets.write": (
        "Save panel sets into datasets",
        "Whether you can save panel sets inside a dataset file. On lets AnnZarro change your dataset files, which it "
        "otherwise never does; a save interrupted at the wrong moment (a crash, a power cut, a full disk) can leave "
        "the stored sets unreadable until annzarro store repair is run, with the expression data intact. Off makes "
        "your datasets read-only."),
    "dataset.refresh": (
        "Refresh dataset button",
        "Whether the Refresh dataset button is shown. Refresh reads a dataset from disk again, for when its files "
        "changed while it was open. AnnZarro keeps checking for changes by itself."),
}


def decision(key):
    """``"shown"``, ``"hidden"`` or ``None`` (no decision yet: the registry snapshot test fails on it)."""
    if key.name in HIDDEN_NAMES or key.area in HIDDEN_AREAS:
        return "hidden"
    return "shown" if key.area in SHOWN_AREAS else None


def is_shown(registry, name):
    key = registry.get(name)
    return key is not None and decision(key) == "shown"


def refusals(registry, changes):
    """``{name: "not_on_desktop"}`` for each change to a key, or to a choice, the desktop does not offer.

    An unknown name is left to the registry (``unknown_key``); a reset (``None``) of a shown key is always allowed."""
    out = {}
    for name, value in changes.items():
        key = registry.get(name)
        if key is None:
            continue
        if decision(key) != "shown":
            out[name] = REFUSED
        elif name in CHOICES and value is not None and value not in {c["id"] for c in CHOICES[name]}:
            out[name] = REFUSED
    return out


def _entry(registry, entry):
    name = entry["name"]
    if name in WORDS:
        entry = {**entry, "label": WORDS[name][0], "description": WORDS[name][1]}
    if name in CHOICES:
        entry = {**entry, "type": {**entry["type"], "choices": [dict(c) for c in CHOICES[name]]}}
    return entry


def apply(registry, view):
    """The desktop form of a server view (``admin/settings._server_view``): only the shown keys, with the
    desktop words and choices; issues about hidden keys are dropped (unknown names stay, they are not in the registry)."""
    keys = [_entry(registry, e) for e in view["keys"] if is_shown(registry, e["name"])]
    issues = [i for i in view["issues"] if registry.get(i["name"]) is None or is_shown(registry, i["name"])]
    return {**view, "keys": keys, "issues": issues}
