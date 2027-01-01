"""``annzarro export`` as a pipeline runs it: a dataset, a panel set from a file or from the dataset, panels, formats.

Real server and real browser (ANNZARRO_BROWSER, what is installed, or Playwright's Chromium). The fixture is the small
store of the other export tests. What is checked, in order:

1. a two-plot set from a file, ``--format png,svg``: four files, the sizes of the panel settings, the recipe in each,
   and each file **byte for byte what the page's own export hook returns** for that panel (the fidelity claim);
2. the same set saved into a copy of the dataset, exported by name, and as the dataset's default with no ``--panel-set``;
3. ``--panels`` by title, a closed panel with ``all``, a table left out;
4. a 3D panel draws something (the PNG is not one colour);
5. a panel that the memory check refuses: the others are written, the refusal text is in the result;
6. a load that never ends: exit 4 text, which panel, and no process left behind;
7. no browser: exit 3, the hint, nothing started.

Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro import __version__, export  # noqa: E402
from annzarro.core import dataset_panel_sets as ps  # noqa: E402
from annzarro.export import read_recipe  # noqa: E402
from annzarro.headless.driver import image_size  # noqa: E402
from annzarro.headless.errors import ExportTimeout  # noqa: E402
from annzarro.tests import zarr_compat  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")

UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"},
        "y": {"type": "obsm", "key": "X_umap", "column": "1"}}


def make_set(name="two-plots", extra_open=(), closed=(), configs=None):
    ids = ["cell-plot-1", "cell-plot-2", *extra_open]
    tiles = [{"type": "tile", "id": i} for i in ids]
    panel_configs = {
        "cell-plot-1": {"id": "cell-plot-1", "title": "By cell type", **UMAP,
                        "color": {"type": "obs", "key": "cell_type", "column": ""},
                        "exportWidth": 900, "exportHeight": 600, "scaleExport": False},
        "cell-plot-2": {"id": "cell-plot-2", **UMAP, "color": {"type": "layer", "key": "X", "column": "GENE004"},
                        "exportWidth": 700, "exportHeight": 700, "scaleExport": True},
    }
    for pid in closed:
        panel_configs[pid] = {"id": pid, **UMAP, "title": "Closed one", "exportWidth": 500, "exportHeight": 500,
                                  "scaleExport": False}
    panel_configs.update(configs or {})
    return {"name": name, "view": {"v": 1, "constants": {"focusedGene": "GENE004", "focusedCell": "cell_0011"},
                                   "layout": {"v": 1, "controlState": {},
                                              "hierarchy": [{"type": "split", "direction": "horizontal",
                                                             "panes": [{"percentage": 100 // len(tiles)}] * len(tiles),
                                                             "children": tiles}],
                                              "panelConfigs": panel_configs}}}


def split_recipe(data, fmt):
    """The file without its recipe, and the recipe as parsed JSON."""
    if fmt == "svg":
        text = data.decode("utf-8")
        match = re.search(r'<metadata id="annzarro-recipe"><annzarro:recipe[^>]*>(.*?)</annzarro:recipe></metadata>', text, re.S)
        return text.replace(match.group(0), ""), json.loads(export.svg_recipe_text(text))
    at, body, recipe = 8, data[:8], None
    while at < len(data):
        n = int.from_bytes(data[at:at + 4], "big")
        if data[at + 4:at + 8] == b"tEXt":
            recipe = json.loads(data[at + 8:at + 8 + n].split(b"\0", 1)[1])
        else:
            body += data[at:at + 12 + n]
        at += 12 + n
    return body, recipe


def underscored(value, path=""):
    """The keys of a parsed recipe that start with an underscore (a panel's bookkeeping, never a saved setting)."""
    if isinstance(value, dict):
        return [path + k for k in value if k.startswith("_")] + [p for k, v in value.items() for p in underscored(v, f"{path}{k}.")]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in underscored(v, f"{path}{i}.")]
    return []


