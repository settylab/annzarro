"""A Sphinx extension: the agent pages take what the code owns from the code (design 0.10.0, one source of truth, lane H).

Every generator below is a plain function that returns Markdown (or a value); ``annzarro/tests/static/test_docs_name_what_exists.py``
calls them without Sphinx, and the directives and roles of ``setup`` only hand their text to the page. Nothing is typed twice:

``{finding-table} check|render``   the finding tables of ``annzarro.agent.check`` and ``annzarro.agent.render`` (code, level, meaning, what to do)
``{panel-types-table}``            the panel types: prefix, label and summary of the schema
``{call-budgets}``                 the table of call budgets of ``annzarro.server.agent.limits.BUDGETS``
``{agent-settings}``               the ``agent.*`` settings of the policy registry (key, default, allowed, meaning)
``{cli-usage} panel-sets check``   the usage line of that command, from the argparse parser of ``annzarro.cli``
``{limit}`proposal_form.DESCRIPTION_CHARS```   a named constant: ``module.NAME`` (``annzarro.server.agent`` then ``annzarro.agent``),
                                    ``schema:nameChars`` (a limit of the panel schema) or ``setting:agent.owner_max_age_h`` (a setting's
                                    default); then transforms: ``|/60`` divides (an exact division only), ``|whole`` prints a whole float without its point, ``|words`` spells a small number
``{names}`panel-types```           the panel types (``reserved-types``: the reserved names), each in code font

A bare number in an agent page that equals one of ``REGISTERED`` is a failure of the test; write the role instead.
"""
from __future__ import annotations

import argparse
import importlib
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DOCS = Path(__file__).resolve().parent.parent
ROOT = DOCS.parent
PAGES = ("agents.md", "user-guide/agents.md")      # the agent pages: check 12 reads these

_WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
          "nineteen twenty").split()
_MODULE_PATH = ("annzarro.server.agent", "annzarro.agent")


# ------------------------------------------------------------------------------------------------ numbers

def limit_value(spec: str) -> Any:
    """The value a ``{limit}`` role names, before its transforms. Raises ``KeyError`` for a name that does not exist."""
    name = spec.split("|", 1)[0].strip()
    if name.startswith("schema:"):
        from annzarro.agent.schema import panel_schema
        return panel_schema()["document"]["limits"][name[len("schema:"):]]
    if name.startswith("setting:"):
        from annzarro.server.policy import agents
        return agents.setting({}, name[len("setting:"):])
    module_name, _, attr = name.rpartition(".")
    for prefix in _MODULE_PATH:
        try:
            module = importlib.import_module(f"{prefix}.{module_name}")
        except ImportError:
            continue
        if hasattr(module, attr):
            return getattr(module, attr)
    raise KeyError(f"no constant {name!r} in {' or '.join(_MODULE_PATH)}")


def limit_text(spec: str) -> str:
    """The text a ``{limit}`` role prints."""
    value = limit_value(spec)
    for step in [s.strip() for s in spec.split("|")[1:]]:
        if step.startswith("/"):
            divisor = int(step[1:])
            if value % divisor:
                raise ValueError(f"{spec}: {value} is not a whole number of {divisor}s")
            value //= divisor
        elif step == "whole":
            if value != int(value):
                raise ValueError(f"{spec}: {value} is not a whole number")
            value = int(value)
        elif step == "words":
            value = _WORDS[value] if isinstance(value, int) and 0 <= value < len(_WORDS) else value
        else:
            raise ValueError(f"{spec}: unknown step {step!r}")
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else str(value)


