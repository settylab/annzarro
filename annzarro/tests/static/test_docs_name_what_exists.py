"""Check 12 of the one-source design (`docs-name-what-exists`), and the finding tables the agent pages print.

The agent pages (``docs/agents.md``, ``docs/user-guide/agents.md``) name tools, flags, settings, finding codes and panel keys in code
font. A name that is none of them is a drift: the code changed and the page did not, or the page was written from memory. A number that
equals a registered limit is written with the ``{limit}`` role, never typed (``docs/_tools/one_source.py``).

No CI job needs a browser here: the generators of ``one_source.py`` are plain functions, called as ``test_docs_mcp.py`` calls the tool page's.
Words that name something no code owns (a field of a JSON answer, a term of the page) are in ``docs_words_allowlist.txt`` with where they
are defined; a word that stops being used there is a failure too.
"""
import ast
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"
ALLOW = Path(__file__).with_name("docs_words_allowlist.txt")


def _load():
    spec = importlib.util.spec_from_file_location("one_source", DOCS / "_tools" / "one_source.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


one_source = _load()


# ------------------------------------------------------------------------------------------------ the finding tables

def _raised(path):
    """``{code: {levels}}`` of every ``finding(level, code, ...)`` and ``.say(level, code, ...)`` of a module with constant arguments."""
    found = {}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) in ("finding", "say") and len(node.args) >= 2:
            level, code = node.args[:2]
            if isinstance(level, ast.Constant) and isinstance(code, ast.Constant):
                found.setdefault(code.value, set()).add(level.value)
    return found


def test_every_finding_check_raises_is_in_its_table_at_the_level_it_is_raised_and_nothing_else_is():
    from annzarro.agent import check
    raised = _raised(ROOT / "annzarro/agent/check.py")
    table = {c for row in check.FINDING_ROWS for c in row.codes} | set(check.OTHER_FINDINGS)
    assert sorted(set(raised) - table) == [], "raised in check.py and not in FINDING_ROWS or OTHER_FINDINGS: add a row with its meaning and what to do"
    wrong = {c: (check.level_of(c), sorted(lv)) for c, lv in raised.items() if lv != {check.level_of(c)} | ({"warning"} & lv if c in check.NEWLY_READ else set())}
    assert wrong == {}, f"the table says another level than the raise site: {wrong}"
    assert sorted(set(check.NEWLY_READ) - set(raised)) == [], "NEWLY_READ names a code that is raised nowhere"
    assert all(check.level_of(c) != "warning" for c in check.NEWLY_READ), "a NEWLY_READ code has the table's level warning: it is no softening"
    source = (ROOT / "annzarro/agent/check.py").read_text(encoding="utf-8")
    stale = sorted(c for c in table if c not in raised and source.count(f'"{c}"') < 2)
    assert stale == [], f"in the table and raised nowhere (delete the row): {stale}"
    codes = [c for row in check.FINDING_ROWS for c in row.codes] + list(check.OTHER_FINDINGS)
    assert len(codes) == len(set(codes)), "a code is in the table twice"


def test_every_render_finding_a_tile_can_carry_is_a_row_and_the_levels_are_the_tables():
    from annzarro.agent import render
    source = (ROOT / "annzarro/agent/render.py").read_text(encoding="utf-8")
    appended = set(re.findall(r'out\.append\("([a-z_]+)"\)', source))
    assert appended == set(render.FINDINGS), (appended, render.FINDINGS)
    assert set(render.FINDING_LEVELS) == set(render.FINDINGS)
    assert [r.code for r in render.FINDING_TABLE if r.scope != "tile"] == ["subset_not_applied", "panel_not_ready"]
    assert all(r.level in ("error", "warning", "note") and r.meaning and r.todo and r.message and r.hint for r in render.FINDING_TABLE)


def test_the_tables_of_the_page_hold_each_code_once_with_its_level():
    from annzarro.agent import check, render
    text = one_source.finding_table_md("check")
    for row in check.FINDING_ROWS:
        for code in row.codes:
            assert text.count(f"`{code}`") == 1, code
    assert "| `unknown_panel_type`, `duplicate_tile`, `tile_without_config` | error, error, warning |" in text
    assert "| `asks_first`, `large_plot_mode` | warning |" in text
    shown = one_source.finding_table_md("render")
    assert [m for m in re.findall(r"^\| `([a-z_]+)` \|", shown, re.M)] == [r.code for r in render.FINDING_TABLE]


