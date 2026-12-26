"""A Sphinx extension: every page of the HTML build also as plain Markdown, plus ``llms.txt`` and ``llms-full.txt``.

    extensions = [..., "md_build"]        # docs/conf.py puts docs/_tools on sys.path

For each page ``x/y.html`` the build writes ``x/y.md`` beside it: the resolved document tree (cross-references
already turned into links, directives and roles already run) written as Markdown that needs no MyST to read, so a
model or a script can take a page without parsing HTML. At the docs root it writes

``llms.txt``       a short index (title, one-line summary, links to the pages in ``llms_txt_sections``);
``llms-full.txt``  the pages in ``llms_full_docs`` one after another, in one file.

The app serves neither: a deployment is not the documentation. Nothing here needs a dependency beyond Sphinx and
docutils, which the docs build already has. A page listed in the two settings but absent from the project is
reported at info level and left out: the lane that adds it also adds it to the page tree.

Settings (``conf.py``):

``llms_txt_title``, ``llms_txt_summary``   the first two lines of ``llms.txt``;
``llms_txt_sections``                      ``[(section title, [(docname, one-line description), ...]), ...]``;
``llms_full_docs``                         ``[docname, ...]``.
"""
from __future__ import annotations

import os
import posixpath
import re
from typing import List, Optional

from docutils import nodes
from sphinx import addnodes
from sphinx.util import logging

logger = logging.getLogger(__name__)

_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_ADMONITION_TITLES = {
    "note": "Note", "warning": "Warning", "tip": "Tip", "important": "Important", "caution": "Caution",
    "danger": "Danger", "error": "Error", "hint": "Hint", "attention": "Attention", "seealso": "See also",
}