def cli(args, cwd, env_extra=None):
    env = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""), **(env_extra or {}))
    return subprocess.run([sys.executable, "-m", "annzarro.cli", "export", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=600)


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    base = tmp_path_factory.mktemp("export_headless")
    store = base / "bm.zarr"
    shutil.copytree(FIXTURE, store)
    (base / "set.json").write_text(json.dumps(make_set()))
    return base, store


@pytest.fixture(scope="module")
def first_run(work):
    base, store = work
    out = base / "figs"
    proc = cli([str(store), "--panel-set", str(base / "set.json"), "--format", "png,svg", "--out", str(out), "--json"], base)
    return out, proc


def test_a_set_from_a_file_gives_a_file_per_panel_and_format_with_the_panels_sizes(first_run):
    out, proc = first_run
    assert proc.returncode == 0, proc.stderr + proc.stdout
    names = sorted(p.name for p in out.iterdir())
    assert names == ["cell-plot-1_By-cell-type.png", "cell-plot-1_By-cell-type.svg", "cell-plot-2.png", "cell-plot-2.svg"]
    doc = json.loads(proc.stdout)
    assert doc["annzarro"] == __version__ and doc["failed"] == [] and doc["panel_set"]["source"] == "file"
    sizes = {(w["panel"], w["format"]): (w["width"], w["height"]) for w in doc["written"]}
    assert sizes[("cell-plot-1", "png")] == (900, 600) and sizes[("cell-plot-2", "png")] == (1400, 1400)
    assert doc["browser"]["product"] and doc["browser"]["path"]


def test_every_figure_carries_its_recipe_and_the_browser_that_drew_it(first_run):
    out, proc = first_run
    product = json.loads(proc.stdout)["browser"]["product"]
    for path in out.iterdir():
        recipe = read_recipe(str(path))
        assert recipe["annzarro_version"] == __version__
        assert recipe["panel"] in ("cell-plot-1", "cell-plot-2")
        assert product in json.dumps(recipe), f"{path.name}: the recipe does not name the browser {product}"


def test_each_file_is_exactly_what_the_pages_own_export_hook_returns(work, first_run):
    from annzarro.headless.driver import Driver, image_bytes
    out, _ = first_run
    base, store = work
    program = export.find_browser()
    data_dir = export._serving_dir(store)
    dataset_path = str(data_dir / store.name)
    with export.LocalServer(data_dir) as server, Driver(program, server.root, server.token, timeout=120) as driver:
        export.store_fingerprint(server, dataset_path)
        driver.load(dataset_path)
        opened = driver.open_set(make_set(), dataset_path)
        assert opened.status == "success", opened
        driver.settle(["cell-plot-1", "cell-plot-2"])
        hook_images = {}
        for pid in ("cell-plot-1", "cell-plot-2"):
            for fmt in ("png", "svg"):
                hook_images[(pid, fmt)] = driver.page.evaluate(f"window.annzarroExport({json.dumps(pid)}, {json.dumps(fmt)})", timeout=120)
    for pid, stem in (("cell-plot-1", "cell-plot-1_By-cell-type"), ("cell-plot-2", "cell-plot-2")):
        for fmt in ("png", "svg"):
            hook = hook_images[(pid, fmt)]
            made = (out / f"{stem}.{fmt}").read_bytes()
            # the figure is the same bytes, the recipe apart. In a staged run one plot is on the page, and the recipe records it as
            # the page resolved it, as the hook does
            body_made, recipe_made = split_recipe(made, fmt)
            body_hook, recipe_hook = split_recipe(image_bytes(hook, fmt), fmt)
            assert body_made == body_hook, f"{pid} {fmt} differs from the hook"
            configs_made = recipe_made["panel_set"]["view"]["layout"]["panelConfigs"]
            configs_hook = recipe_hook["panel_set"]["view"]["layout"]["panelConfigs"]
            assert configs_made[pid] == configs_hook[pid], f"{pid} {fmt}: the exported panel's entry differs from the hook's"
            # a figure holds the exported plot and the panels it reads, and these two read none (utils/recipe-view.js)
            assert set(configs_made) == set(configs_hook) == {pid}, f"{pid} {fmt}: {sorted(configs_made)}"
            saved = make_set()["view"]["layout"]["panelConfigs"][pid]
            # one thing the page adds itself inside x, y, z and color, by name: `locked: false`. Nothing else may differ
            made_of = configs_made[pid]
            kept = {k: {j: w for j, w in made_of[k].items() if not (j == "locked" and w is False and j not in v)}
                    if isinstance(v, dict) else made_of[k] for k, v in saved.items()}
            assert kept == saved, f"{pid} {fmt}: a saved setting was changed"
            assert {k: v for k, v in recipe_made.items() if k != "panel_set"} == {k: v for k, v in recipe_hook.items() if k != "panel_set"}
            assert not underscored(recipe_made), f"{pid} {fmt}: the recipe holds an internal key: {underscored(recipe_made)}"


def test_an_svg_holds_its_webgl_layer_at_the_scale_chosen(work, first_run):
    """cell-plot-2 is 700 x 700 at 2x: the SVG keeps its size and embeds the points as a raster of 1400 pixels (the WebGL layer is drawn at Scale)."""
    import base64, re, struct
    from annzarro.headless.driver import Driver, image_bytes
    base, store = work
    program = export.find_browser()
    data_dir = export._serving_dir(store)
    dataset_path = str(data_dir / store.name)
    with export.LocalServer(data_dir) as server, Driver(program, server.root, server.token, timeout=120) as driver:
        export.store_fingerprint(server, dataset_path)
        driver.load(dataset_path)
        assert driver.open_set(make_set(), dataset_path).status == "success"
        driver.settle(["cell-plot-2"])
        hook = driver.page.evaluate("window.annzarroExport('cell-plot-2', 'svg')", timeout=120)
    svg = image_bytes(hook, "svg").decode("utf-8") if isinstance(image_bytes(hook, "svg"), bytes) else image_bytes(hook, "svg")
    widths = [struct.unpack(">I", base64.b64decode(m)[16:20])[0] for m in re.findall(r'<image[^>]*href="data:image/png;base64,([A-Za-z0-9+/=]+)', svg)]
    assert widths and set(widths) == {1400}, widths
    assert 'width="700"' in svg[:400]


@pytest.mark.parametrize("kind", ["v2", pytest.param("v3", marks=pytest.mark.skipif(not zarr_compat.ZARR_V3, reason="needs zarr >= 3: zarr 2 cannot write zarr format 3")), "h5ad"])
def test_a_set_saved_in_the_dataset_is_found_by_name_and_as_the_default(kind, tmp_path):
    from annzarro.tests.core.panel_sets_store import store_copy
    store = store_copy(kind, tmp_path, "bm")
    ps.save_set(store, "Figure 2", make_set("Figure 2"), default=True)
    named = cli([store, "--panel-set", "figure 2", "--out", str(tmp_path / "a")], tmp_path)
    assert named.returncode == 0, named.stderr
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == ["cell-plot-1_By-cell-type.png", "cell-plot-2.png"]
    assert 'Panel set "Figure 2" from the dataset' in named.stderr
    default = cli([store, "--out", str(tmp_path / "b")], tmp_path)         # no --panel-set: the dataset's default set
    assert default.returncode == 0, default.stderr
    assert "the default of the dataset" in default.stderr
    assert (tmp_path / "b" / "cell-plot-2.png").read_bytes() == (tmp_path / "a" / "cell-plot-2.png").read_bytes()


def test_panels_by_title_all_with_a_closed_panel_and_a_table_left_out(work, tmp_path):
    base, store = work
    doc = make_set(extra_open=("cell-table-1",), closed=("cell-plot-3",))
    path = tmp_path / "set.json"
    path.write_text(json.dumps(doc))
    by_title = cli([str(store), "--panel-set", str(path), "--panels", "by cell type", "--out", str(tmp_path / "t"), "--json"], tmp_path)
    assert by_title.returncode == 0, by_title.stderr
    assert [p.name for p in (tmp_path / "t").iterdir()] == ["cell-plot-1_By-cell-type.png"]
    everything = cli([str(store), "--panel-set", str(path), "--panels", "all", "--out", str(tmp_path / "all"), "--json"], tmp_path)
    assert everything.returncode == 0, everything.stderr
    result = json.loads(everything.stdout)
    assert sorted(w["panel"] for w in result["written"]) == ["cell-plot-1", "cell-plot-2", "cell-plot-3"]
    assert [s["panel"] for s in result["skipped"]] == ["cell-table-1"]
    assert {w["panel"]: (w["width"], w["height"]) for w in result["written"]}["cell-plot-3"] == (500, 500)
    asked = cli([str(store), "--panel-set", str(path), "--panels", "cell-table-1", "--out", str(tmp_path / "x")], tmp_path)
    assert asked.returncode == 2 and "no image export" in asked.stderr and not (tmp_path / "x").exists()


def test_a_3d_panel_draws_points(work, tmp_path):
    from PIL import Image
    base, store = work
    doc = make_set(configs={"cell-plot-2": {"id": "cell-plot-2", **UMAP, "z": {"type": "obsm", "key": "X_umap", "column": "0"},
                                             "color": {"type": "obs", "key": "cell_type", "column": ""},
                                             "exportWidth": 600, "exportHeight": 600, "scaleExport": False}})
    path = tmp_path / "set.json"
    path.write_text(json.dumps(doc))
    proc = cli([str(store), "--panel-set", str(path), "--panels", "cell-plot-2", "--out", str(tmp_path / "o")], tmp_path)
    assert proc.returncode == 0, proc.stderr
    image = Image.open(tmp_path / "o" / "cell-plot-2.png").convert("RGB")
    assert image.size == (600, 600)
    assert len(set(image.getdata())) > 20, "the 3D plot is a single colour: nothing was drawn"


def test_a_panel_the_memory_check_refuses_fails_alone_with_the_apps_text(work, tmp_path):
    base, store = work
    doc = make_set(configs={"cell-plot-2": {"id": "cell-plot-2", **UMAP, "exportWidth": 8000, "exportHeight": 8000,
                                            "scaleExport": False, "color": {"type": "layer", "key": "X", "column": "GENE004"}}})
    path = tmp_path / "set.json"
    path.write_text(json.dumps(doc))
    config = tmp_path / "site.yaml"
    config.write_text("ui:\n  memory:\n    heap_gb: 0.4\n")
    proc = cli([str(store), "--panel-set", str(path), "--out", str(tmp_path / "o"), "--config", str(config), "--json"], tmp_path)
    assert proc.returncode == 1, proc.stderr + proc.stdout
    result = json.loads(proc.stdout)
    assert [w["panel"] for w in result["written"]] == ["cell-plot-1"]
    assert result["failed"][0]["panel"] == "cell-plot-2" and result["failed"][0]["reason"]
    assert (tmp_path / "o" / "cell-plot-1_By-cell-type.png").exists() and not (tmp_path / "o" / "cell-plot-2.png").exists()


def _ours(mark):
    """The processes of one export run: its server and browser name their temporary directories (under ``mark``) on
    their command lines. Matching ``annzarro-export-`` alone would count the runs of tests on other workers."""
    import psutil
    return [p.pid for p in psutil.process_iter(["cmdline"])
            if any("annzarro-export-" in a and mark in a for a in (p.info["cmdline"] or []))]


def test_a_load_that_never_ends_is_exit_4_text_naming_the_panel_and_leaves_no_process(work, tmp_path, monkeypatch):
    import tempfile
    base, store = work
    mark = tmp_path / "run-temp"
    mark.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(mark))      # this run's server home and browser profile go here
    before = set(_ours(str(mark)))
    # the plots' data requests never answer: the figures cannot become final
    hold = ("const f = window.fetch; window.fetch = (u, ...a) => /\\/api\\/v1\\/data\\/(obsm|layer)\\//.test(String(u)) "
            "? new Promise(() => {}) : f(u, ...a);")
    with pytest.raises(ExportTimeout) as raised:
        export.export_panels(store, make_set(), out=tmp_path / "o", timeout=8, _page_script=hold)
    assert raised.value.exit_code == 4 and "cell-plot" in str(raised.value), str(raised.value)
    assert set(_ours(str(mark))) - before == set(), "the server or the browser outlived the run"
    assert not (tmp_path / "o").exists()


