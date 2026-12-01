"""Panel adapters for test_plot_behavior_parity.py (0.8.2, plot unification M0).

One adapter per panel says how to open it with a config in a 3D view, where its tile, plot and 3D button are, how to set a
config field, and how to read what the scene drew. The tests state one behavior and run it for every panel and view.

The scene's labels are read from the scene's own annotations (`_scene.fullSceneLayout.annotations`, after its
`drawAnnotations`): `_pdata` on `gd._fullLayout.scene.annotations` lags the camera in headless runs (w64).

Needs Playwright with Chromium; the tests skip without it, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import math

import pytest

from annzarro.tests.browser import test_cell_count_3d as cc3
from annzarro.tests.browser import test_cell_count_panel as cc
from annzarro.tests.browser import test_cell_gene_3d as cg3
from annzarro.tests.browser import test_cell_gene_panel as cg
from annzarro.tests.browser.test_memory_guard import until

CC = cc.CC
CG = cg.P

# ------------------------------------------------------------------ the page's side

# the scene's own annotations, as the fields the labels are compared by
LABELS = """(s) => { const sc = document.querySelector(s)._fullLayout.scene._scene; sc.drawAnnotations(sc);
  return sc.fullSceneLayout.annotations.map((a) => ({ name: a.name, text: a.text, x: a.x, y: a.y, z: a.z,
    xanchor: a.xanchor || 'center', yanchor: a.yanchor || 'middle', xshift: a.xshift || 0, yshift: a.yshift || 0,
    textangle: a.textangle || 0, size: (a.font && a.font.size) || 12 })); }"""
# the scene as the labels are laid out in it: its aspect and the extent of the category axes
SPEC = """(s) => { const l = document.querySelector(s)._fullLayout.scene;
  return { aspect: l.aspectratio, xrange: l.xaxis.range, yrange: l.yaxis.range }; }"""
CAMERA = """(s) => { const c = document.querySelector(s)._fullLayout.scene._scene.getCamera();
  return { eye: c.eye, center: c.center, up: c.up }; }"""
# the camera turned as a mouse drag does it, with Plotly's plotly_relayouting and no final plotly_relayout: the button is
# still down. `lookAt` moves the scene's camera at once; Plotly sends the event on each move of the mouse
HELD_TURN = """([s, c]) => { const g = document.querySelector(s); const sc = g._fullLayout.scene._scene;
  sc.camera.lookAt([c.eye.x, c.eye.y, c.eye.z], [c.center.x, c.center.y, c.center.z], [c.up.x, c.up.y, c.up.z]);
  g.emit('plotly_relayouting', { 'scene.camera': c }); }"""
# the camera set the way Back and a panel set set it: a relayout of scene.camera (Plotly sends plotly_relayout)
SET_CAMERA = "([s, c]) => window.Plotly.relayout(document.querySelector(s), { 'scene.camera': c })"
# the labels have not changed over several polls in a row (the scene draws, then the labels follow)
LABELS_REST = """([s, polls]) => { const sc = document.querySelector(s)._fullLayout.scene._scene; sc.drawAnnotations(sc);
  const now = JSON.stringify(sc.fullSceneLayout.annotations.map((a) => [a.name, a.x, a.y, a.xanchor, a.yanchor, a.xshift, a.yshift, a.textangle]));
  const same = window.__ppLabels === now; window.__ppLabels = now; window.__ppRun = same ? (window.__ppRun || 0) + 1 : 0;
  return window.__ppRun >= polls; }"""
# the camera has come to where it was told (the scene's camera is damped)
CAMERA_AT = """([s, c]) => { const e = document.querySelector(s)._fullLayout.scene._scene.getCamera().eye;
  return Math.abs(e.x - c.eye.x) < 2e-2 && Math.abs(e.y - c.eye.y) < 2e-2 && Math.abs(e.z - c.eye.z) < 2e-2; }"""
# the drawing is a new one: Plotly makes a new full layout for each react
MARK = "(s) => { const g = document.querySelector(s); g.__ppDone = false; g.once('plotly_afterplot', () => { g.__ppDone = true; }); }"
REDRAWN = "(s) => !!document.querySelector(s).__ppDone"


def camera_at(azimuth, elevation, radius=2.5):
    """The camera at `azimuth` degrees (0 on the x axis, counter-clockwise from above) and `elevation` degrees above the floor."""
    a, e = math.radians(azimuth), math.radians(elevation)
    return {"eye": {"x": radius * math.cos(e) * math.cos(a), "y": radius * math.cos(e) * math.sin(a), "z": radius * math.sin(e)},
            "center": {"x": 0, "y": 0, "z": 0}, "up": {"x": 0, "y": 0, "z": 1}}


def same_camera(a, b, tol=0.02):
    """The drift harness's tolerance: 2 % of the larger value, at least 0.02."""
    return all(abs(a[k][d] - b[k][d]) <= tol * max(1.0, abs(a[k][d]), abs(b[k][d])) for k in ("eye", "center", "up") for d in "xyz")