def test_the_check_help_names_the_render_findings_from_the_table():
    from annzarro import panel_sets_command
    from annzarro.agent import render
    assert ", ".join(render.FINDINGS) in " ".join(panel_sets_command.check_help().split())


# ------------------------------------------------------------------------------------------------ the generated blocks

def test_the_types_table_has_every_panel_type_with_the_schemas_words():
    from annzarro.agent.schema import panel_schema
    text = one_source.panel_types_table_md()
    for name, entry in panel_schema()["panelTypes"].items():
        assert f"| `{name}` | {entry['label']} | {entry['summary']} |" in text


def test_the_budget_table_is_the_servers_one():
    from annzarro.server.agent import limits
    rows = {m[1]: (int(m[2]), sorted(re.findall(r"`([^`]+)`", m[3])))
            for m in re.finditer(r"^\| `(read|work|wait|draw|propose|figures)` \| (\d+) \| ([^|]+) \|$", one_source.budgets_table_md(), re.M)}
    assert rows == {n: (b.per_minute, sorted(t.replace(":stats", " with stats") for t in b.tools)) for n, b in limits.BUDGETS.items()}


def test_the_settings_table_has_every_agent_setting():
    from annzarro.server.policy import agents
    text = one_source.settings_table_md()
    for name in (agents.KEY, *agents.SETTINGS):
        assert f"| `{name.split('.', 1)[1]}` |" in text, name


def test_the_usage_lines_come_from_the_parsers():
    assert one_source.usage_text("panel-sets check").startswith("annzarro panel-sets check [--json]")
    assert "[--app]" in one_source.usage_text("agent connect")
    assert "--app" in one_source.usage_text("mcp")
    for page in ("reference/cli.md",):
        for command in re.findall(r"^```\{cli-usage\} (.+)$", (DOCS / page).read_text(encoding="utf-8"), re.M):
            assert one_source.usage_text(command)


def test_every_command_the_cli_page_documents_with_a_usage_block_has_one_for_agents_and_panel_sets():
    text = (DOCS / "reference/cli.md").read_text(encoding="utf-8")
    for command in ("panel-sets schema", "panel-sets check", "panel-sets spec", "panel-sets link", "panel-sets save", "panel-sets open", "agent check",
                    "agent connect", "agent unlock", "agent fingerprint", "agent new-key", "mcp"):
        assert f"{{cli-usage}} {command}\n" in text, f"docs/reference/cli.md has no usage block for `annzarro {command}`"


def test_the_cli_page_lists_every_command_and_every_option_of_start():
    text = (DOCS / "reference/cli.md").read_text(encoding="utf-8")
    commands = next(a.choices for a in one_source.cli_parser()._actions if isinstance(a.choices, dict))
    assert re.search(r"^annzarro .*\{([a-z,-]+)\} \.\.\.$", text, re.M).group(1).split(",") == list(commands)
    rows = " ".join(re.findall(r"^\| (`--[^|]+) \|", text.split("## `annzarro start`")[1].split("\n## ")[0], re.M))
    options = {o for a in one_source.parser_of("start")._actions for o in a.option_strings if o.startswith("--")} - {"--help"}
    assert sorted(o for o in options if f"`{o}" not in rows) == []


# ------------------------------------------------------------------------------------------------ check 12

