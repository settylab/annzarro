"""Another program writes the open dataset's file, and nobody presses Refresh. The user chooses another gene as the color.

First what may never be refused: another column, a panel set, a new root with the same cells. Then a file whose cells or genes are others or
stand in another order: the plot stays as it was, the page says so, and its Refresh gives each cell its own values.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import os
import shutil

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.tests.browser.test_after_a_refresh_the_user_goes_on import COLOR, FOCUS, LAYER, OTHER, PLOT, SHOWN, TILE, X, _in_file
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import N_OBS, UMAP_Y, _cell, _url
from annzarro.tests.browser.test_refresh_reads_the_file_again import scored  # noqa: F401  (a fixture)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

SAYS = "() => [...document.querySelectorAll('.notification')].map((n) => n.innerText).filter((t) => t.includes('The dataset has changed'))"
#: of every point its cell's name, x and y, whatever its color
DRAWN = """(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot'), out = [];
    for (const t of (gd && gd.data) || []) if (t.customdata) Array.from(t.customdata, (one, i) => out.push([String(Array.isArray(one) ? one[0] : one), t.x[i], t.y[i]]));
    return out; }"""
PART = {"n": None, "seed": 0, "where": [{"col": "kind", "op": "in", "values": ["b"]}]}


def _replace(x, store):
    with ad.settings.override(zarr_write_format=2):
        x.write_zarr(f"{store}.anew")
    shutil.rmtree(store)
    os.rename(f"{store}.anew", store)


def _group(store, name):
    return zarr.open_group(store, mode="r+", use_consolidated=False)[name]


def _kinds(n):
    return pd.Categorical(["b" if i % 5 < 2 else "a" for i in range(n)])


def _due(store, color, part):
    """Of every cell shown, by its name: x, y and color as the file has them."""
    rows = _in_file(store, color)
    if part:
        x = ad.read_zarr(store)
        rows = {name: rows[name] for name, kind in zip(map(str, x.obs_names), x.obs["kind"].astype(str)) if kind == "b"}
    return {name: (row[0], row[1], row[3]) for name, row in rows.items()}


def _is(page, due):  # noqa: F811
    seen = {name: (x, y, color) for name, x, y, _z, color in page.evaluate(SHOWN, TILE)}
    return seen.keys() == due.keys() and all(np.allclose(seen[name], due[name], rtol=1e-4, atol=1e-4) for name in due)


def _opened(page, served, part=False):  # noqa: F811
    store = served[1]
    x = ad.read_zarr(store)
    x.obs["kind"] = _kinds(x.n_obs)
    _replace(x, store)
    plot = _cell(x={**LAYER, "column": X}, y=UMAP_Y, color={**LAYER, "locked": False, "column": COLOR})
    page.goto(_url(served, [PLOT], {PLOT: plot}, constants={"focusedGene": COLOR}, **({"subset": PART} if part else {})))
    _wait(page, lambda: _is(page, _due(store, COLOR, part)), "the case: the plot shows the file")
    wait_until_settled(page)
    return _due(store, COLOR, part)


def _choose_ten(page):  # noqa: F811
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.check("#subset-enabled")
    page.uncheck("#subset-n-all")
    page.fill("#subset-n", "10")
    page.press("#subset-n", "Tab")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")


def _ten(page):  # noqa: F811
    _choose_ten(page)
    _wait(page, lambda: len(page.evaluate(SHOWN, TILE)) == 10, "the case: ten of the cells")


# --- what may never be refused

def _a_column_added(store):
    ad.io.write_elem(_group(store, "obs"), "added", np.arange(ad.read_zarr(store).n_obs))


def _a_panel_set_saved(store):
    ad.io.write_elem(_group(store, "uns"), "saved_set", np.arange(3))


def _a_root_of_hard_links(store):
    shutil.copytree(store, f"{store}.next", copy_function=os.link)
    os.rename(store, f"{store}.old")
    os.rename(f"{store}.next", store)


@pytest.mark.parametrize("part", [False, True], ids=["all cells", "a part"])
@pytest.mark.parametrize("write", [_a_column_added, _a_panel_set_saved, _a_root_of_hard_links])
def test_a_write_beside_the_names_changes_nothing_for_the_user(page, scored, write, part):  # noqa: F811
    _opened(page, scored, part)
    write(scored[1])
    page.evaluate(FOCUS, OTHER)
    _wait(page, lambda: _is(page, _due(scored[1], OTHER, part)), "the new color is that of each cell")
    assert not page.evaluate(SAYS)


def test_the_same_cells_written_anew_change_nothing_for_the_user(page, scored):  # noqa: F811
    _opened(page, scored)
    expect_stays(lambda: not page.evaluate(SAYS), "the server knows the names some seconds after an opening: a file is not written anew sooner", page=page, seconds=9)
    x = ad.read_zarr(scored[1])
    x.obs["added"] = np.arange(x.n_obs)
    _replace(x, scored[1])
    page.evaluate(FOCUS, OTHER)
    _wait(page, lambda: _is(page, _due(scored[1], OTHER, False)), "the new color is that of each cell")
    assert not page.evaluate(SAYS)


# --- what is refused

def _with_kinds(x):
    x = x.copy()
    x.obs["kind"] = _kinds(x.n_obs)
    return x


OTHERS = {"its cells turned": lambda x: x[::-1], "ten cells fewer": lambda x: x[10:], "its genes turned": lambda x: x[:, ::-1],
          "ten cells more": lambda x: ad.concat([x[:10].copy(), x], index_unique="-", merge="same")}


def _refused_and_refreshed(page, store, stands, part, by="the notice's"):  # noqa: F811
    page.evaluate(FOCUS, OTHER)
    _wait(page, lambda: page.evaluate(SAYS), "the page says that the dataset has changed")
    wait_until_settled(page)
    seen = page.evaluate(SHOWN, TILE)
    print("STANDS", len(seen), page.evaluate(SAYS), page.evaluate("(t) => document.querySelector(t).innerText.replace(/\\s+/g, ' ').slice(0, 900)", TILE))
    assert not seen or _is(page, stands), "no color of the new file stands beside a cell of before"
    drawn = page.evaluate(DRAWN, TILE)
    print("DRAWN", len(drawn))
    assert (not drawn or len(drawn) == len(stands)) and all(np.allclose((x, y), stands[name][:2], rtol=1e-4, atol=1e-4) for name, x, y in drawn), "the points are where they were"
    page.click("#refresh-dataset" if by == "the header's" else ".notification .notification-action")
    _wait(page, lambda: _is(page, _due(store, OTHER, part)), "after its Refresh each cell has its own values", timeout=60)
    _wait(page, lambda: not page.evaluate(SAYS), "and the notice is gone")


@pytest.mark.parametrize("change", OTHERS)
def test_other_cells_or_genes_give_no_color_and_the_page_says_so(page, scored, change):  # noqa: F811
    store = scored[1]
    stands = _opened(page, scored)
    _replace(_with_kinds(OTHERS[change](ad.read_zarr(store))), store)
    _refused_and_refreshed(page, store, stands, False, by="the header's" if change == "its cells turned" else "the notice's")


def test_a_part_whose_filter_lets_other_cells_through_gives_no_color(page, scored):  # noqa: F811
    store = scored[1]
    stands = _opened(page, scored, True)
    kinds = ad.read_zarr(store).obs["kind"]
    ad.io.write_elem(_group(store, "obs"), "kind", pd.Categorical(np.roll(kinds.to_numpy(), 1), categories=kinds.cat.categories))
    now = _due(store, OTHER, True)
    assert len(now) == len(stands) and now.keys() != stands.keys(), "the case: as many cells, and other ones"
    _refused_and_refreshed(page, store, stands, True)


def test_a_part_met_again_whose_filter_lets_other_cells_through_has_its_cells_of_now(page, scored):  # noqa: F811
    """A part, ten cells of it, its filter's column written anew, and back by Undo: the step reads the file, so the part is entered with the cells it has now."""
    store = scored[1]
    _opened(page, scored, True)
    _ten(page)
    wait_until_settled(page)
    kinds = ad.read_zarr(store).obs["kind"]
    ad.io.write_elem(_group(store, "obs"), "kind", pd.Categorical(np.roll(kinds.to_numpy(), 1), categories=kinds.cat.categories))
    page.click("#view-undo")
    now = _due(store, COLOR, True)
    _wait(page, lambda: _is(page, now), "the part has its cells of the file as it is now, each at its place and with its color")
    wait_until_settled(page)
    assert _is(page, now) and not page.evaluate(SAYS), "and nothing is left to say"


