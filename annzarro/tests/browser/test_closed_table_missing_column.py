"""A Count Plot over a closed Cell Table: one build per cells shown, and a filter column the dataset lacks is said.

Reported (0.8.3 test server, a 95.6M-cell dataset): after a panel set opened it, the browser asked for
obs.Age three times a second for as long as the page stayed (155 requests in 52 s, each a 404: the
dataset has no Age). A Cell Count Plot had a closed Cell Table, filtered on Age, as a set.

The cause: on a dataset whose cell names stay on the server, the Count Plot (utils/group-host.js) could
not read the selection the background build made for the closed table (it matched it by name, on a plain
array of names only), so it asked the table resolver again, and the resolver built the table again although
it had just built it for the same cells. Every build read the table's columns; a column present comes from
the cache (the loop ran silently, rebuilding the table), one missing is asked again each time. And a
build whose filter reads a column the dataset lacks ended "ready" with a filter that means nothing.

Three stores: A (3,000 cells, obs Age), C (300,000 cells, Age) and B (300,000 cells, no Age); cell names
are kept on the server above 100,000 cells, so C and B show a subset of 100,000 whose names stay there.
The page holds the closed table "Old" (Age = Old) and a Count Plot with it as a set.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import re
import urllib.parse

import numpy as np
import pytest

from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.e2e.dsb_servers import Session, _require, start
from annzarro.tests.server.test_categorical_codes import _categorical
from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.ui_helpers import open_dataset
from annzarro.tests.zarr_compat import open_group

TABLE, COUNT = "cell-table-Old", "cell-count-C"
SETTLE_S = 3


def _store(path, n_obs, age):
    rng = np.random.default_rng(n_obs + age)
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", rng.random((n_obs, 3), dtype=np.float32))
    _array(root.create_group("obsm"), "X_umap", rng.random((n_obs, 2)).astype(np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(n_obs)], {"total_counts": rng.random(n_obs) * 1000})
    cols = ["total_counts"]
    if age:
        _categorical(root["obs"], "Age", rng.integers(0, 2, n_obs), ["Young", "Old"])
        cols.append("Age")
    root["obs"].attrs["column-order"] = cols
    _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": np.zeros(3)})


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("closed_missing")
    data = tmp / "data"
    data.mkdir()
    _store(data / "a.zarr", 3_000, True)
    _store(data / "c.zarr", 300_000, True)
    _store(data / "b.zarr", 300_000, False)
    cfg = tmp / "names.yaml"
    cfg.write_text("ui:\n  defaults:\n    names_on_demand_above: 100000\n")
    base, proc = start(tmp, data, extra=("--config", str(cfg)))
    yield base, {k: str(data / f"{k}.zarr") for k in "abc"}
    proc.terminate()
    proc.wait(20)


def _link(base, store):
    table = {"id": TABLE, "title": "Old", "columns": [{"column": "", "key": "Age", "type": "obs"}],
             "searchBuilderEnabled": True, "searchBuilderConfig": {"criteria": [
                 {"condition": "=", "data": "Age", "origData": "obs_Age_main", "type": "string", "value": ["Old"]}],
                 "logic": "AND"}, "searchText": "", "_closed": True}
    count = {"id": COUNT, "title": "Count", "version": 1, "mode": "bar",
             "x": {"source": {"type": "obs", "key": "total_counts"}},
             "sets": [{"source": {"type": "table", "key": TABLE}}]}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": COUNT, "controlsVisible": True}],
                               "controlState": {COUNT: True}, "panelConfigs": {TABLE: table, COUNT: count}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


BUILDS = ("async () => { const { TableResolver } = await import('/static/js/utils/table-resolver.js');"
          " return TableResolver.buildsStarted; }")
SUMMARY = f"""() => {{ const b = document.querySelector(`.tile[data-tile-id="{COUNT}"] .plot-status .ps-summary`);
    return b ? b.textContent.replace(/\\s+/g, ' ').trim() : null; }}"""
DRAWN = f"""() => {{
    const gd = document.querySelector(`.tile[data-tile-id="{COUNT}"] .js-plotly-plot`);
    return !!(gd && gd.data && gd.data.length) && !document.querySelector(`.tile[data-tile-id="{COUNT}"]`).innerText.includes('could not');
}}"""


def _session(base, store):
    s = Session(base, width=1400, height=1000)
    asked = []
    s.page.on("request", lambda r: asked.append(r.url)
              if "/data/obs" in r.url and "columns=Age" in r.url and "b.zarr" in urllib.parse.unquote(r.url) else None)
    s.page.goto(_link(base, store["a"]))
    s.page.wait_for_function(DRAWN, timeout=60_000)
    return s, asked


def test_a_closed_table_on_names_kept_on_the_server_is_built_once(stores):
    """The column is there (C): the table is built for its cells, the plot draws from it, and no build follows."""
    base, store = stores
    s, _ = _session(base, store)
    page = s.page
    try:
        open_dataset(page, store["c"])
        page.wait_for_function("() => document.getElementById('cell-count').textContent.includes('of 300,000')",
                               timeout=60_000)
        try:
            page.wait_for_function(DRAWN, timeout=30_000)
        except Exception:
            pytest.fail(f"the Count Plot is not drawn on C; table builds started so far: {page.evaluate(BUILDS)}")
        built = page.evaluate(BUILDS)
        expect_stays(lambda: page.evaluate(BUILDS) == built,
                     "a rebuild loop shows as builds that keep starting; nothing ends it to wait on",
                     page=page, seconds=SETTLE_S, interval=0.25)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_filter_column_the_dataset_lacks_is_said_and_not_asked_for(stores):
    """The column is missing (B): the plot says so, its strip counts no cells (not A's), the server is not asked
    for the column, and nothing is built again."""
    base, store = stores
    s, asked = _session(base, store)
    page = s.page
    try:
        open_dataset(page, store["b"])
        try:
            page.wait_for_function(f"""() => document.querySelector(`.tile[data-tile-id="{COUNT}"]`).innerText
                                       .includes('obs.Age, which is not in this dataset')""", timeout=30_000)
        except Exception:
            pytest.fail(f"the Count Plot does not say obs.Age is missing; {len(asked)} requests for it so far")
        # the strip counts what the plot draws: nothing, not the cells of the drawing that was there (A's)
        def counts_nothing():
            summary = page.evaluate(SUMMARY) or ""
            assert not re.search(r"\d[\d,]* cells", summary), f"the strip counts cells it does not draw: {summary!r}"
            return True
        built = page.evaluate(BUILDS)
        expect_stays(lambda: counts_nothing() and not asked and page.evaluate(BUILDS) == built,
                     "a request or rebuild loop shows as requests that keep coming; nothing ends it to wait on",
                     page=page, seconds=SETTLE_S, interval=0.25)
        assert asked == [], f"{len(asked)} requests for obs.Age on a dataset without it"
        assert s.errors == [], s.errors
    finally:
        s.close()