def test_no_browser_is_exit_3_with_the_hint_and_nothing_is_started(work, tmp_path):
    from annzarro.headless import browsers
    base, store = work
    empty = tmp_path / "empty"
    empty.mkdir()
    env = {"ANNZARRO_BROWSER": "", "PATH": str(empty), "PLAYWRIGHT_BROWSERS_PATH": str(empty), "HOME": str(empty),
           "LOCALAPPDATA": str(empty), "XDG_CACHE_HOME": str(empty), "USERPROFILE": str(empty)}
    if browsers.find_browser(None, env=env, which=lambda name: None) is not None:
        pytest.skip("this platform finds a browser in a fixed place, which no environment hides")
    proc = cli([str(store), "--panel-set", str(base / "set.json"), "--out", str(tmp_path / "o")], tmp_path, env_extra=env)
    assert proc.returncode == 3, proc.stderr
    assert "no Chrome, Chromium or Edge was found" in proc.stderr and "--browser PATH" in proc.stderr
    assert not (tmp_path / "o").exists()


@pytest.mark.parametrize("background", ["opaque", "transparent"])
def test_a_figure_made_again_has_the_size_scale_and_background_it_was_first_given(work, tmp_path, background):
    base, store = work
    doc = make_set(configs=None if background == "opaque" else {"cell-plot-1": {
        "id": "cell-plot-1", **UMAP, "color": {"type": "obs", "key": "cell_type", "column": ""},
        "exportWidth": 900, "exportHeight": 600, "scaleExport": False, "exportTransparent": False}})
    (tmp_path / "set.json").write_text(json.dumps(doc))
    first = cli([str(store), "--panel-set", str(tmp_path / "set.json"), "--panels", "cell-plot-1", "--format", "png,svg", "--out",
                 str(tmp_path / "first"), "--width", "640", "--height", "480", "--scale", "1.5", "--background", background, "--json"], tmp_path)
    assert first.returncode == 0, first.stderr + first.stdout
    for old in sorted((tmp_path / "first").iterdir()):
        fmt = old.suffix[1:]
        new = tmp_path / f"again-{fmt}.{fmt}"
        proc = cli([str(store), "--from", str(old), "--out", str(new), "--json"], tmp_path)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        was, is_now = split_recipe(old.read_bytes(), fmt), split_recipe(new.read_bytes(), fmt)
        assert is_now[1]["export"] == was[1]["export"], "a copy of a copy is made the same way"
        assert image_size(new.read_bytes(), fmt) == image_size(old.read_bytes(), fmt)
        assert was[1]["export"].get("transparent", False) is (background == "transparent")
        assert was[1]["export"]["scale"] == 1.5, "the Scale chosen, for an SVG too"


def test_a_dataset_without_names_is_drawn_by_numbers_and_the_command_says_so(work, tmp_path):
    import zarr
    store = tmp_path / "numbers.zarr"
    shutil.copytree(work[1], store)
    root = zarr.open_group(str(store), mode="r+")
    for table in ("obs", "var"):
        del root[table][root[table].attrs.get("_index", "_index")]
    zarr.consolidate_metadata(str(store))
    (tmp_path / "set.json").write_text(json.dumps(make_set(configs={"cell-plot-2": {"id": "cell-plot-2", **UMAP, "color": {
        "type": "layer", "key": "X", "column": "4", "locked": True}, "exportWidth": 700, "exportHeight": 700, "scaleExport": False}})))
    done = cli([str(store), "--panel-set", str(tmp_path / "set.json"), "--format", "png", "--out", str(tmp_path / "figs"), "--yes"], tmp_path)
    assert done.returncode == 0, done.stderr + done.stdout
    assert len(list((tmp_path / "figs").iterdir())) == 2
    assert "does not hold the names of its cells and genes: numbers stand in their place" in done.stderr + done.stdout
    assert "A cell or gene chosen earlier, in a link, a panel set or another dataset, is found by its number alone" in done.stderr + done.stdout