def test_a_refresh_that_fails_leaves_the_names_and_their_mark(page, scored):  # noqa: F811
    """The names of before stand again: another gene is refused as before the Refresh, and never drawn beside them."""
    store = scored[1]
    stands = _opened(page, scored)
    _replace(_with_kinds(OTHERS["its cells turned"](ad.read_zarr(store))), store)
    page.route("**/data/genes*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}'))
    with page.expect_response("**/data/genes*", timeout=30000):
        page.click("#refresh-dataset")
    wait_until_settled(page)
    page.unroute("**/data/genes*")
    _refused_and_refreshed(page, store, stands, False, by="the header's")


def test_while_the_cells_are_compared_the_page_says_so_and_waits(page, scored):  # noqa: F811
    """Forced: the server says three times that it is comparing. It comes about by itself with a large dataset copied to a new root."""
    _opened(page, scored)
    asked = []

    def compare(route):
        asked.append(route.request.url)
        if asked.count(route.request.url) > 3:
            route.continue_()
        else:
            route.fulfill(status=503, headers={"Retry-After": "1"}, content_type="application/json", body='{"reason": "cells_compared"}')
    page.route("**/data/layer/**", compare)
    page.evaluate(FOCUS, OTHER)
    _wait(page, lambda: "Checking whether" in page.evaluate("() => [...document.querySelectorAll('.notification')].map((n) => n.innerText).join()"), "the page says it")
    _wait(page, lambda: _is(page, _due(scored[1], OTHER, False)), "then the new color comes")
    _wait(page, lambda: "Checking whether" not in page.evaluate("() => [...document.querySelectorAll('.notification')].map((n) => n.innerText).join()"), "and the word goes")


@pytest.mark.parametrize("anew", ["the same cells", "others"])
def test_a_store_written_over_in_its_place_is_told_changed_only_when_it_is(page, scored, anew):  # noqa: F811
    """For a while the names are away. The user chooses another color just then."""
    store = scored[1]
    _opened(page, scored)
    expect_stays(lambda: not page.evaluate(SAYS), "the server knows the names some seconds after an opening: a file is not written anew sooner", page=page, seconds=9)
    x = ad.read_zarr(store)
    for axis in ("obs", "var"):
        shutil.rmtree(os.path.join(store, axis))
    page.evaluate(FOCUS, OTHER)
    _wait(page, lambda: "Checking whether" in page.evaluate("() => [...document.querySelectorAll('.notification')].map((n) => n.innerText).join()"), "the page says that it checks")
    assert not page.evaluate(SAYS), "nobody knows yet"
    _replace(x if anew == "the same cells" else x[::-1].copy(), store)
    if anew == "the same cells":
        _wait(page, lambda: _is(page, _due(store, OTHER, False)), "the new color is that of each cell", timeout=60)
        assert not page.evaluate(SAYS)
    else:
        _wait(page, lambda: page.evaluate(SAYS), "the page says that the dataset has changed", timeout=60)


@pytest.mark.parametrize("known", ["once", "met before"])
def test_other_cells_chosen_after_the_change_are_refused_with_the_way_out(page, scored, known):  # noqa: F811
    """The user chooses ten cells by hand: the cells drawn stay, and one sentence stands, with its button."""
    store = scored[1]
    _opened(page, scored)
    if known == "met before":
        _ten(page)
        page.click("#view-undo")
        _wait(page, lambda: len(page.evaluate(SHOWN, TILE)) == N_OBS, "the case: all cells again, and the ten met before")
        wait_until_settled(page)
    before = page.evaluate(SHOWN, TILE)
    _replace(_with_kinds(OTHERS["its cells turned"](ad.read_zarr(store))), store)
    _choose_ten(page)
    _wait(page, lambda: page.evaluate(SAYS), "the page says that the dataset has changed")
    wait_until_settled(page)
    assert page.evaluate(SHOWN, TILE) == before, "what stands is what stood before"
    said = page.evaluate("() => [...document.querySelectorAll('.notification')].map((n) => n.className + ' ' + n.innerText)")
    assert len(said) == 1, said
    page.click(".notification .notification-action:text('Refresh')")
    _wait(page, lambda: _is(page, _due(store, COLOR, False)), "after its Refresh each cell has its own values", timeout=60)
