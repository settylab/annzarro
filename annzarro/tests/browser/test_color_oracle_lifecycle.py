"""Colour and position oracle through the life of the page (0.9.1, s17): split and clone, panel-set save and load, dataset switch
and back, and reload from the URL, mixed with the edits of test_color_oracle.py, with the oracle after EVERY step on EVERY Cell Plot.

Two datasets are served (the grouping fixture, and the same layout with other data), so a plot that kept the other dataset's
values after a switch is caught: the truth of each plot is the dataset the page has open. A real store can be walked too:
``ANNZARRO_ORACLE_STORE=<a zarr store, read only>`` (see test_real_store_walk).

ANNZARRO_ORACLE_SEEDS / ANNZARRO_ORACLE_STEPS / ANNZARRO_ORACLE_BASE as in test_color_oracle.py.
"""
import os
import random
import shutil

import pytest

from annzarro.tests.browser import color_oracle as oracle
from annzarro.tests.browser.test_color_oracle import (  # noqa: F401
    _FOCUS, _MINE, SEED_BASE, SEEDS, STEPS, _hover, OUT_OF_STEP)
from annzarro.tests.browser.test_render_drift import (  # noqa: F401
    CP, TILE, _cell_plot, _menu_control, _settle, browser, served, served_large)
from annzarro.tests.browser.test_color_oracle import _together  # noqa: E402,F401
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.ui_helpers import open_dataset

OTHER_SEED = 12

TILES = """() => [...document.querySelectorAll('.tile[data-tile-id^="cell-plot"]')].map((t) => t.dataset.tileId)
  .filter((id) => { const p = window.PanelManager.getPanel(id); return !!p && !!document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`); })"""

STATE = """async (id) => { const p = window.PanelManager.getPanel(id);
  const m = await import('/static/js/data-manager.js');
  return { config: JSON.parse(JSON.stringify(p.getConfig())), gene: m.DataManager.getFocusedGene ? m.DataManager.getFocusedGene() : null,
           dataset: (window.annzarro && window.annzarro.getDataset && window.annzarro.getDataset() || {}).path || null }; }"""


@pytest.fixture(scope="module")
def two(served):
    """(path of the dataset the page opens with, path of the other one): the other has the fixture's layout and other values."""
    _, store = served
    other = os.path.join(os.path.dirname(store), "other.zarr")
    if not os.path.exists(other):
        shutil.rmtree(other, ignore_errors=True)
        gstore.make_store(other, "csc", "zarr", data=gstore.make_data(OTHER_SEED))
    return store, other


def truths(two_paths):
    a, b = two_paths
    return {os.path.realpath(a): oracle.FIXTURE, os.path.realpath(b): oracle.fixture_truth(gstore.make_data(OTHER_SEED))}


def tile_ids(page):
    return page.evaluate(TILES)


def settle_all(page):
    for pid in tile_ids(page):
        _settle(page, pid, "plot")


def check_all(page, by_path):
    """The mismatches of every Cell Plot on the page, against the dataset the page has open."""
    found, seen = [], 0
    for pid in tile_ids(page):
        state = page.evaluate(STATE, pid)
        truth = by_path.get(os.path.realpath(state["dataset"] or ""), oracle.FIXTURE)
        read = page.evaluate(oracle.READ, TILE.format(pid))
        seen += 1
        found += [f"{pid}: {m}" for m in oracle.check(read, state["config"], state["gene"], truth=truth)]
    return found, seen


# ------------------------------------------------------------------ the life-cycle steps

def _reload():
    def act(page):
        page.reload()
        page.wait_for_function("() => !!window.PanelManager && !!window.annzarro", timeout=60000)
        try:
            page.click('.modal.show button.btn-primary:has-text("Open")', timeout=4000)     # "Open this link?" (a view in the address)
        except Exception:
            pass
        shot = os.environ.get("ANNZARRO_ORACLE_SHOT")
        try:
            page.wait_for_selector('.tile[data-tile-id^="cell-plot"] .js-plotly-plot', timeout=30000)
        except Exception:
            if shot:
                page.screenshot(path=shot)
            raise
    return act


def _clone():
    """A copy of the first Cell Plot next to it (the split + clone of the panel menu), under an id of its own."""
    def act(page):
        return page.evaluate("""() => { const ids = [...document.querySelectorAll('.tile[data-tile-id^="cell-plot"]')].map((t) => t.dataset.tileId);
            if (!ids.length || ids.length >= 3) return false;
            const src = window.PanelManager.getPanel(ids[0]);
            const cfg = JSON.parse(JSON.stringify(src.getConfig()));
            cfg.id = 'cell-plot-C' + Date.now(); cfg.title = 'Clone';
            window.PanelManager.createPanelNextTo('cell-plot', ids[0], cfg, 'horizontal'); return true; }""") or False
    return act


def _close_clones():
    def act(page):
        return page.evaluate("""() => { const ids = [...document.querySelectorAll('.tile[data-tile-id^="cell-plot"]')].map((t) => t.dataset.tileId).slice(1);
            if (!ids.length) return false; for (const id of ids) window.PanelManager.closePanel(id); return true; }""") or False
    return act


