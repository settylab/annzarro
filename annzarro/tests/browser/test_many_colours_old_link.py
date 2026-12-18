"""A link made before ``colorsPast`` existed, or holding a value this version does not know, opens and draws the default
(design-many-colour-categories A2, step G).

The links are those of ``test_many_colours`` with no ``colorsPast`` key. A column with more than 64 categories and
stored colours draws Similar colors; one without draws Other; an unknown value reads as the default.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests import many_colours_store as store_module
from annzarro.tests.browser.test_many_colours import _draw, playwright, server  # noqa: F401  (server is a fixture)

assert playwright is not None


def _errors_free(state):
    assert state["drawn"] == store_module.N_OBS
    assert 1 < state["traces"] <= 64


def test_an_old_link_with_stored_colours_draws_similar(server):
    s = _draw(server, "l3")                                   # no colorsPast key
    _errors_free(s)
    assert s["tag"] == "Colors combined: 79 categories in 64", s["tag"]


def test_an_old_link_without_stored_colours_draws_other(server):
    s = _draw(server, "plain")
    _errors_free(s)
    assert s["tag"] == "Other: 7 categories", s["tag"]


@pytest.mark.parametrize("column,tag", [("l3", "Colors combined: 79 categories in 64"), ("plain", "Other: 7 categories")])
def test_an_unknown_choice_reads_as_the_default(server, column, tag):
    s = _draw(server, column, past="from-the-future")
    _errors_free(s)
    assert s["tag"] == tag, s["tag"]
