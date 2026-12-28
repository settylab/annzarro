"""The user guide has a page on agents written for the person at the screen, and the ways to it (lane ev-ux)."""
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[3] / "docs"
PAGE = DOCS / "user-guide" / "agents.md"


def test_the_page_exists_and_covers_what_a_person_does():
    text = PAGE.read_text(encoding="utf-8")
    for heading in ("Switch it on", "Open the panel", "Connect an agent", "Allow", "What an agent can and cannot see", "Plots it draws",
                    "Pause and Revoke", "Activity", "Without sign-in"):
        assert re.search(rf"^## .*{re.escape(heading)}", text, re.M), heading
    assert "annzarro start --agents" in text and "annzarro agent unlock" in text


def test_the_page_is_in_the_guide_and_linked_from_the_interface_page_and_the_front_page():
    assert re.search(r"^agents$", (DOCS / "user-guide" / "index.md").read_text(encoding="utf-8"), re.M)
    assert "{doc}`agents`" in (DOCS / "user-guide" / "interface.md").read_text(encoding="utf-8")
    assert "user-guide/agents" in (DOCS / "index.md").read_text(encoding="utf-8")


def test_the_colour_theme_reference_lands_on_the_colour_theme_section():
    """Sphinx resolves a label to whatever heading follows it, and `-W` says nothing when a new section slips in between."""
    text = (DOCS / "user-guide" / "interface.md").read_text(encoding="utf-8")
    assert re.search(r"^\(colour-theme\)=\n+## Light and dark theme$", text, re.M)


def test_the_guide_says_that_a_drawing_need_not_ask_where_always_was_chosen():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    assert "Each drawing asks you first, because the picture leaves AnnZarro for the agent, unless you [let the agent draw without asking]" in text


def test_the_desktop_section_ties_drawing_to_the_last_window_not_to_one():
    """The app has several windows and can run with none (macOS, keep-running): drawing stops with the last window (agents-logic.js laneAction)."""
    text = " ".join((DOCS / "agents.md").read_text(encoding="utf-8").split())
    assert "Nothing is drawn once the app's window is closed" not in text
    assert "Nothing is drawn while no AnnZarro window is open" in text
    assert "Keep Running When the Window Is Closed" in text