def _allowed():
    words = {}
    for number, raw in enumerate(ALLOW.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if line and not line.startswith("#"):
            word, _, why = (p.strip() for p in line.partition("|"))
            assert word and why, f"{ALLOW.name}:{number}: write `word | where it is defined`"
            assert word not in words, f"{ALLOW.name}:{number}: {word} is written twice"
            words[word] = number
    return words


def _known():
    """``{category: set}`` of what the code owns."""
    from annzarro.agent import check, render
    from annzarro.agent.schema import panel_schema
    from annzarro.server.agent import tools
    from annzarro.server.policy import agents
    import annzarro.server.agent.proposal_tools  # noqa: F401  (registers its tools)
    import annzarro.server.agent.guide_tools  # noqa: F401  (registers its tools)
    schema = panel_schema()
    keys = set(schema["commonKeys"]) | set(schema["dataRef"]["keys"]) | set(schema["document"]["envelope"]["keys"]) | set(schema["document"]["view"]["keys"])

    def walk(spec):
        for name, sub in (spec.get("keys") or {}).items():
            keys.add(name)
            walk(sub)
        if isinstance(spec.get("items"), dict):
            walk(spec["items"])
    for entry in schema["panelTypes"].values():
        walk({"keys": entry["keys"]})
        keys.update(o["key"].split(".")[-1] for o in (entry.get("look") or {}).get("options", []))
        keys.update(o["key"] for o in (entry.get("look") or {}).get("options", []))
    for spec in schema["document"]["view"]["keys"].values():
        walk(spec)
    walk({"keys": schema["document"]["envelope"]["keys"]})
    tool_names = set(tools.TOOLS)
    args = {a for t in tools.listing() for a in t["inputSchema"]["properties"]}
    codes = {c for row in check.FINDING_ROWS for c in row.codes} | set(check.OTHER_FINDINGS) | {r.code for r in render.FINDING_TABLE}
    settings = {agents.KEY, *agents.SETTINGS}
    types = set(schema["panelTypes"])
    values = set(check.LEVELS)

    def collect(spec):
        values.update(v for v in spec.get("values", []) if isinstance(v, str))
        for sub in (spec.get("keys") or {}).values():
            collect(sub)
        if isinstance(spec.get("items"), dict):
            collect(spec["items"])
    for entry in schema["panelTypes"].values():
        collect({"keys": entry["keys"]})
        values.update(v for o in (entry.get("look") or {}).get("options", []) for v in o.get("values", []) if isinstance(v, str))
    collect({"keys": schema["document"]["view"]["keys"]})
    values.update(v for t in tools.listing() for p in t["inputSchema"]["properties"].values() for v in p.get("enum", []) if isinstance(v, str))
    from annzarro.server.agent import limits
    values.update(schema["dataRef"]["builtInSlots"])
    values.update(limits.BUDGETS)
    return {"tool": tool_names | {"resources/read"}, "arg": args, "code": codes, "setting": settings, "type": types, "key": keys, "value": values}


def _spans(text):
    """``(line, span)`` of each inline code span outside fenced code and outside roles."""
    out, fenced = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        line = re.sub(r"\{(?:limit|names|ref|doc)\}`[^`]*`", "", line)
        out.extend((number, m) for m in re.findall(r"(?<!`)`([^`\n]+)`(?!`)", line))
    return out


SNAKE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)+")
CAMEL = re.compile(r"[a-z]+[A-Z][A-Za-z0-9]*")
WORD = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
FLAG = re.compile(r"--[a-z0-9]+(?:-[a-z0-9]+)*")


def _subparsers(parser):
    for action in parser._actions:
        if hasattr(action, "choices") and type(action).__name__ == "_SubParsersAction":
            return action.choices
    return {}


def _words_of_the_cli():
    words = set()

    def walk(parser):
        for name, child in _subparsers(parser).items():
            words.add(name)
            walk(child)
    walk(one_source.cli_parser())
    return words


def _command_problem(tokens):
    """Why a span that starts with a command of ``annzarro`` is wrong, or None. Walks the parser through the span's command words, then
    holds every ``--flag`` of the span to the options of the parser it ended at."""
    parser, i = one_source.cli_parser(), 0
    path = ["annzarro"]
    while i < len(tokens):
        choices = _subparsers(parser)
        if not choices or tokens[i].startswith(("-", "[", "<")):
            break
        if tokens[i] not in choices:
            if i == 0 or tokens[i][:1].islower() and WORD.fullmatch(tokens[i]):
                return f"`{tokens[i]}` is no command of `{' '.join(path)}` (it has {', '.join(sorted(choices))}): take it from `{' '.join(path)} --help`"
            break                                   # an argument (a file, a placeholder), not a command word
        parser = choices[tokens[i]]
        path.append(tokens[i])
        i += 1
    options = {s for action in parser._actions for s in action.option_strings}
    for token in tokens[i:]:
        for flag in FLAG.findall(token):
            if flag not in options:
                return f"`{flag}` is no option of `{' '.join(path)}` (it has {', '.join(sorted(o for o in options if o.startswith('--')))})"
    return None


