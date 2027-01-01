"""The image of a Cell-Gene Plot says how many cells it shows, and why not all, in the words the plot has on screen.

The user looks at a part of the cells, unticks groups of the plot, or has more cells than a swarm draws; then saves the plot by a button of
Plot options, the camera, Copy or `annzarro export`. The notice stands above the plot's own title, totals and names, not over them.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import html
import io
import re

import pytest
from PIL import Image

from annzarro import export
from annzarro.tests.browser.test_back_ends_the_load import page  # noqa: F401  (a fixture: Chromium and WebKit)
from annzarro.tests.browser.test_image_and_its_recipe import _open, _press, _quiet, server  # noqa: F401  (a fixture: the small store, served)
from annzarro.tests.browser.test_status_strip import SUBSET
from annzarro.tests.integration.test_export_headless import cli, split_recipe

P = "cell-gene-A"
GROUPS = {"type": "obs", "key": "cell_type"}
BASE = {"version": 1, "mode": "dots", "cellAxis": GROUPS, "sections": [{"gene": "GENE004"}, {"gene": "GENE005"}]}
KINDS = {"dots": {}, "heatmap": {"mode": "heatmap"}, "3-D": {"view": "3d"}, "box": {"mode": "box", "boxes": "group_cells"},
         "violin": {"mode": "violin", "boxes": "group_cells"}, "swarm": {"mode": "swarm", "boxes": "group_cells"}, "box of genes": {"mode": "box", "boxes": "group_genes"}}
FEWER = {**GROUPS, "unticked": ["c:Kupffer"]}
#: the notice's short words; the tags on the plot's strip say more
PART, UNTICKED, SAMPLE = "of 200 cells shown", "66 filtered out", "a sample; the statistics use all"
NOTICE = """() => { const own = (document.querySelector('.tile .js-plotly-plot').layout.annotations || []).filter((one) => one.name === 'coverage-notice');
    return own.map((one) => one.text); }"""
#: the SVG that a bitmap is made of, and where the parts of the off-screen plot stand
WATCH = """() => { const plotly = window.Plotly, made = plotly.newPlot, written = plotly.Snapshot.svgToImg; window.__svgs = []; window.__stands = [];
    plotly.Snapshot.svgToImg = function (o) { window.__svgs.push(o.svg); return written.apply(this, arguments); };
    plotly.newPlot = async function (div, data, layout, config) { const out = await made.apply(this, arguments);
        if (config && config._exportedPlot) { const from = div.getBoundingClientRect(), top = from.top, at = (el) => { const r = el.getBoundingClientRect(); return [r.top - top, r.bottom - top, r.height, el.textContent, r.left, r.right]; };
            const all = [...div.querySelectorAll('g.annotation')], own = all.filter((el) => el.textContent.includes('cells shown'));
            window.__stands.push({ own: own.map(at), rest: [...all.filter((el) => !own.includes(el)), ...div.querySelectorAll('.gtitle, .xtick, .legend, .colorbar, .plot, .gl-container')].map(at).filter((r) => r[2] > 0) }); }
        return out; }; }"""


def _text(svg):
    """The words of an SVG, without its tags and spaces."""
    return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]*>", "", svg)))


def _lines(page):  # noqa: F811
    """What the plot on screen says, line by line."""
    said = page.evaluate(NOTICE)
    assert len(said) == 1, f"the case: the plot leaves cells out and says so: {said}"
    return [_text(line) for line in said[0].split("<br>")]


def _over(stands):
    """The parts of the plot that the notice of an image lies on."""
    top, bottom, _, _, left, right = stands["own"][0]
    return top, [rest for rest in stands["rest"] if rest[0] < bottom - 1 and rest[4] < right and rest[5] > left]


def _budget(page, cells):  # noqa: F811
    """A swarm draws at most 100,000 cells; here the server is asked for fewer, as if the dataset had more."""
    def fewer(route):
        body = route.request.post_data_json if route.request.method == "POST" else None
        if not (isinstance(body, dict) and isinstance(body.get("points"), dict)):
            return route.fallback()
        return route.continue_(post_data={**body, "points": {**body["points"], "budget": cells}})
    page.route("**/*", fewer)


@pytest.mark.parametrize("kind", KINDS)
def test_a_part_of_the_cells_is_named_in_the_image_of_every_kind(page, server, kind):  # noqa: F811
    _open(page, server, {P: {**BASE, **KINDS[kind]}}, subset=SUBSET)
    lines = _lines(page)
    assert PART.replace(" ", "") in lines[0], lines
    page.evaluate(WATCH)
    _quiet(page, P)      # a bitmap: 3-D has no SVG
    words = _text(page.evaluate("() => window.__svgs[window.__svgs.length - 1]"))
    assert all(line in words for line in lines), f"the image says what the plot says: {lines}"


@pytest.mark.parametrize("kind", ["dots", "box"])
def test_groups_unticked_in_the_plot_are_named_in_its_image(page, server, kind):  # noqa: F811
    _open(page, server, {P: {**BASE, **KINDS[kind], "cellAxis": FEWER}})
    lines = _lines(page)
    assert any(UNTICKED.replace(" ", "") in line for line in lines), lines
    words = _text(split_recipe(_quiet(page, P, "svg"), "svg")[0])
    assert all(line in words for line in lines), f"the image says what the plot says: {lines}"


def test_a_swarm_that_draws_a_sample_says_so_in_its_image(page, server):  # noqa: F811
    _budget(page, 60)
    _open(page, server, {P: {**BASE, **KINDS["swarm"]}})
    lines = _lines(page)
    assert any(SAMPLE.replace(" ", "") in line for line in lines), lines
    words = _text(split_recipe(_quiet(page, P, "svg"), "svg")[0])
    assert all(line in words for line in lines), f"the image says what the plot says: {lines}"


@pytest.mark.parametrize("way", ["png", "jpeg", "webp", "camera", "copy"])
def test_every_way_out_names_the_part_of_the_cells(page, server, way):  # noqa: F811
    _open(page, server, {P: {**BASE, "look": {"exportTransparent": False}}}, subset=SUBSET)
    lines = _lines(page)
    page.evaluate(WATCH)
    if way == "copy":
        page.evaluate("() => { Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { write: async (items) => { await items[0].getType('image/png'); } } }); }")
        page.locator(".tile .js-plotly-plot").first.click(position={"x": 5, "y": 5})
        page.locator(".tile button:has-text('Plot options')").first.click()
        page.locator("[data-popover='plot-options'] .az-pop-copy-btn").first.click()
        page.wait_for_function("() => window.__svgs.length > 0", timeout=60000)
    else:
        how = "camera" if way == "camera" else "full"
        with page.expect_download(timeout=60000):
            _press(page, P, "png" if how != "full" else way, how)
    words = _text(page.evaluate("() => window.__svgs[window.__svgs.length - 1]"))
    assert all(line in words for line in lines), f"the image says what the plot says: {lines}"


@pytest.mark.parametrize("kind", ["dots", "heatmap", "3-D", "box", "swarm"])
def test_the_notice_stands_above_what_the_plot_has_there(page, server, kind):  # noqa: F811
    _open(page, server, {P: {**BASE, **KINDS[kind], "totals": True, "titles": {"plot": "Two genes"}, "look": {"exportTransparent": False, "fontSize": 21}}}, subset=SUBSET)
    page.evaluate(WATCH)
    _quiet(page, P)
    stands = page.evaluate("() => window.__stands")
    assert len(stands) == 1 and len(stands[0]["own"]) == 1, f"the image has the notice, once: {stands}"
    assert any("Two genes" in rest[3] for rest in stands[0]["rest"]), "the case: the plot has a title"
    top, over = _over(stands[0])
    assert top >= 0 and not over, f"nothing of the plot under it: {over}"


LOW = {**BASE, "sections": [{"gene": f"GENE{i:03d}"} for i in range(12)], "cellAxis": FEWER, "totals": True, "titles": {"plot": "Two genes"}}
SIZE = {"exportWidth": 600, "export2x": False, "exportTransparent": False}
#: lines of the notice -> the lowest image with room for it: 15 px a line and 16, and the 100 px that is the lowest image one can ask for
TURN = {2: 146, 3: 161}


@pytest.mark.parametrize("lines, height", [(3, 200), (3, 161), (3, 160), (3, 120), (3, 100), (2, 146), (2, 145)])
def test_a_low_image_is_made_and_has_the_notice(page, server, lines, height):  # noqa: F811
    _open(page, server, {P: {**LOW, "cellAxis": FEWER if lines == 3 else GROUPS, "look": {**SIZE, "exportHeight": height}}}, subset=SUBSET)
    assert len(_lines(page)) == lines, "the case: a part of the cells, and a group unticked in the longer one"
    page.evaluate(WATCH)
    picture = Image.open(io.BytesIO(_quiet(page, P)))
    stands = page.evaluate("() => window.__stands")[0]
    assert picture.size == (600, height) and len(stands["own"]) == 1, (picture.size, stands["own"])
    top, over = _over(stands)
    assert top >= 0 and (not over or height < TURN[lines]), f"over nothing of the plot where there is room: {over}"


def test_the_command_makes_low_images_too(server, tmp_path):  # noqa: F811
    layout = {"v": 1, "controlState": {}, "panelConfigs": {f"cell-gene-{h}": {"id": f"cell-gene-{h}", "title": str(h), **LOW, "look": {**SIZE, "exportHeight": h}} for h in (100, 120)},
              "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": [{"type": "tile", "id": f"cell-gene-{h}"} for h in (100, 120)]}]}
    export.export_panels(server[1] / "fixture_small.zarr", {"name": "low", "view": {"v": 1, "layout": layout, "subset": SUBSET}}, formats="svg", out=tmp_path, timeout=240)
    files = sorted(tmp_path.glob("*.svg"))
    assert len(files) == 2 and all(PART.replace(" ", "") in _text(split_recipe(file.read_bytes(), "svg")[0]) for file in files), files


def test_the_command_names_the_part_of_the_cells(server, tmp_path):  # noqa: F811
    kinds = ["dots", "3-D", "box", "swarm"]
    ids = [f"cell-gene-{i}" for i in range(1, len(kinds) + 1)]
    layout = {"v": 1, "controlState": {}, "panelConfigs": {i: {"id": i, "title": k, **BASE, **KINDS[k]} for i, k in zip(ids, kinds)},
              "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 25}] * 4, "children": [{"type": "tile", "id": i} for i in ids]}]}
    export.export_panels(server[1] / "fixture_small.zarr", {"name": "part", "view": {"v": 1, "layout": layout, "subset": SUBSET}}, formats="svg", out=tmp_path, timeout=240)
    files = sorted(tmp_path.glob("*.svg"))
    assert len(files) == len(kinds), files
    silent = [file.name for file in files if PART.replace(" ", "") not in _text(split_recipe(file.read_bytes(), "svg")[0])]
    assert not silent, "every image says how many cells it shows"


def test_a_figure_made_again_from_its_file_has_the_notice_once(page, server, tmp_path):  # noqa: F811
    _open(page, server, {P: BASE}, subset=SUBSET)
    (tmp_path / "figure.png").write_bytes(_quiet(page, P))
    done = cli([str(server[1] / "fixture_small.zarr"), "--from", str(tmp_path / "figure.png"), "--out", str(tmp_path / "again.svg")], tmp_path)
    assert done.returncode == 0, done.stderr
    assert _text(split_recipe((tmp_path / "again.svg").read_bytes(), "svg")[0]).count(PART.replace(" ", "")) == 1
