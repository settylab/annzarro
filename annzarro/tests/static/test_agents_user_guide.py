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