def problems(rel):
    """What a page names that no code owns: ``[(line, span, why)]``."""
    known, options, words = _known(), one_source.all_options(), _allowed()
    flat = set().union(*known.values())
    commands = _words_of_the_cli()
    tops = set(_subparsers(one_source.cli_parser()))
    bad, used = [], set()
    for number, span in _spans((DOCS / rel).read_text(encoding="utf-8")):
        tokens = span.replace("\\|", "|").split()
        named = bool(tokens) and tokens[0] == "annzarro"          # `annzarro frobnicate`: the word after it must be a command
        if named:
            tokens = tokens[1:]
        if not tokens:
            continue
        head = tokens[0]
        if (head in tops and (len(tokens) > 1 or named)) or (named and not head.startswith("-")):
            why = _command_problem(tokens)
            if why:
                bad.append((number, span, f"is a command that does not exist as written: {why}"))
        elif head.startswith("--"):
            flag = head.split("=")[0]
            if flag not in options:
                bad.append((number, span, f"`{flag}` is no flag of any `annzarro` command: take it from `annzarro <command> --help`"))
        elif re.fullmatch(r"agent\.[a-z_]+", span):
            if span not in known["setting"]:
                bad.append((number, span, "is no `agent.*` setting of the policy registry (annzarro/server/policy/agents.py)"))
        elif SNAKE.fullmatch(span) or CAMEL.fullmatch(span) or (len(tokens) == 1 and WORD.fullmatch(span)):
            if span in flat or span in commands or span in tops or any(span.startswith(t + "-") for t in known["type"]):
                continue                                # a panel id (`cell-plot-a`) is a type and a suffix of the author's
            if span in words:
                used.add(span)
            else:
                bad.append((number, span, "is no tool, argument, finding code, setting, command or panel key: fix the name, or add it to "
                            f"{ALLOW.name} with where it is defined"))
    return bad, used


@pytest.mark.parametrize("rel", one_source.PAGES)
def test_the_agent_pages_name_only_what_exists(rel):
    bad, _ = problems(rel)
    assert not bad, "\n".join(f"docs/{rel}:{n} names `{s}`, which {why}" for n, s, why in bad)


def test_the_allow_list_holds_no_word_the_pages_no_longer_use():
    used = set()
    for rel in one_source.PAGES:
        used |= problems(rel)[1]
    stale = sorted(set(_allowed()) - used)
    assert not stale, f"{ALLOW.name}: words no agent page uses any more (delete them): {stale}"


@pytest.mark.parametrize("rel", one_source.PAGES)
def test_no_agent_page_types_a_number_the_code_owns(rel):
    found = one_source.bare_numbers((DOCS / rel).read_text(encoding="utf-8"))
    assert not found, "\n".join(f"docs/{rel}:{n} writes {shown}, which is `{spec}`: write {{limit}}`{spec}`" for n, shown, spec in found)


@pytest.mark.parametrize("rel", ("agents.md", "user-guide/agents.md", "reference/cli.md", "reference/configuration.md", "reference/deep-links.md"))
def test_every_limit_role_names_a_constant_that_exists(rel):
    for spec in re.findall(r"\{limit\}`([^`]+)`", (DOCS / rel).read_text(encoding="utf-8")):
        assert one_source.limit_text(spec), spec


def test_the_checker_catches_a_name_that_does_not_exist(tmp_path, monkeypatch):
    monkeypatch.setattr(sys_modules(), "DOCS", tmp_path)
    (tmp_path / "x.md").write_text("Run `panel-sets check --nonesuch` with `--nonesuch` and `agent.no_such` and `frobnicate_widget`.\n", encoding="utf-8")
    bad, _ = problems("x.md")
    assert [s for _, s, _ in bad] == ["panel-sets check --nonesuch", "--nonesuch", "agent.no_such", "frobnicate_widget"]
    assert one_source.bare_numbers("The name is at most 100 characters.\n") != []
    assert one_source.bare_numbers("```\n100 characters\n```\n") == []


def test_the_checker_walks_a_command_span_and_holds_a_single_word_to_the_names(tmp_path, monkeypatch):
    """The reviewer's reproduction: a command that is none, a flag of another command, a tool and a keyword misspelt."""
    monkeypatch.setattr(sys_modules(), "DOCS", tmp_path)
    (tmp_path / "x.md").write_text("Run `annzarro panel-sets frobnicate`, `panel-sets check --app`, the `rendr` tool, set `binnning`.\n", encoding="utf-8")
    assert [s for _, s, _ in problems("x.md")[0]] == ["annzarro panel-sets frobnicate", "panel-sets check --app", "rendr", "binnning"]
    (tmp_path / "y.md").write_text("Run `annzarro mcp --connect --app`, `panel-sets open DATASET SET [--start]`, `agent connect --local`; the `render` and `pair` tools.\n",
                                   encoding="utf-8")
    assert problems("y.md")[0] == []


