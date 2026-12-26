"""Sphinx configuration for the AnnZarro documentation (Read the Docs)."""
from importlib.metadata import PackageNotFoundError, version as _version

project = "AnnZarro"
author = "Dominik J. Otto, Siddharth Baasri, Manu Setty"
copyright = "2026, Setty Lab, Fred Hutch Cancer Center"
try:
    release = _version("annzarro")
except PackageNotFoundError:
    release = "dev"
version = release

# The citation entries name the Zenodo concept DOI and the preprint DOI. Until a record exists they
# hold a placeholder token; refuse to build docs that would publish it (annzarro/tests/static/test_no_zenodo_placeholder.py
# guards the README and CITATION.cff the same way).
import re as _re
from pathlib import Path as _Path

_root = _Path(__file__).resolve().parent.parent
_token = _re.compile("ZENODO" + r"_[A-Z]+_RECID|PREPRINT" + r"_[A-Z_]*(?:DOI|TBD)[A-Z_]*|DOI" + r"_TBD")
_left = [f"{p.relative_to(_root)}" for p in [_root / "README.md", _root / "CITATION.cff",
                                               *sorted(_root.joinpath("docs").rglob("*.md"))]
         if p.exists() and _token.search(p.read_text(encoding="utf-8"))]
if _left:
    raise RuntimeError("DOI placeholder not filled in: " + ", ".join(_left))

import sys as _sys
_sys.path.insert(0, str(_Path(__file__).resolve().parent / "_tools"))

extensions = [
    "md_build",
    "agent_outputs",
    "schema_page",
    "mcp_page",
    "one_source",
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
    "sphinx.ext.extlinks",
    "sphinx_copybutton",
    "sphinx_design",
    "sphinxcontrib.bibtex",
]

# Every page also as plain Markdown beside its HTML, plus llms.txt and llms-full.txt at the docs root (docs/_tools/md_build.py).
# A page named here that the project does not have yet is left out with an info line, not a warning.
llms_txt_title = "AnnZarro"
llms_txt_summary = ("AnnZarro is a read-only, browser-based viewer for AnnData stored as zarr or h5ad. Its panel sets "
                    "(saved layouts of linked plots) can be written, checked and handed over by a script or an AI agent; "
                    "the agents page is the place to start.")
llms_txt_sections = [
    ("Agents", [
        ("agents", "How to write, check, render and hand over a panel set; the rules for working with dataset text"),
    ]),
    ("Reference", [
        ("reference/panel-schema", "Every panel type, config key, allowed value and data reference, generated from the app's own schema"),
        ("reference/cli", "Every command and flag"),
        ("reference/http-api", "The server's HTTP routes"),
        ("reference/mcp-tools", "The tools an agent calls at /mcp: arguments, answers, refusals and limits"),
        ("reference/deep-links", "The link format that opens a view"),
    ]),
]
# llms-full.txt: these pages, in this order, in one file
llms_full_docs = ["agents", "reference/panel-schema"]

# The paper's companion repository, pinned to one commit. {repro}`path` links a file, {repro-tree}`path` a directory.
REPRO_SHA = "9c416c624c2ba9effb7ea77488a029972fbf31f4"
extlinks = {
    "repro": (f"https://github.com/settylab/annzarro-reproducibility/blob/{REPRO_SHA}/%s", "%s"),
    "repro-tree": (f"https://github.com/settylab/annzarro-reproducibility/tree/{REPRO_SHA}/%s", "%s"),
}
extlinks_detect_hardcoded_links = False

myst_enable_extensions = ["colon_fence", "deflist", "dollarmath", "attrs_inline", "attrs_block",
                          "fieldlist", "substitution"]
myst_heading_anchors = 3

bibtex_bibfiles = ["references.bib"]
bibtex_default_style = "unsrt"
bibtex_reference_style = "author_year"

# The Python API reference (reference/python-api.md): the docstrings are Google style
napoleon_google_docstring = True
napoleon_numpy_docstring = False
autodoc_member_order = "bysource"
autodoc_typehints = "description"
autoclass_content = "both"

# Types that appear in signatures link to their own documentation; objects.inv of this
# site is published by the HTML build (Read the Docs serves it at /en/latest/objects.inv).
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "numpy": ("https://numpy.org/doc/stable/", None),
    "zarr": ("https://zarr.readthedocs.io/en/stable/", None),
    "anndata": ("https://anndata.scverse.org/en/stable/", None),
    "flask": ("https://flask.palletsprojects.com/en/stable/", None),
}

source_suffix = {".md": "markdown", ".rst": "restructuredtext"}
exclude_patterns = ["_build", "_tools", "_snippets", "design/auth-and-sharing.md", "Thumbs.db", ".DS_Store"]

html_theme = "furo"
html_title = "AnnZarro"
html_static_path = ["_static"]
html_css_files = ["custom.css"]
html_logo = "_static/logo.png"
html_favicon = "_static/favicon.png"
html_theme_options = {
    "source_repository": "https://github.com/settylab/annzarro/",
    "source_branch": "main",
    "source_directory": "docs/",
    "footer_icons": [
        {
            "name": "GitHub",
            "url": "https://github.com/settylab/annzarro",
            "html": '<svg stroke="currentColor" fill="currentColor" stroke-width="0" viewBox="0 0 16 16"><path fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"></path></svg>',
            "class": "",
        },
    ],
}
copybutton_prompt_text = r"\$ |>>> "
copybutton_prompt_is_regexp = True


def _changelog_with_unreleased(app, docname, source):
    """The Changelog page is CHANGELOG.md with the next release's section composed from changelog.d/."""
    if docname != "reference/changelog":
        return
    import importlib.util as _util
    root = _Path(__file__).resolve().parents[1]
    spec = _util.spec_from_file_location("changelog", root / "scripts" / "changelog.py")
    module = _util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source[0] = module.with_preview((root / "CHANGELOG.md").read_text(), root)


def setup(app):
    app.connect("source-read", _changelog_with_unreleased)