def _save_layout():
    def act(page):
        page.evaluate("() => { window.__azSavedSet = window.PanelManager.saveLayout(); }")
    return act


def _load_layout():
    def act(page):
        return page.evaluate("async () => { if (!window.__azSavedSet) return false; await window.PanelManager.restoreLayout(window.__azSavedSet); return true; }") or False
    return act


def _switch_to(which, paths):
    def act(page):
        want = paths[which]
        if os.path.realpath(page.evaluate("() => window.annzarro.getDataset().path || ''")) == os.path.realpath(want):
            return False
        open_dataset(page, want)
    return act


LIFE = [
    lambda r, p: ("reload (Ctrl+R)", _reload()),
    lambda r, p: ("clone the Cell Plot", _clone()),
    lambda r, p: ("close the clones", _close_clones()),
    lambda r, p: ("save the panel set", _save_layout()),
    lambda r, p: ("load the panel set", _load_layout()),
    lambda r, p: ("switch to the other dataset", _switch_to(1, p)),
    lambda r, p: ("switch back to the first dataset", _switch_to(0, p)),
]


def life_walk(h, rng, steps, label, paths, by_path, vocabulary, prefix=()):
    """``prefix``: steps taken first, in order (a recipe), then the random walk."""
    done, bad = [], None
    todo = list(prefix)
    h.page.out_of_step = []
    h.page.on("console", lambda m: h.page.out_of_step.append(m.text) if m.type == "error" and OUT_OF_STEP in m.text else None)
    try:
        tries = 0
        while len(done) < steps and tries < steps * 6 and bad is None:
            tries += 1
            if todo:
                name, act = todo.pop(0)
            elif rng.random() < 0.3:
                name, act = rng.choice(LIFE)(rng, paths)
            else:
                name, act = rng.choice(vocabulary)(rng)
            if h.page.query_selector(".az-popover"):
                h.page.keyboard.press("Escape")          # a user closes an open menu before the next thing
                h.page.wait_for_selector(".az-popover", state="detached")
            applied = act(h.page)
            if applied is False:
                continue
            done.append(name)
            settle_all(h.page)
            found, seen = check_all(h.page, by_path)
            found += list(h.page.out_of_step)
            h.page.out_of_step = []
            if found or not seen:
                bad = (name, found or ["no Cell Plot is drawn"])
    finally:
        h.close()
    print(f"{label}: {len(done)} steps\n  " + "\n  ".join(done))
    assert bad is None, f"{label}: wrong data after step {len(done)} {bad[0]!r}\nsteps:\n  " + "\n  ".join(done) + f"\nmismatches: {bad[1]}"


@pytest.mark.parametrize("seed", range(SEEDS))
def test_life_cycle_walk(browser, served, two, seed):
    h = _cell_plot(browser, served, **_hover(seed))
    by_path = truths(two)
    found, _ = check_all(h.page, by_path)
    assert not found, f"the first draw is wrong: {found}"
    life_walk(h, random.Random(SEED_BASE + 1200 + seed), STEPS, f"life cycle, seed {seed}", two, by_path, _FOCUS + _MINE)


# ------------------------------------------------------------------ a real store

def _link_store(store, path):
    """The real store, linked into the test server's data directory under its own kind of name (.zarr or .h5ad)."""
    link = os.path.splitext(str(path))[0] + os.path.splitext(store.rstrip('/'))[1]
    os.symlink(os.path.realpath(store), link)
    return link


def _real_store_walk_vocabulary(truth):
    """Colour and axis choices from what the store has: numeric and categorical obs columns, embeddings."""
    from annzarro.tests.browser.test_render_drift import OBS, _axis, _focus_gene  # noqa: F401
    import numpy as np
    numeric = [c for c in truth.obs.columns if truth.obs[c].dtype.kind in "fi"]
    categorical = [c for c in truth.obs.columns if str(truth.obs[c].dtype) == "category" and 1 < truth.obs[c].nunique() < 60]
    embeddings = [(k, v.shape[1]) for k, v in truth.obsm.items() if v.ndim == 2 and v.shape[1] >= 2]
    return numeric, categorical, embeddings, np