class Writer:
    """Turn one resolved doctree into Markdown. Unknown nodes fall back to their children, so nothing is lost."""

    def __init__(self, builder, docname: str):
        self.builder = builder
        self.docname = docname
        self.depth = 0

    # ---- links ------------------------------------------------------------------------------------------------
    def _href(self, uri: str) -> str:
        if not uri or _SCHEME.match(uri):
            return uri
        path, hash_, frag = uri.partition("#")
        if path.endswith(".html"):
            path = path[:-5] + ".md"
        return path + hash_ + frag

    def _image(self, uri: str) -> str:
        # the environment knows every picture; the builder learns of a page's only after the page was resolved
        if uri not in self.builder.env.images:
            return uri
        name = self.builder.env.images[uri][1]
        here = posixpath.dirname(self.docname)
        return posixpath.relpath(posixpath.join("_images", name), here or ".")

    # ---- inline -----------------------------------------------------------------------------------------------
    def inline(self, node) -> str:
        out: List[str] = []
        for child in node.children:
            out.append(self._inline_node(child))
        return "".join(out)

    def _inline_node(self, node) -> str:
        if isinstance(node, nodes.Text):
            return str(node)
        if isinstance(node, nodes.literal):
            text = node.astext()
            fence = "``" if "`" in text else "`"
            return f"{fence}{text}{fence}"
        if isinstance(node, nodes.strong):
            return f"**{self.inline(node)}**"
        if isinstance(node, (nodes.emphasis, nodes.title_reference)):
            return f"*{self.inline(node)}*"
        if isinstance(node, addnodes.download_reference) and "filename" in node:      # before `reference`, which it also is
            here = posixpath.dirname(self.docname)
            return f"[{self.inline(node)}]({posixpath.relpath(posixpath.join('_downloads', node['filename']), here or '.')})"
        if isinstance(node, nodes.reference):
            text = self.inline(node) or node.get("name", "")
            if "refuri" in node:
                return f"[{text}]({self._href(node['refuri'])})"
            if "refid" in node:
                return f"[{text}](#{node['refid']})"
            return text
        if isinstance(node, nodes.image):
            return f"![{node.get('alt', '')}]({self._image(node['uri'])})"
        if isinstance(node, nodes.math):
            return f"${node.astext()}$"
        if isinstance(node, nodes.raw):
            return ""
        if isinstance(node, (nodes.target, nodes.substitution_definition, addnodes.index, nodes.comment)):
            return ""
        if isinstance(node, nodes.footnote_reference):
            return f"[{node.astext()}]"
        if isinstance(node, nodes.Element):
            return self.inline(node)
        return node.astext()

    # ---- blocks -----------------------------------------------------------------------------------------------
    def blocks(self, node) -> List[str]:
        out: List[str] = []
        pending_inline: List[str] = []

        def flush():
            text = "".join(pending_inline).strip()
            if text:
                out.append(text)
            pending_inline.clear()

        for child in node.children:
            if self._is_inline(child):
                pending_inline.append(self._inline_node(child))
                continue
            flush()
            out.extend(self.block(child))
        flush()
        return out

    @staticmethod
    def _is_inline(node) -> bool:
        return isinstance(node, (nodes.Text, nodes.literal, nodes.emphasis, nodes.strong, nodes.reference,
                                 nodes.title_reference, nodes.math, nodes.footnote_reference,
                                 addnodes.pending_xref, nodes.inline, nodes.image, addnodes.download_reference,
                                 nodes.abbreviation, nodes.subscript, nodes.superscript, nodes.generated)) \
            and not isinstance(node, nodes.figure)

    def block(self, node) -> List[str]:
        if isinstance(node, nodes.section):
            return self._section(node)
        if isinstance(node, nodes.paragraph):
            return [self.inline(node).strip()]
        if isinstance(node, nodes.literal_block):
            lang = node.get("language", "") or ""
            lang = "" if lang in ("default", "none", "text") else lang
            text = node.astext().rstrip("\n")
            fence = "````" if "```" in text else "```"
            return [f"{fence}{lang}\n{text}\n{fence}"]
        if isinstance(node, nodes.bullet_list):
            return [self._list(node, ordered=False)]
        if isinstance(node, nodes.enumerated_list):
            return [self._list(node, ordered=True)]
        if isinstance(node, nodes.definition_list):
            return [self._definitions(node)]
        if isinstance(node, nodes.table):
            return self._table(node)
        if isinstance(node, nodes.block_quote):
            return [self._quote(self.blocks(node))]
        if isinstance(node, nodes.Admonition):
            return [self._admonition(node)]
        if isinstance(node, nodes.figure):
            return self._figure(node)
        if isinstance(node, nodes.image):
            return [self._inline_node(node)]
        if isinstance(node, nodes.line_block):
            return ["  \n".join(self.inline(line) if isinstance(line, nodes.line) else line.astext()
                                for line in node.children)]
        if isinstance(node, nodes.rubric):
            return [f"**{self.inline(node)}**"]
        if isinstance(node, nodes.transition):
            return ["---"]
        if isinstance(node, (nodes.comment, nodes.target, nodes.raw, nodes.substitution_definition,
                             nodes.system_message, addnodes.index, nodes.pending, nodes.topic)):
            return []
        if isinstance(node, addnodes.desc_signature):
            return [f"**`{node.astext().strip()}`**"]
        if isinstance(node, nodes.Element):
            return self.blocks(node)
        text = node.astext().strip()
        return [text] if text else []

    def _section(self, node) -> List[str]:
        self.depth += 1
        try:
            out: List[str] = []
            for child in node.children:
                if isinstance(child, nodes.title):
                    out.append(f"{'#' * min(self.depth, 6)} {self.inline(child).strip()}")
                else:
                    out.extend(self.block(child) if not self._is_inline(child) else [self._inline_node(child)])
            return out
        finally:
            self.depth -= 1

    def _list(self, node, ordered: bool) -> str:
        lines: List[str] = []
        start = node.get("start", 1) if ordered else 1
        for i, item in enumerate(node.children):
            marker = f"{start + i}. " if ordered else "- "
            body = "\n\n".join(self.blocks(item)).split("\n")
            pad = " " * len(marker)
            lines.append(marker + body[0])
            lines.extend((pad + line) if line else "" for line in body[1:])
        return "\n".join(lines)

    def _definitions(self, node) -> str:
        parts = []
        for item in node.children:
            term = " / ".join(self.inline(t).strip() for t in item.children if isinstance(t, nodes.term))
            defn = [d for d in item.children if isinstance(d, nodes.definition)]
            body = "\n\n".join(b for d in defn for b in self.blocks(d)).split("\n")
            parts.append(f"**{term}**\n\n" + "\n".join(("  " + line) if line else "" for line in body))
        return "\n\n".join(parts)

    def _table(self, node) -> List[str]:
        out: List[str] = []
        for child in node.children:
            if isinstance(child, nodes.title):
                out.append(f"**{self.inline(child).strip()}**")
        for tgroup in node.findall(nodes.tgroup):
            head: List[List[str]] = []
            body: List[List[str]] = []
            for section, rows in ((n, [r for r in n.children if isinstance(r, nodes.row)])
                                  for n in tgroup.children if isinstance(n, (nodes.thead, nodes.tbody))):
                target = head if isinstance(section, nodes.thead) else body
                for row in rows:
                    target.append([self._cell(e) for e in row.children])
            width = max((len(r) for r in head + body), default=0)
            if not width:
                continue
            header = head[0] if head else [""] * width
            lines = ["| " + " | ".join(header + [""] * (width - len(header))) + " |",
                     "|" + "|".join(["---"] * width) + "|"]
            for row in head[1:] + body:
                lines.append("| " + " | ".join(row + [""] * (width - len(row))) + " |")
            out.append("\n".join(lines))
        return out

    def _cell(self, entry) -> str:
        text = " ".join(b.replace("\n", " ") for b in self.blocks(entry))
        return text.replace("|", "\\|")

    def _quote(self, blocks: List[str]) -> str:
        return "\n".join(("> " + line) if line else ">" for line in "\n\n".join(blocks).split("\n"))

    def _admonition(self, node) -> str:
        name = node.__class__.__name__.lower()
        title = _ADMONITION_TITLES.get(name)
        kids = list(node.children)
        if kids and isinstance(kids[0], nodes.title):
            title = self.inline(kids[0]).strip()
            kids = kids[1:]
        probe = nodes.Element()
        probe.children = kids
        body = self.blocks(probe)
        if title:
            body = [f"**{title}.**"] + body if len(body) != 1 else [f"**{title}.** {body[0]}"]
        return self._quote(body)

    def _figure(self, node) -> List[str]:
        out: List[str] = []
        caption: List[str] = []
        for child in node.children:
            if isinstance(child, nodes.image):
                out.append(self._inline_node(child))
            elif isinstance(child, nodes.caption):
                caption.append(self.inline(child).strip())
            elif isinstance(child, nodes.legend):
                caption.extend(self.blocks(child))
        out.extend(f"*{c}*" if len(caption) == 1 else c for c in caption)
        return out

    def render(self, doctree) -> str:
        text = "\n\n".join(b for b in self.blocks(doctree) if b.strip())
        return re.sub(r"\n{3,}", "\n\n", text).rstrip() + "\n"