def same_labels(a, b, tol=1e-6):
    """Two label lists are the same drawing: the same labels in the same order, in the same places, anchors and angles."""
    if len(a) != len(b):
        return False
    keys = ("name", "text", "xanchor", "yanchor")
    nums = ("x", "y", "z", "xshift", "yshift", "textangle")
    return all(all(x[k] == y[k] for k in keys) and all(abs((x[k] or 0) - (y[k] or 0)) <= tol for k in nums) for x, y in zip(a, b))


def label_diff(a, b, tol=1e-6):
    """The first label that differs between two lists, for a failure message."""
    if len(a) != len(b):
        return f"{len(a)} labels against {len(b)}"
    for i, (x, y) in enumerate(zip(a, b)):
        bad = [k for k in ("name", "text", "xanchor", "yanchor") if x[k] != y[k]]
        bad += [k for k in ("x", "y", "z", "xshift", "yshift", "textangle") if abs((x[k] or 0) - (y[k] or 0)) > tol]
        if bad:
            return f"label {i} ({x['name']} {x['text']!r}) differs in {bad}: {({k: x[k] for k in bad})} against {({k: y[k] for k in bad})}"
    return ""


# ------------------------------------------------------------------ where a label is on screen (the Node twin is annzarro/tests/js/scene-labels-away.test.mjs)

PX = 1 / 800
CHAR_EM = 0.6


def _minus(a, b):
    return {k: a[k] - b[k] for k in "xyz"}


def _unit(a):
    n = math.sqrt(sum(a[k] ** 2 for k in "xyz")) or 1
    return {k: a[k] / n for k in "xyz"}


def _cross(a, b):
    return {"x": a["y"] * b["z"] - a["z"] * b["y"], "y": a["z"] * b["x"] - a["x"] * b["z"], "z": a["x"] * b["y"] - a["y"] * b["x"]}


def _dot(a, b):
    return sum(a[k] * b[k] for k in "xyz")


def project(p, camera):
    """A point of the box (each axis from -aspect/2 to aspect/2) on screen, x right and y up, as edgeOnScreen projects it."""
    eye, center = camera["eye"], camera["center"]
    flat = math.hypot(eye["x"] - center["x"], eye["y"] - center["y"]) < 1e-6
    up = {"x": 0, "y": 1, "z": 0} if flat else camera["up"]
    forward = _unit(_minus(center, eye))
    right = _unit(_cross(forward, up))
    screen_up = _cross(right, forward)
    v = _minus(p, eye)
    depth = _dot(v, forward) or 1e-9
    return {"x": _dot(v, right) / depth, "y": _dot(v, screen_up) / depth}


