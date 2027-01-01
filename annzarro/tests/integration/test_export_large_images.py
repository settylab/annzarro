"""An image larger than the browser can draw: it gives a smaller canvas, or none, without an error. No file is written then, and the plot is named.
A user comes there by the command with a size and no scale (2x is the default), or by a size set in the plot. The Export button: browser/test_export_button_large.py.

Real server and real browser. Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import anndata
import numpy as np
import pandas as pd
import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from PIL import Image  # noqa: E402

from annzarro import export  # noqa: E402
from annzarro.tests.integration.test_export_headless import UMAP, cli, make_set, work  # noqa: E402,F401  (`work` is a fixture)

SAID = "This browser cannot draw an image this large. Lower its size or its scale."
P1, P2 = "cell-plot-1", "cell-plot-2"
#: nothing is forced at the real sizes; these stand for what a browser short of memory does at any size
#: some traces are not drawn, and WebGL has its own error for it
PART_MISSING = """(() => { const short = new WeakSet(); let draws = 0;
    for (const P of [WebGLRenderingContext, WebGL2RenderingContext]) { const { drawArrays, drawElements, getError } = P.prototype;
        const some = (own) => function (...given) { if (++draws % 2 === 0) { short.add(this); return undefined; } return own.apply(this, given); };
        P.prototype.drawArrays = some(drawArrays); P.prototype.drawElements = some(drawElements);
        P.prototype.getError = function () { return short.delete(this) ? 0x0505 : getError.call(this); }; } })()"""
#: the canvas is taken back at the last moment there is: as its picture is read
TAKEN_BACK = """(() => { const read = HTMLCanvasElement.prototype.toDataURL; HTMLCanvasElement.prototype.toDataURL = function (...given) {
    const gl = this.isConnected && this.getContext('webgl'), taken = gl && gl.getExtension('WEBGL_lose_context'); if (taken) taken.loseContext();
    return read.apply(this, given); }; })()"""


def _set(tmp_path, **plot):
    """Two Cell Plots, the first with the settings given and no scale of its own."""
    doc = make_set()
    configs = doc["view"]["layout"]["panelConfigs"]
    configs[P1] = {k: v for k, v in configs[P1].items() if not k.startswith("export") and k != "scaleExport"} | plot
    path = tmp_path / "set.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _points(path):
    """How many pixels have a colour of their own."""
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(int)
    return int(((rgb.max(-1) - rgb.min(-1)) > 40).sum())


@pytest.mark.parametrize("size", [("--width", "5000"), ("--height", "5000"), ("--width", "3800", "--height", "3800")], ids=" ".join)
def test_a_size_the_browser_cannot_draw_writes_no_file(work, tmp_path, size):  # noqa: F811
    """The first two had their points beside their places, the third had none."""
    done = cli([str(work[1]), "--panel-set", str(_set(tmp_path)), "--panels", P1, "--out", str(tmp_path / "out") + "/", *size], tmp_path)
    assert not list(tmp_path.glob("out/*")), done.stderr
    assert done.returncode == 1 and f"{P1}: {SAID}" in done.stderr, done.stderr


def test_a_size_set_in_the_plot_too_and_the_other_plots_are_told_if_they_have_no_points(work, tmp_path):  # noqa: F811
    done = cli([str(work[1]), "--panel-set", str(_set(tmp_path, exportWidth=3800, exportHeight=3800, scaleExport=True)), "--out", str(tmp_path / "out") + "/", "--json"], tmp_path)
    told = json.loads(done.stdout)
    assert {"panel": P1, "reason": SAID} in told["failed"], told
    assert {w["panel"] for w in told["written"]} | {f["panel"] for f in told["failed"]} == {P1, P2}
    assert all(_points(w["path"]) for w in told["written"]), "what is written has its points"


@pytest.mark.parametrize("size", [("--width", "4096", "--height", "800"), ("--width", "3500", "--height", "3500"), ("--width", "4096", "--height", "3000")], ids=" ".join)
def test_the_sizes_just_below_are_drawn(work, tmp_path, size):  # noqa: F811
    """Holds what is right already."""
    done = cli([str(work[1]), "--panel-set", str(_set(tmp_path)), "--panels", P1, "--out", str(tmp_path / "out") + "/", *size], tmp_path)
    assert done.returncode == 0, done.stderr
    (path,) = tmp_path.glob("out/*.png")
    assert Image.open(path).size == (2 * int(size[1]), 2 * int(size[3])) and _points(path)


@pytest.mark.parametrize("path", ["", "full"], ids=["drawn once", "drawn twice"])
@pytest.mark.parametrize("what", [None, PART_MISSING, TAKEN_BACK], ids=["nothing", "a part of the points", "all points at the last moment"])
def test_what_is_missing_when_the_memory_runs_out_is_seen(work, tmp_path, what, path):  # noqa: F811
    done = export.export_panels(str(work[1]), str(_set(tmp_path, exportWidth=900, exportHeight=600)), panels=[P1], formats=["png"], out=str(tmp_path / "out") + "/",
                                _page_script=f"window.__azExportPath = '{path}';{what or ''}")
    if what is None:
        assert done.ok and _points(done.written[0].path)
    else:
        assert not done.written and done.failed == [{"panel": P1, "reason": SAID}], done


@pytest.fixture(scope="module")
def gaps(work):  # noqa: F811
    """The store with a level that has no cell, a level whose cells have no place, and a column without a value."""
    data = anndata.read_zarr(work[1])
    n = data.n_obs
    data.obs["two"] = pd.Categorical(np.where(np.arange(n) % 2, "b", "a"), categories=["a", "b", "never"])
    data.obs["nothing"] = np.full(n, np.nan)
    data.obs["only_a"] = np.where(np.arange(n) % 2, np.nan, np.arange(n, dtype=float))
    path = work[0] / "gaps.zarr"
    data.write_zarr(path)
    return path


def _by(key, **more):
    return {"type": "obs", "key": key, "column": "", **more}


NO_POINT = {"every value missing": {"color": _by("two"), "x": _by("nothing"), "y": _by("nothing")}, "every level hidden": {"color": _by("two", hiddenLevels=["a", "b"])},
            "a level without a point": {"color": _by("two"), "x": _by("only_a")}, "a level without a cell": {"color": _by("two")}, "a colour without a value": {"color": _by("nothing")}}


@pytest.mark.parametrize("path", ["", "full"], ids=["drawn once", "drawn twice"])
@pytest.mark.parametrize("plot", NO_POINT)
def test_an_image_that_rightly_has_no_point_or_a_trace_without_one_is_written(gaps, tmp_path, plot, path):
    """Holds what is right already: an empty plot is no image the browser could not draw."""
    done = export.export_panels(str(gaps), str(_set(tmp_path, exportWidth=800, exportHeight=600, **NO_POINT[plot])), panels=[P1], formats=["svg", "png"], out=str(tmp_path / "out") + "/",
                                _page_script=f"window.__azExportPath = '{path}';")
    assert done.ok and len(done.written) == 2, done.failed
