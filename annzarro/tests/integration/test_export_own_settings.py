"""`annzarro export` makes each plot as its own Export section says, whatever kind of plot it is. The user set Width, Height, 2x resolution or Transparent
background in a Cell Count Plot or a Cell-Gene Plot, saved the panel set, and runs the command on it.

Real server and real browser. Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import io
import json
from xml.etree import ElementTree

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from PIL import Image  # noqa: E402

from annzarro.tests.integration.test_export_headless import UMAP, cli, work  # noqa: E402,F401  (`work` is a fixture)

GROUP = {"type": "obs", "key": "cell_type", "column": ""}
KINDS = {"cell-count": {"version": 1, "mode": "bar", "x": {"source": GROUP}},
         "cell-gene": {"version": 1, "mode": "dots", "cellAxis": GROUP, "sections": [{"gene": "GENE004"}, {"gene": "GENE005"}]}}

ALL_KINDS = {**KINDS, "cell-plot": {**UMAP, "color": GROUP}, "gene-plot": {"x": {"type": "layer", "key": "X", "column": "cell_0000"}, "y": {"type": "layer", "key": "X", "column": "cell_0001"}, "z": None}}


def _export(store, folder, looks, *options, kinds=KINDS, **view):
    """One Count Plot and one Cell-Gene Plot (or one of each of `kinds`) for each of `looks`; {(kind, name of the look, format): the file}."""
    configs = {f"{pid}-{name}": {"id": f"{pid}-{name}", **config, **(look if "styleDefault" in look else {"look": look} if look else {})} for name, look in looks.items() for pid, config in kinds.items()}
    layout = {"v": 1, "controlState": {}, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(configs)}] * len(configs),
                                                         "children": [{"type": "tile", "id": i} for i in configs]}], "panelConfigs": configs}
    (folder / "set.json").write_text(json.dumps({"name": "s", "view": {"v": 1, "layout": layout, **view}}))
    done = cli([str(store), "--panel-set", str(folder / "set.json"), "--format", "png,svg", "--out", str(folder / "out") + "/", *options], folder)
    assert done.returncode == 0, done.stderr
    return {(pid, name, format): next((folder / "out").glob(f"{pid}-{name}*.{format}")).read_bytes() for name in looks for pid in kinds for format in ("png", "svg")}


def _made(data, format):
    """(width, height) and whether it has a background."""
    if format == "png":
        image = Image.open(io.BytesIO(data)).convert("RGBA")
        return image.size, image.getpixel((1, 1))[3] == 255
    root = ElementTree.fromstring(data)
    size = tuple(int(float(root.get(side))) for side in ("width", "height"))
    # Plotly draws the background as a rectangle of the image's size, directly under the root
    return size, any((int(float(one.get("width", 0))), int(float(one.get("height", 0)))) == size and "fill-opacity: 0;" not in one.get("style", "") for one in root.findall("{http://www.w3.org/2000/svg}rect"))


#: the one setting -> the size in pixels of the PNG, the size of the SVG, whether there is a background
SET = {"width": ({"exportWidth": 700}, (1400, 1600), (700, 800), False), "height": ({"exportHeight": 500}, (2400, 1000), (1200, 500), False),
       "once": ({"export2x": False}, (1200, 800), (1200, 800), False), "background": ({"exportTransparent": False}, (2400, 1600), (1200, 800), True),
       "all": ({"exportWidth": 640, "exportHeight": 480, "export2x": False, "exportTransparent": False}, (640, 480), (640, 480), True)}


@pytest.fixture(scope="module")
def made(work, tmp_path_factory):  # noqa: F811
    return _export(work[1], tmp_path_factory.mktemp("own"), {name: row[0] for name, row in SET.items()})


@pytest.mark.parametrize("setting", SET)
@pytest.mark.parametrize("kind", KINDS)
def test_what_is_set_in_the_plot_counts(made, kind, setting):
    _, png, svg, background = SET[setting]
    assert (_made(made[kind, setting, "png"], "png"), _made(made[kind, setting, "svg"], "svg")) == ((png, background), (svg, background))


def test_nothing_set_is_the_default_and_the_commands_own_options_come_first(work, tmp_path):  # noqa: F811
    """Holds what is right already."""
    for name, options, look, size, background in (("plain", (), {}, (1200, 800), False),
                                                 ("named", ("--width", "600", "--height", "400", "--scale", "1", "--background", "opaque"), {"exportWidth": 900, "exportTransparent": True}, (600, 400), True)):
        folder = tmp_path / name
        folder.mkdir()
        for (kind, _, format), data in _export(work[1], folder, {name: look}, *options).items():
            scale = 2 if (name, format) == ("plain", "png") else 1
            assert _made(data, format) == ((size[0] * scale, size[1] * scale), background), (kind, name, format)


@pytest.fixture(scope="module")
def styled(work, tmp_path_factory):  # noqa: F811
    """The user made a style the session's default (size, 2x off, a background) and saved the set: a plot of each kind on Default, and one with a look of its own that names none of them."""
    flat = SET["all"][0]
    styles = {kind: {f"look.{key}": value for key, value in flat.items()} if kind in KINDS else {**flat, "scaleExport": flat["export2x"]} for kind in ALL_KINDS}
    return _export(work[1], tmp_path_factory.mktemp("styled"), {"follows": {"styleDefault": True}, "own": {"styleDefault": False}}, kinds=ALL_KINDS, sessionStyles=styles)


@pytest.mark.parametrize("kind", ALL_KINDS)
def test_the_sessions_default_style_counts_for_a_plot_on_default(styled, kind):
    """As the plot's own button makes it. For a Cell Plot and a Gene Plot it holds what is right already."""
    assert [_made(styled[kind, "follows", format], format) for format in ("png", "svg")] == [((640, 480), True)] * 2
    assert _made(styled[kind, "own", "png"], "png") == ((2400, 1600), False), "one with a look of its own does not follow it"


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("format", ["png", "svg"])
def test_a_figure_made_again_has_the_plots_own_settings_too(made, work, tmp_path, kind, format):  # noqa: F811
    """The user has the figure and runs `annzarro export --from` on it."""
    (tmp_path / f"old.{format}").write_bytes(made[kind, "all", format])
    done = cli([str(work[1]), "--from", str(tmp_path / f"old.{format}"), "--out", str(tmp_path / f"new.{format}")], tmp_path)
    assert done.returncode == 0, done.stderr
    assert _made((tmp_path / f"new.{format}").read_bytes(), format) == ((640, 480), True)
