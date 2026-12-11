"""The scan behind test_host_words.py: string literals of the server and core files that contain a word the desktop app must not say."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
#: the words the desktop app never says about itself (design-091-desktop-words.md)
BANNED = re.compile(r"\b(servers?|upload\w*|host(ed|s)?|remote)\b", re.I)
#: the files whose messages reach the desktop app's user: the ones this change put through the table
SCANNED = (
    "annzarro/core/dataset_panel_sets.py", "annzarro/core/gene_score.py", "annzarro/core/name_index.py", "annzarro/core/process_file.py",
    "annzarro/core/read_guard.py", "annzarro/core/remote.py", "annzarro/core/subset.py", "annzarro/core/zarr_reader.py",
    "annzarro/server/access.py", "annzarro/server/confinement.py", "annzarro/server/core.py", "annzarro/server/dataset_sets_policy.py",
    "annzarro/server/routes/compute_stream.py", "annzarro/server/routes/dataset_folders.py", "annzarro/server/session_quota.py",
)
LOGGERS = {"debug", "info", "warning", "error", "exception", "critical", "log"}


def _parents(tree):
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            child._up = node
    return tree


def _inside_call(node, names):
    while hasattr(node, "_up"):
        node = node._up
        if isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name in names:
                return True
    return False


def _docstring(node):
    up = getattr(node, "_up", None)
    return isinstance(up, ast.Expr) and isinstance(getattr(up, "_up", None), (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))


def findings(rel):
    """``[(line, text)]``: banned words in a literal that is not a docstring, a log line, inside ``webonly(...)`` or ``hw(...)``."""
    tree = _parents(ast.parse((ROOT / rel).read_text(encoding="utf-8")))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and BANNED.search(node.value):
            if _docstring(node) or _inside_call(node, {"webonly", "hw"} | LOGGERS):
                continue
            out.append((node.lineno, node.value.strip()[:90]))
    return out