#: The numbers the agent pages must take from the code: (the role's name, how a bare number reads in prose; ``{n}`` is the number).
REGISTERED: Tuple[Tuple[str, str], ...] = (
    ("schema:nameChars", r"{n} characters"),
    ("schema:descriptionChars", r"{n} characters"),
    ("schema:openPanelsWarn", r"{n} panels"),
    ("levels.MAX_UNASKED_PANELS", r"{n} panels"),
    ("check.MAX_ALLOWED", r"at most {n}\b"),
    ("check.MAX_CHARS", r"at {n} characters"),
    ("check.MAX_FINDINGS_PER_CODE", r"{n} times"),
    ("proposal_form.DESCRIPTION_LINES", r"{n} lines"),
    ("proposal_form.REASON_CHARS", r"at most {n}\b"),
    ("grants.TOKEN_DAYS", r"{n} days"),
    ("grants.IDLE_DAYS", r"{n} days"),
    ("visitors.STAY_S|/3600", r"{n} hours"),
    ("grants.SESSION_HOURS", r"{n} hours"),
    ("setting:agent.owner_max_age_h|/24", r"{n} days"),
    ("setting:agent.owner_idle_h", r"{n} hours"),
    ("setting:agent.http_max_age_h", r"{n} hours"),
    ("setting:agent.http_idle_h", r"{n} hours"),
    ("handoff.IDLE_STOP_MIN|/60", r"{n} hours"),
    ("wait.WAIT_MAX_S", r"{n} seconds"),
    ("proposal_form.EXPIRES_S|/60", r"{n} minutes"),
    ("pairing.TTL_S|/60", r"{n} minutes"),
    ("pairing.TTL_S|/60|words", r"{n} minutes"),
    ("pairing.LENGTH", r"{n} letters"),
    ("pairing.LENGTH|words", r"{n} letters"),
    ("render.DEFAULT_WINDOW", r"{n}"),
    ("render.DEFAULT_TIMEOUT_S", r"default {n}\b"),
    ("plotspec.answer.MAX_ANSWER_BYTES|/1024", r"{n} KiB"),
    ("plotspec.answer.NUMBERS_BUDGET_S|whole", r"{n} seconds"),
)


def _forms(shown: str) -> List[str]:
    """The ways a page can write a value: as printed, unformatted (2000 for 2,000), and ``1440 by 900`` for ``1440x900``."""
    forms = [shown]
    if re.fullmatch(r"\d{1,3}(,\d{3})+", shown):
        forms.append(shown.replace(",", ""))
    if re.fullmatch(r"\d+x\d+", shown):
        forms.append(shown.replace("x", " by "))
    return forms


def bare_numbers(text: str) -> List[Tuple[int, str, str]]:
    """``(line, number as printed, role to use)`` for each place a page writes a registered limit as a bare number.

    Fenced code blocks (their lines are commands and outputs) are not read, and neither is the text of a role (``{limit}`...``). A number is
    found as printed (``2,000``), unformatted (``2000``), as ``1440 by 900`` and spelt (``ten``); one word may stand between it and its unit
    (``24 open panels``). A ``REGISTERED`` entry that does not resolve raises ``KeyError``: a renamed constant must not drop its check."""
    found = []
    fenced = False
    values = [(spec, shape, limit_text(spec)) for spec, shape in REGISTERED]
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        prose = re.sub(r"\{(?:limit|names)\}`[^`]*`", "", line)
        for spec, shape, shown in values:
            gap = "" if "at most" in shape else "(?: [a-z]+)?"
            for form in _forms(shown):
                digits = form[:1].isdigit()
                core = (r"(?<![\d,.])" + re.escape(form) + r"(?![\d,]|\.\d)") if digits else r"\b" + re.escape(form) + r"\b"
                pattern = shape.replace("{n} ", "{n}" + gap + " ").replace("{n}", core)
                if re.search(pattern, prose, re.I):
                    found.append((number, shown, spec))
                    break
    return found


# ------------------------------------------------------------------------------------------------ tables

