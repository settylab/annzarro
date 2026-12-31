"""The five stories of the agents page (docs/_static/panelsets/stories/), checked with ``panel-sets check`` tiers 0 to 2.

The stories are written for the demonstration store, which is not in the repository, so two things are tested:

* always, against the small fixture store: tiers 0 and 1 (the document and each panel's configuration) are independent of
  the dataset and must give no finding at all; tier 2 must run, and may complain only about what the fixture lacks (a
  column or a gene of the demonstration store), never about the document;
* when ``ANNZARRO_DEMO_STORE`` names the extracted demonstration store: the whole check (tiers 0 to 2) must give no error
  and no warning. Without it that part is skipped with its reason; the Slurm job of the docs lane sets it.

The render of each story (``render_check``) is ``test_stories_render.py``.
"""
import json
import os
import re
from pathlib import Path

import pytest

from annzarro.agent.check import DatasetFacts, check_document

ROOT = Path(__file__).resolve().parents[3]
STORIES = ROOT / "docs" / "_static" / "panelsets" / "stories"
FIXTURE = str(Path(__file__).resolve().parents[1] / "data" / "fixture_small.zarr")
NAMES = sorted(p.stem for p in STORIES.glob("*.json"))

# What the fixture store (200 cells, 20 genes, other columns) cannot satisfy of a story written for the demonstration store.
DATASET_DEPENDENT = {"field_missing", "name_missing", "focus_not_found", "dimension_missing", "many_levels", "numeric_without_binning"}


def load(name):
    return json.loads((STORIES / f"{name}.json").read_text(encoding="utf-8"))


def test_there_are_five_stories_and_the_page_links_each_of_them():
    page = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"\(_static/panelsets/stories/([\w-]+)\.json\)", page))
    assert len(NAMES) == 5, NAMES
    assert linked == set(NAMES), (sorted(linked), NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_a_story_has_a_description_and_two_to_four_panels(name):
    document = load(name)
    assert 40 <= len(document.get("description", "")) <= 2000
    assert len(document["name"]) <= 100
    panels = document["view"]["layout"]["panelConfigs"]
    assert 2 <= len(panels) <= 4, sorted(panels)


@pytest.mark.parametrize("name", NAMES)
def test_tiers_0_and_1_find_nothing_to_say_about_a_story(name):
    result = check_document(load(name))
    assert result.tiers == [0, 1]
    assert result.findings == [], result.findings


@pytest.mark.parametrize("name", NAMES)
def test_tier_2_runs_on_the_fixture_and_only_the_dataset_can_be_wrong(name):
    result = check_document(load(name), DatasetFacts.read(FIXTURE))
    assert result.tiers == [0, 1, 2]
    other = [f for f in result.findings if f["code"] not in DATASET_DEPENDENT]
    assert other == [], other
    assert result.count("error") >= 1, "the fixture has none of the demonstration store's columns: tier 2 must have looked"


@pytest.mark.parametrize("name", NAMES)
def test_a_story_is_clean_on_the_demonstration_store(name):
    store = os.environ.get("ANNZARRO_DEMO_STORE")
    if not store or not Path(store).exists():
        pytest.skip("ANNZARRO_DEMO_STORE is not set (or is absent): the demonstration store is not in the repository")
    result = check_document(load(name), DatasetFacts.read(store))
    assert result.tiers == [0, 1, 2]
    assert [f for f in result.findings if f["level"] != "note"] == [], result.findings