@pytest.mark.skipif(not os.environ.get("ANNZARRO_ORACLE_STORE"), reason="set ANNZARRO_ORACLE_STORE to walk a real (read-only) store")
@pytest.mark.parametrize("seed", range(SEEDS))
def test_real_store_walk(browser, tmp_path_factory, seed):
    from annzarro.tests.browser.test_render_drift import OBS
    from annzarro.tests.browser import test_render_drift as drift
    store = os.environ["ANNZARRO_ORACLE_STORE"]
    truth = oracle.store_truth(store)
    numeric, categorical, embeddings, _ = _real_store_walk_vocabulary(truth)
    assert numeric and embeddings, "the store has numeric obs columns and an embedding"
    favour = [e for e in embeddings if e[0] == os.environ.get("ANNZARRO_ORACLE_FAVOUR")]
    emb = lambda r: r.choice(favour if favour and r.random() < 0.7 else embeddings)       # noqa: E731

    def field(k, c):
        return {"type": "obsm", "key": k, "column": str(c)}
    first = embeddings[0]
    config = {"id": CP, "title": "Cell Plot 1", "x": field(first[0], 0), "y": field(first[0], 1), "z": None,
              "color": OBS(numeric[0])}
    # serve the store where it is (read only): the server of the other browser tests, its store a link to the real one
    from annzarro.tests.browser import test_focus_outside_subset as _focus
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    original = _focus._make_store
    _focus._make_store = lambda path: _link_store(store, path)
    try:
        proc, root, served_store = _serve(tmp_path_factory, "ui:\n  confirm_links: false\n")
    finally:
        _focus._make_store = original
    try:
        import numpy as np

        def quantile_of(c, q):
            v = truth.obs[c].to_numpy().astype(float)
            return float(np.nanquantile(v, q))

        def cut(r):
            """Colour a numeric column, bound its range inside the data, Hide outliers: the mask is now a real cut."""
            c = r.choice(numeric)
            lo, hi = sorted(r.sample([0.05, 0.2, 0.4, 0.6, 0.8, 0.95], 2))
            return (f"colour {c} within [{lo}, {hi}] quantile", _together(drift._axis(CP, "color", OBS(c)),
                                                                       _menu_control(CP, "color-min", "fill", repr(quantile_of(c, lo))),
                                                                       _menu_control(CP, "color-max", "fill", repr(quantile_of(c, hi)))))
        vocabulary = (
            [cut] * 3
            + [lambda r: ("centre at 0", drift._click(f"#center-colormap-{CP}"))] * 2
            + [lambda r: ("lock range", _menu_control(CP, "lock-range", "toggle"))]
            + [lambda r: ("colour range cleared", _together(_menu_control(CP, "color-min", "fill", ""), _menu_control(CP, "color-max", "fill", "")))]
            + [lambda r: (lambda c: (f"colour {c}", drift._axis(CP, "color", OBS(c))))(r.choice(numeric))] * 4
            + ([lambda r: (lambda c: (f"colour {c}", drift._axis(CP, "color", OBS(c))))(r.choice(categorical))] * 2 if categorical else [])
            + [lambda r: (lambda e: (f"x {e[0]} {e[1] % 5}", drift._axis(CP, "x", field(e[0], r.randrange(min(e[1], 5))))))(emb(r))] * 2
            + [lambda r: (lambda e: (f"y {e[0]}", drift._axis(CP, "y", field(e[0], r.randrange(min(e[1], 5))))))(emb(r))] * 2
            + [lambda r: (lambda n: (f"subset {n}", drift._subset(n)))(r.choice([500, 2000, None]))]
            + [lambda r: ("undo (toolbar)", drift._click(f"#plot-undo-{CP}"))]
            + [lambda r: ("hide NaN", _menu_control(CP, "hide-nan", "toggle"))] * 2
            + [lambda r: ("hide outliers", _menu_control(CP, "hide-outliers", "toggle"))] * 2
            + [lambda r: ("sort by colour", _menu_control(CP, "sort-by-color", "toggle"))]
            + [lambda r: ("log colour", _menu_control(CP, "log-color", "toggle"))]
            + [lambda r: ("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))]
            + [lambda r: (lambda e: (f"z {e[0]} {e[1] % 5}", drift._axis(CP, "z", field(e[0], r.randrange(min(e[1], 5))))))(emb(r))] * 2
            + [lambda r: ("3D (toolbar)", _menu_control(CP, "z-axis-toggle", "toggle"))] * 2)
        encoded = drift._encode(drift._view({CP: config}, [CP]))
        import urllib.parse
        link = f"{root}/?dataset_path={urllib.parse.quote(served_store, safe='/')}#view={encoded}"
        ctx, page = drift._new_page(browser)
        page.goto(link)
        try:
            page.click('.modal.show button.btn-primary:has-text("Open")', timeout=3000)
        except Exception:
            pass
        _settle(page, CP, "plot")

        class H:                    # the part of the harness life_walk uses
            def __init__(self):
                self.page = page

            def close(self):
                ctx.close()
        by_path = {os.path.realpath(served_store): truth, os.path.realpath(store): truth}
        found, _ = check_all(page, by_path)
        assert not found, f"the first draw is wrong: {found}"
        rng = random.Random(SEED_BASE + 1500 + seed)
        recipe = []
        if os.environ.get("ANNZARRO_ORACLE_RECIPE"):
            # the audit's shape on this store: a numeric colour, its range bounded inside the data, Hide outliers on, then one edit that
            # changes the range or the values (Log, Centre at 0, Reverse, a colour map): the mask changes under a trace written before
            recipe = [cut(rng), ("hide outliers", _menu_control(CP, "hide-outliers", "toggle")),
                      rng.choice([("log colour", _menu_control(CP, "log-color", "toggle")), ("centre at 0", drift._click(f"#center-colormap-{CP}")),
                                  ("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))])]
        life_walk(H(), rng, STEPS, f"real store, seed {seed}", (served_store, served_store), by_path, vocabulary, prefix=recipe)
    finally:
        proc.terminate()
        proc.wait(15)