def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def finding_table_md(which: str) -> str:
    """The finding table of ``check`` or ``render`` as a Markdown table."""
    if which == "check":
        from annzarro.agent import check
        rows = []
        for row in check.FINDING_ROWS:
            codes = ", ".join(f"`{c}`" for c in row.codes)
            level = row.levels[0] if len(set(row.levels)) == 1 else ", ".join(row.levels)
            rows.append(f"| {codes} | {level} | {_cell(row.meaning)} | {_cell(row.todo)} |")
        head = "| Code | Level | Meaning | What to do |\n|---|---|---|---|"
    elif which == "render":
        from annzarro.agent import render
        rows = [f"| `{r.code}` | {r.level} | {_cell(r.meaning)} | {_cell(r.todo)} |" for r in render.FINDING_TABLE]
        head = "| Finding | Level | Meaning | What to do |\n|---|---|---|---|"
    else:
        raise ValueError(f"finding-table takes check or render, not {which!r}")
    return head + "\n" + "\n".join(rows) + "\n"


def panel_types_table_md() -> str:
    from annzarro.agent.schema import panel_schema
    rows = [f"| `{name}` | {_cell(entry['label'])} | {_cell(entry['summary'])} |" for name, entry in panel_schema()["panelTypes"].items()]
    return "| Type prefix | Panel | What it is for |\n|---|---|---|\n" + "\n".join(rows) + "\n"


def budgets_table_md() -> str:
    # each tool says its own budget when its module is imported: the table is whole only after the modules that register tools are
    from annzarro.server.agent import limits, proposal_tools, tools  # noqa: F401
    rows = [f"| `{name}` | {b.per_minute} | {', '.join('`' + t.replace(':stats', ' with stats') + '`' for t in b.tools)} |"
            for name, b in limits.BUDGETS.items()]
    return "| Budget | A minute | Calls |\n|---|---|---|\n" + "\n".join(rows) + "\n"


def _default_text(key) -> str:
    if callable(key.default):
        with_login, without = key.default_value({"auth_enabled": True}), key.default_value({})
        return f"`{with_login}` with sign-in, `{without}` without" if with_login != without else f"`{without}`"
    value = key.default_value({})
    if value == "":
        return "not set"
    return "`" + (str(value).lower() if isinstance(value, bool) else str(value)) + "`"


def _allowed_text(key) -> str:
    kind = key.type.kind
    if kind == "bool":
        return "`true` or `false`"
    if kind == "enum":
        return ", ".join(f"`{i}`" for i in key.type.ids)
    if kind == "int":
        return f"{key.type.min} to {key.type.max}"
    if kind == "text":
        return f"text of at most {key.type.max_length} characters"
    return kind


def settings_table_md() -> str:
    from annzarro.server.policy import REGISTRY, agents
    from annzarro.server.policy.registry import policy_guide
    rows = []
    for name in (agents.KEY, *agents.SETTINGS):
        key = REGISTRY.get(name)
        anchor = policy_guide(name).split("#", 1)[1]
        rows.append(f"| `{name.split('.', 1)[1]}` | {_default_text(key)} | {_allowed_text(key)} | {_cell(key.description)} "
                    f"({{ref}}`{name} <{anchor}>`) |")
    return "| Key | Default | Allowed | Meaning |\n|---|---|---|---|\n" + "\n".join(rows) + "\n"


# ------------------------------------------------------------------------------------------------ the command line

_PARSER: Optional[argparse.ArgumentParser] = None


def cli_parser() -> argparse.ArgumentParser:
    """The real parser tree of ``annzarro`` (``annzarro.cli.build_parser``): built, never run."""
    global _PARSER
    if _PARSER is None:
        import os
        saved = sys.argv
        sys.argv = ["annzarro"]                  # the parser's prog is taken from it
        try:
            from annzarro import cli
            _PARSER = cli.build_parser()
        finally:
            sys.argv = saved
    return _PARSER


def _sub(parser: argparse.ArgumentParser, word: str) -> argparse.ArgumentParser:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction) and word in action.choices:
            return action.choices[word]
    raise KeyError(f"annzarro has no command {word!r}")


def parser_of(command: str) -> argparse.ArgumentParser:
    parser = cli_parser()
    for word in command.split():
        parser = _sub(parser, word)
    return parser


def all_options() -> set:
    """Every option string (``--yes``) of every command."""
    found = set()

    def walk(parser):
        for action in parser._actions:
            found.update(s for s in action.option_strings if s.startswith("--"))
            if isinstance(action, argparse._SubParsersAction):
                for child in action.choices.values():
                    walk(child)
    walk(cli_parser())
    return found