def test_a_retyped_number_is_found_in_every_form_the_reviewer_named(monkeypatch):
    text = ("At most 24 open panels, 2000 characters, a 1440 by 900 window, tokens last 30 days, 2,000 characters, sixteen letters, "
            "ten minutes, 10 minutes.\n")
    shown = {n for _, n, _ in one_source.bare_numbers(text)}
    assert {"24", "2,000", "1440x900", "30", "sixteen", "ten", "10"} <= shown, shown
    assert len([1 for _, n, _ in one_source.bare_numbers("Cut at 2000 characters.\n") if n == "2,000"]) >= 1
    monkeypatch.setattr(one_source, "REGISTERED", (("proposal_form.NO_SUCH_LIMIT", r"{n} characters"),))
    with pytest.raises(KeyError):
        one_source.bare_numbers("x\n")


def test_the_timeout_default_is_one_constant_and_the_parser_is_built_not_run():
    import inspect
    from annzarro import cli
    from annzarro.agent import render
    assert inspect.signature(render.render_check).parameters["timeout"].default == render.DEFAULT_TIMEOUT_S
    assert f"(default {render.DEFAULT_TIMEOUT_S})" in one_source.parser_of("panel-sets check").format_help().replace("\n", " ").replace("  ", " ")
    assert one_source.cli_parser().prog == "annzarro"


def test_the_names_cap_reads_whole():
    from annzarro.agent import check
    assert check.million_text(2_500_000) == "2.5 million" and check.million_text(3_000_000) == "3 million"
    assert f"({check.million_text(check.NAMES_CAP)})" in one_source.finding_table_md("check")


def test_the_reserved_names_are_joined_with_and():
    assert one_source.names_phrase("reserved-types") == "gene-count and group-stat"
    assert one_source.names_phrase("panel-types").count(" and ") == 0 and one_source.names_phrase("panel-types").startswith("cell-plot, gene-plot")


def test_a_spelt_number_is_found_in_capital_letters_too():
    assert "ten" in {n for _, n, _ in one_source.bare_numbers("Ten minutes later.\n")}


def test_an_unknown_command_written_after_annzarro_is_caught(tmp_path, monkeypatch):
    monkeypatch.setattr(sys_modules(), "DOCS", tmp_path)
    (tmp_path / "x.md").write_text("Run `annzarro frobnicate`, `annzarro serv --port 1` or `annzarro frobnicate --start`.\n", encoding="utf-8")
    assert [s for _, s, _ in problems("x.md")[0]] == ["annzarro frobnicate", "annzarro serv --port 1", "annzarro frobnicate --start"]
    (tmp_path / "y.md").write_text("Run `annzarro --version`, `annzarro serve --port 1` or `annzarro store describe data.zarr`.\n", encoding="utf-8")
    assert problems("y.md")[0] == []


def test_the_column_kinds_the_page_names_are_the_ones_the_store_reports():
    """`numeric` was on the page and is no kind: `store describe` says categorical, integer, float, bool, string, datetime or other."""
    source = ast.parse((ROOT / "annzarro/core/store_details.py").read_text(encoding="utf-8"))
    kinds = {"categorical"}
    for node in ast.walk(source):
        if isinstance(node, ast.FunctionDef) and node.name in ("_kind_of_dtype", "_kind_of"):
            kinds |= {r.value.value for r in ast.walk(node) if isinstance(r, ast.Return) and isinstance(r.value, ast.Constant)}
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "_NULLABLE" for t in node.targets):
            kinds |= {v.value for v in node.value.values if isinstance(v, ast.Constant)}
    sentence = re.search(r"with their kind \(([^)]*)\)", (DOCS / "agents.md").read_text(encoding="utf-8"))
    assert sentence, "docs/agents.md no longer names the column kinds"
    assert set(re.findall(r"`([a-z]+)`", sentence.group(1))) == kinds
    assert "numeric" not in _allowed()


def sys_modules():
    import sys
    return sys.modules[__name__]


def test_the_answer_limits_are_roles_of_the_code_and_a_whole_float_prints_whole():
    from annzarro.agent.plotspec import answer
    assert one_source.limit_text("plotspec.answer.MAX_ANSWER_BYTES|/1024") == f"{answer.MAX_ANSWER_BYTES // 1024:,}"
    assert one_source.limit_text("plotspec.answer.NUMBERS_BUDGET_S|whole") == str(int(answer.NUMBERS_BUDGET_S))
    assert one_source.bare_numbers(f"At most {answer.MAX_ANSWER_BYTES // 1024} KiB.\n")
    assert one_source.bare_numbers(f"Up to {int(answer.NUMBERS_BUDGET_S)} seconds.\n")