def label_away(a, spec, camera):
    """Whether a category label's text extends away from the scene: its far end is not nearer the box than its tick, along the
    outward normal of the label's edge on screen (design 8.2). None for a centred label."""
    if a["xanchor"] == "center":
        return None
    ex, ey = spec["xrange"][1] + 0.5, spec["yrange"][1] + 0.5
    box = {"x": ((a["x"] + 0.5) / ex - 0.5) * spec["aspect"]["x"], "y": ((a["y"] + 0.5) / ey - 0.5) * spec["aspect"]["y"],
           "z": -0.5 * spec["aspect"]["z"]}
    dim = a["name"][0]
    middle = {"x": 0, "y": box["y"], "z": box["z"]} if dim == "x" else {"x": box["x"], "y": 0, "z": box["z"]}
    opposite = {"x": 0, "y": -box["y"], "z": box["z"]} if dim == "x" else {"x": -box["x"], "y": 0, "z": box["z"]}
    e, o = project(middle, camera), project(opposite, camera)
    n = math.hypot(e["x"] - o["x"], e["y"] - o["y"]) or 1
    out = {"x": (e["x"] - o["x"]) / n, "y": (e["y"] - o["y"]) / n}
    at = project(box, camera)
    tick = {"x": at["x"] + a["xshift"] * PX, "y": at["y"] + a["yshift"] * PX}
    length = len(a["text"].replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")) * CHAR_EM * a["size"] * PX
    t = math.radians(a["textangle"])
    sign = -1 if a["xanchor"] == "right" else 1
    far = {"x": tick["x"] + sign * length * math.cos(t), "y": tick["y"] - sign * length * math.sin(t)}
    proj = lambda p: (p["x"] - e["x"]) * out["x"] + (p["y"] - e["y"]) * out["y"]  # noqa: E731
    return proj(far) >= proj(tick) - 1e-9


# ------------------------------------------------------------------ the panels

class Panel:
    """What the tests need of a panel; the two below fill it in."""
    name = None
    kind = None
    pid = None
    tile = None
    plot = None
    button3d = None
    undo_button = None
    options_button = None
    views = ()

    # -- opening
    def open(self, page, served, view, **fields):
        raise NotImplementedError

    def open_options(self, page):
        page.click(f"{self.tile} {self.options_button}")
        page.wait_for_selector("[data-popover='plot-options'] .az-pop-section", state="attached")

    # -- the config
    def config(self, page):
        return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", self.pid)

    def undo_steps(self, page):
        return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", self.pid)

    def patch(self, page, **patch):
        """The panel's public updateConfig with the config and `patch` laid over it (None takes a key away): what Back takes."""
        self.mark(page)
        page.evaluate("""([id, patch]) => { const p = window.PanelManager.getPanel(id); const c = { ...p.getConfig() };
            for (const [k, v] of Object.entries(patch)) { if (v === null) delete c[k]; else c[k] = v; } p.updateConfig(c); }""", [self.pid, patch])

    def set_field(self, page, field_id, value):
        """A Plot Options field set through the schema (`writeField`), as the pop-over does; a field the kind has not is set at its `look` path."""
        self.mark(page)
        page.evaluate("""async ([id, kind, fid, value]) => {
            const S = await import('/static/js/panels/plot-utilities/options-schema.js');
            const p = window.PanelManager.getPanel(id);
            const config = JSON.parse(JSON.stringify(p.getConfig()));
            const f = S.fieldOf(kind, fid);
            if (f) { p.updateConfig(S.writeField(config, f, value, kind)); return; }
            config.look = { ...(config.look || {}), [fid]: value };
            p.updateConfig(config); }""", [self.pid, self.kind, field_id, value])

    # -- the drawing
    def mark(self, page):
        """Mark the drawing now shown, to wait for the next one."""
        page.evaluate(MARK, self.plot)

    def wait_redrawn(self, page):
        until(page, REDRAWN, self.plot, timeout=30)
        self.wait_ready(page)

    def wait_ready(self, page):
        raise NotImplementedError

    def wait_scene(self, page):
        until(page, "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && !!g._fullLayout.scene && !!g._fullLayout.scene._scene"
                    " && g.data.length > 0 && g.data[0].type === 'mesh3d'; }", self.plot, timeout=30)

    # -- the scene
    def labels(self, page):
        return page.evaluate(LABELS, self.plot)

    def spec(self, page):
        return page.evaluate(SPEC, self.plot)

    def camera(self, page):
        return page.evaluate(CAMERA, self.plot)

    def labels_rest(self, page, polls=6):
        """Wait until the labels have not changed over `polls` polls."""
        page.evaluate("() => { window.__ppLabels = null; window.__ppRun = 0; }")
        until(page, LABELS_REST, [self.plot, polls], timeout=30)

    def rotation_applied(self, page, rotation, seconds=6):
        """Whether the category labels come to carry `rotation` (a panel with no label rotation leaves them level)."""
        try:
            until(page, """([s, rotation]) => { const sc = document.querySelector(s)._fullLayout.scene._scene; sc.drawAnnotations(sc);
                const angles = new Set(sc.fullSceneLayout.annotations.filter((a) => /^[xy] label$/.test(a.name)).map((a) => a.textangle || 0));
                if (rotation === 'horizontal') return angles.size === 1 && angles.has(0);
                if (rotation === 'xvertical') return angles.has(90);
                if (rotation === 'angle60') return angles.has(60);
                return [...angles].some((v) => v !== 0); }""", [self.plot, rotation], timeout=seconds)
            return True
        except AssertionError:
            return False

    def camera_reached(self, page, camera):
        until(page, CAMERA_AT, [self.plot, camera], timeout=30)

    def turn_held(self, page, camera):
        """Turn as a mouse drag does, the button still down: the camera moves and Plotly says plotly_relayouting, nothing more."""
        page.evaluate(HELD_TURN, [self.plot, camera])
        self.camera_reached(page, camera)

    def turn_released(self, page, camera):
        """Set the camera for good: a relayout of scene.camera, as a drag's release or Back sends."""
        page.evaluate(SET_CAMERA, [self.plot, camera])
        self.camera_reached(page, camera)

    def stored_camera(self, page, camera):
        until(page, "([id, c]) => { const k = window.PanelManager.getPanel(id).getConfig().camera;"
                    " return !!k && Math.abs(k.eye.x - c.eye.x) < 2e-2 && Math.abs(k.eye.y - c.eye.y) < 2e-2; }", [self.pid, camera], timeout=30)


class CountPlot(Panel):
    name = "cell-count"
    kind = "cell-count"
    pid = CC
    tile = cc.S
    plot = f"{cc.S} .ccnt-plot"
    button3d = f"{cc.S} .ccnt-3d-btn"
    undo_button = f"{cc.S} .ccnt-undo"
    options_button = ".ccnt-options-btn"
    views = ("heatmap", "hist2d", "bar+color")
    VIEWS = {
        "heatmap": {"mode": "heatmap", "x": cc3.CELL_TYPE, "y": cc3.CONDITION},
        "hist2d": dict(cc3.HIST2D),
        "bar+color": {"mode": "bar", "x": cc3.CELL_TYPE, "split": cc3.CONDITION},
    }

    def config_of(self, which, **fields):
        return cc._count(**self.VIEWS[which], **fields)

    def open(self, page, served, view, three_d=True, **fields):
        config = self.config_of(view, **({"view": "3d"} if three_d else {}), **fields)
        cc._open(page, served, {CC: config})
        cc._drawn(page, config["mode"], "c.view === '3d'" if three_d else "true")
        if three_d:
            self.wait_scene(page)
        return config

    def wait_ready(self, page):
        until(page, "(id) => !!window.PanelManager && !!window.PanelManager.getPanel(id)", self.pid, timeout=60)
        until(page, "([s, id]) => { const r = document.querySelector(s + ' .ccnt-panel'); const c = window.PanelManager.getPanel(id).getConfig();"
                    " return !!r && r.dataset.state === 'ready' && r.dataset.drawn === c.mode; }", [self.tile, self.pid], timeout=60)


class CellGenePlot(Panel):
    name = "cell-gene"
    kind = "cell-gene"
    pid = CG
    tile = cg.TP
    plot = f"{cg.TP} .cgene-plot"
    button3d = f"{cg.TP} .cgene-3d-btn"
    undo_button = f"{cg.TP} .cgene-undo"
    options_button = ".cgene-options-btn"
    views = ("dots", "heatmap")
    VIEWS = {"dots": {"mode": "dots"}, "heatmap": {"mode": "heatmap"}}

    def open(self, page, served, view, three_d=True, **fields):
        cg3._open3d(page, served, **self.VIEWS[view], **({"view": "3d"} if three_d else {}), **fields)
        if three_d:
            self.wait_scene(page)

    def wait_ready(self, page):
        until(page, "(id) => !!window.PanelManager && !!window.PanelManager.getPanel(id)", self.pid, timeout=60)
        until(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); return !!e && e.dataset.state === 'ready'; }", self.tile, timeout=60)


PANELS = {"cell-count": CountPlot(), "cell-gene": CellGenePlot()}
CASES_3D = [(name, view) for name, p in PANELS.items() for view in p.views]
CASE_IDS = [f"{name}-{view}" for name, view in CASES_3D]