def usage_text(command: str) -> str:
    """``annzarro panel-sets check [--json] ... DATASET SET``: argparse's own usage of ``command``, without ``-h``."""
    import os
    saved = os.environ.get("COLUMNS")
    os.environ["COLUMNS"] = "110"
    try:
        text = parser_of(command).format_usage()
    finally:
        if saved is None:
            os.environ.pop("COLUMNS", None)
        else:
            os.environ["COLUMNS"] = saved
    text = re.sub(r"\[-h\]\s*", "", text.replace("usage: ", "", 1))
    first, *rest = text.rstrip().split("\n")
    return "\n".join([first] + ["    " + line.strip() for line in rest]) + "\n"


def names_text(kind: str) -> List[str]:
    import json
    entries = json.loads((ROOT / "static" / "js" / "panels" / "panel-types.json").read_text(encoding="utf-8"))
    if kind == "panel-types":
        return [e["type"] for e in entries if not e.get("reserved")]
    if kind == "reserved-types":
        return [e["type"] for e in entries if e.get("reserved")]
    raise ValueError(f"names takes panel-types or reserved-types, not {kind!r}")


def names_parts(kind: str) -> List[Tuple[str, bool]]:
    """``[(text, is a name)]``: the names with their separators, ", " between them and " and " before the last of the reserved ones."""
    items, parts = names_text(kind), []
    for i, item in enumerate(items):
        if i:
            parts.append((" and " if kind == "reserved-types" and i == len(items) - 1 else ", ", False))
        parts.append((item, True))
    return parts


def names_phrase(kind: str) -> str:
    return "".join(text for text, _ in names_parts(kind))


# ------------------------------------------------------------------------------------------------ Sphinx

def setup(app):
    from docutils import nodes
    from docutils.parsers.rst import Directive
    from sphinx.util.docutils import SphinxDirective

    class Generated(SphinxDirective):
        has_content = False
        required_arguments = 0
        optional_arguments = 1
        final_argument_whitespace = True

        def text(self) -> str:
            raise NotImplementedError

        def run(self):
            from docutils.statemachine import StringList
            container = nodes.container()
            lines = self.text().rstrip("\n").split("\n")
            self.state.nested_parse(StringList(lines, source=self.get_source_info()[0]), self.content_offset, container)
            return container.children

    def make(name, fn):
        cls = type(name, (Generated,), {"text": lambda self: fn(self.arguments[0] if self.arguments else "")})
        return cls

    app.add_directive("finding-table", make("FindingTable", finding_table_md))
    app.add_directive("panel-types-table", make("PanelTypesTable", lambda _a: panel_types_table_md()))
    app.add_directive("call-budgets", make("CallBudgets", lambda _a: budgets_table_md()))
    app.add_directive("agent-settings", make("AgentSettings", lambda _a: settings_table_md()))

    class CliUsage(Directive):
        required_arguments = 1
        final_argument_whitespace = True

        def run(self):
            block = nodes.literal_block(usage_text(self.arguments[0]), usage_text(self.arguments[0]))
            block["language"] = "text"
            return [block]

    app.add_directive("cli-usage", CliUsage)

    def limit_role(name, rawtext, text, lineno, inliner, options=None, content=None):
        try:
            return [nodes.Text(limit_text(text))], []
        except (KeyError, ValueError, ImportError) as exc:
            msg = inliner.reporter.error(f"limit role: {exc}", line=lineno)
            return [inliner.problematic(rawtext, rawtext, msg)], [msg]

    def names_role(name, rawtext, text, lineno, inliner, options=None, content=None):
        out: List[Any] = []
        for item, is_name in names_parts(text.strip()):
            out.append(nodes.literal(item, item) if is_name else nodes.Text(item))
        return out, []

    app.add_role("limit", limit_role)
    app.add_role("names", names_role)
    return {"parallel_read_safe": False, "parallel_write_safe": False, "version": "1"}