# ---- the build ------------------------------------------------------------------------------------------------
def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _on_doctree_resolved(app, doctree, docname):
    if app.builder.format != "html":
        return
    text = Writer(app.builder, docname).render(doctree)
    _write(os.path.join(app.outdir, docname + ".md"), text)


def _base_url(app) -> str:
    base = app.config.html_baseurl or os.environ.get("READTHEDOCS_CANONICAL_URL") or "https://annzarro.readthedocs.io/en/latest/"
    return base if base.endswith("/") else base + "/"


def _title(app, docname: str) -> str:
    return app.env.titles[docname].astext() if docname in app.env.titles else docname


def _on_build_finished(app, exception):
    if exception or app.builder.format != "html":
        return
    base = _base_url(app)
    lines = [f"# {app.config.llms_txt_title}", "", f"> {app.config.llms_txt_summary}", ""]
    for section, entries in app.config.llms_txt_sections:
        kept = []
        for docname, blurb in entries:
            if docname not in app.env.found_docs:
                logger.info("llms.txt: %s is not in this project; left out", docname)
                continue
            kept.append(f"- [{_title(app, docname)}]({base}{docname}.md): {blurb}")
        if kept:
            lines += [f"## {section}", "", *kept, ""]
    _write(os.path.join(app.outdir, "llms.txt"), "\n".join(lines).rstrip() + "\n")

    full: List[str] = [f"# {app.config.llms_txt_title}: full text", "",
                       f"> {app.config.llms_txt_summary}", ""]
    for docname in app.config.llms_full_docs:
        if docname not in app.env.found_docs:
            logger.info("llms-full.txt: %s is not in this project; left out", docname)
            continue
        # read here, not collected on doctree-resolved: an incremental build resolves only the pages it rewrote
        text = Writer(app.builder, docname).render(app.env.get_and_resolve_doctree(docname, app.builder))
        full += [f"<!-- {base}{docname}.md -->", "", text.rstrip(), ""]
    _write(os.path.join(app.outdir, "llms-full.txt"), "\n".join(full).rstrip() + "\n")


def setup(app) -> Optional[dict]:
    app.add_config_value("llms_txt_title", "AnnZarro", "html")
    app.add_config_value("llms_txt_summary", "", "html")
    app.add_config_value("llms_txt_sections", [], "html")
    app.add_config_value("llms_full_docs", [], "html")
    app.connect("doctree-resolved", _on_doctree_resolved)
    app.connect("build-finished", _on_build_finished)
    return {"parallel_read_safe": True, "parallel_write_safe": True, "version": "1"}
