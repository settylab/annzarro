"""Every help screen of the CLI ends with one line pointing at the agents page (design: agents, Part 3)."""
import pytest

from annzarro.cli import AGENTS_PAGE, main

LAST_LINE = f"For AI agents: {AGENTS_PAGE}"


@pytest.mark.parametrize("argv", [
    [], ["store"], ["store", "describe"], ["store", "check"], ["panel-sets"], ["panel-sets", "link"],
    ["panel-sets", "save"], ["panel-sets", "open"], ["panel-sets", "migrate"], ["export"], ["config", "show"],
    ["user", "add"], ["start"],
], ids=lambda a: " ".join(a) or "annzarro")
def test_help_ends_with_the_agents_page(argv, capsys):
    with pytest.raises(SystemExit) as stop:
        main([*argv, "--help"])
    assert stop.value.code == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines[-1] == LAST_LINE


def test_the_page_is_named_once_per_screen(capsys):
    with pytest.raises(SystemExit):
        main(["store", "describe", "--help"])
    assert capsys.readouterr().out.count(AGENTS_PAGE) == 1
