"""A Sphinx extension: ``docs/reference/panel-schema.md``, generated from the app's own schema when the docs are built.

The page is the panel format of the app, as ``annzarro panel-sets schema --markdown`` prints it: every panel type, each
configuration key with its kind, default and meaning, the Plot Options of the plot panels, the data reference grammar
and the limits. The source is ``static/js/panels/panel-schema.json`` (itself generated from the panel descriptors), read
through ``annzarro.agent.schema``; nothing here is typed twice, so the page cannot drift from the code. The file is
written into the source tree at ``builder-inited`` and is not tracked (``docs/.gitignore``); it is rewritten only when
its text changed, so an incremental build stays incremental.
"""
from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
TARGET = DOCS / "reference" / "panel-schema.md"

HEADER = """\
# Panel schema

<!-- Generated at build time by docs/_tools/schema_page.py from static/js/panels/panel-schema.json. Do not edit. -->

Every panel type of a panel set, with each configuration key, its kind, default and meaning, as the app itself reads
them. This page is generated from the schema file the app ships (`static/js/panels/panel-schema.json`), the same file
`annzarro panel-sets schema` prints and `annzarro panel-sets check` tests a set against, so it cannot disagree with
either. For how to use it, read {doc}`../agents`; for the link that carries a set, {doc}`deep-links`.

A key the schema marks *(written by the app, not by authors)* is saved with a view and read back, but should not be
written by hand. A default of *none* means the key is absent until set.

"""


def render() -> str:
    from annzarro.agent.schema import panel_schema_markdown

    body = panel_schema_markdown().split("\n")
    if body and body[0].startswith("# "):          # the schema text's own title: this page has its own
        body = body[1:]
    return HEADER + "\n".join(body).strip() + "\n"


def write_page(app=None):
    text = render()
    if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
        TARGET.write_text(text, encoding="utf-8")


def setup(app):
    app.connect("builder-inited", write_page)
    return {"parallel_read_safe": True, "parallel_write_safe": True, "version": "1"}
