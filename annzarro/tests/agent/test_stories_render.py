"""Each story of the agents page, rendered once with ``render_check`` (the code behind ``panel-sets check --render``).

Needs the extracted demonstration store (``ANNZARRO_DEMO_STORE``) and a Chrome, Chromium or Edge. Both are absent from the gate
job, so the module is skipped there with its reason; the Slurm job of the docs lane sets them (never ``ANNZARRO_REQUIRE_BROWSER``
for this file: a missing store is not an error). A story that stops drawing fails here: every panel ``ready``, none empty, none
over the level limit, none asking first, none of one colour, and an image of the stated size for the layout and for each panel.
"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

STORE = os.environ.get("ANNZARRO_DEMO_STORE")
if not STORE or not Path(STORE).exists():
    pytest.skip("ANNZARRO_DEMO_STORE is not set (or is absent): the demonstration store is not in the repository", allow_module_level=True)

from annzarro.export import find_browser  # noqa: E402

if find_browser(os.environ.get("ANNZARRO_BROWSER") or None) is None:
    pytest.skip("no Chrome, Chromium or Edge found (set ANNZARRO_BROWSER)", allow_module_level=True)

TOOL = Path(__file__).resolve().parents[3] / "docs" / "_tools" / "story_figures.py"
spec = importlib.util.spec_from_file_location("story_figures", TOOL)
story_figures = importlib.util.module_from_spec(spec)
sys.modules["story_figures"] = story_figures
spec.loader.exec_module(story_figures)


@pytest.fixture(scope="module")
def out_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("stories")


@pytest.mark.parametrize("name", story_figures.story_names())
def test_a_story_draws_every_panel(name, out_dir):
    entry = story_figures.render_story(STORE, name, out_dir, timeout=600)
    assert entry["problems"] == [], entry
    assert 2 <= len(entry["panels"]) <= 4
    layout = out_dir / name / "layout.png"
    assert layout.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and layout.stat().st_size > 5000
    for panel in entry["panels"]:
        assert panel["bytes"] > 1000, panel


def test_the_tool_writes_the_figures_and_a_manifest(out_dir):
    name = story_figures.story_names()[0]
    assert story_figures.main([STORE, str(out_dir / "tool"), "--only", name]) == 0
    assert (out_dir / "tool" / name / "layout.png").exists()
    assert (out_dir / "tool" / "manifest.json").exists()


@pytest.mark.parametrize("name", story_figures.story_names())
def test_check_render_passes_each_story(name, out_dir):
    """The whole of ``panel-sets check STORE STORY --render DIR``: tiers 0 to 3, no error, exit status 0, the images written."""
    from annzarro.agent.check import check_panel_set
    result = check_panel_set(STORE, str(story_figures.STORIES / f"{name}.json"), render=str(out_dir / "check" / name), timeout=600)
    assert result.tiers == [0, 1, 2, 3]
    assert [f for f in result.findings if f["level"] == "error"] == [], result.findings
    assert result.exit_code() == 0
    assert (out_dir / "check" / name / "layout.png").stat().st_size > 5000
    assert all(p["state"] == "ready" for p in result.panels)
