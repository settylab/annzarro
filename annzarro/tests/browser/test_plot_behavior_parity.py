"""The Cell Count Plot and the Cell-Gene Plot behave the same, in a real browser (0.8.2, plot unification M0; design 9).

One behavior per test, each run for both panels and for every 3D view they have (the Count Plot's heatmap, 2D histogram
and bar plot with a Color by; the Cell-Gene Plot's dots and heatmap). The two panels share their 3D drawing code and still
differ in what they do with it; each difference found is marked `xfail(strict=True)` with the design's row id. The phase that
closes a row removes its mark, and from then on a difference in either panel fails. A test that fails for a reason that is not
in the design's inventory is a finding, not a mark.

The tests of where a rotated label is drawn (extends away, centred on its tick, stays out of the scene) share one drawn page per
panel and view (`scene`): each first brings it back to level labels and the camera it was opened with. Every other test opens its own.

Turning the scene is driven through the scene's own camera, with the events Plotly sends during a drag (`plotly_relayouting`,
no final `plotly_relayout`) or after it; one real mouse drag per panel is in test_keep_3d_camera.py and the scroll tests.
Labels are read from the scene's own annotations (plot_parity.LABELS), never from `_pdata` of the full layout.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import contextlib
import os
import struct

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_render_drift as drift  # noqa: E402
from annzarro.tests.browser.conftest import SCRIPT_REFUSAL  # noqa: E402
from annzarro.tests.browser.plot_parity import (  # noqa: E402
    CASE_IDS, CASES_3D, PANELS, camera_at, label_away, label_diff, same_camera, same_labels)
from annzarro.tests.browser.scroll_zoom import scroll_in  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_render_drift import browser, served  # noqa: E402,F401 (the fixtures)

DEFAULT_EYE_X = 1.6
TURNED = camera_at(45, 30)          # looking from (+x, +y): the labels of both axes change edge and anchor


def _new_page(browser):
    ctx = browser.new_context(viewport={"width": 1500, "height": 1100}, color_scheme="light")
    ctx.set_default_timeout(60000)
    drift.watch(ctx)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    return ctx, page


@pytest.fixture
def page(browser, served):
    ctx, page = _new_page(browser)
    yield page
    drift.retire(ctx)
    assert not page.errors, page.errors


class Scene:
    """One drawn 3D page of a panel and view, used by several tests. A test that fails closes it, so the next one opens its own."""

    def __init__(self, browser, served, panel, view):
        self.browser, self.served, self.panel, self.view = browser, served, panel, view
        self.ctx = self.page = None

    def close(self):
        if self.ctx:
            drift.retire(self.ctx)
        self.ctx = self.page = None

    def _reset(self):
        """The camera the page was opened with, then level labels: each waited for, so no check reads an earlier test's drawing."""
        p, page = self.p, self.page
        p.turn_released(page, self.home)
        # the home camera is the default one, which is stored as none
        until(page, "(id) => !('camera' in window.PanelManager.getPanel(id).getConfig())", p.pid)
        if "labels3d" in p.config(page):
            p.patch(page, labels3d=None)
            p.wait_redrawn(page)
            p.wait_scene(page)
        assert p.rotation_applied(page, "horizontal"), "the shared page did not come back to level labels"
        _rest(page, p)
        assert same_camera(p.camera(page), self.home), p.camera(page)

    @contextlib.contextmanager
    def use(self):
        """(page, panel adapter), as just opened; page errors and script refusals of this use fail this test."""
        fresh = self.page is None
        if fresh:
            self.ctx, self.page = _new_page(self.browser)
            self.page.refused = []
            self.page.on("console", lambda m, page=self.page: page.refused.append(m.text) if "Content Security Policy" in m.text
                         and any(k in m.text for k in SCRIPT_REFUSAL) else None)
        try:
            if fresh:
                self.p = _open(self.page, self.served, self.panel, self.view)
                self.home = self.p.camera(self.page)
                assert "camera" not in self.p.config(self.page), "a page just opened stores no camera"
            else:
                self._reset()
            yield self.page, self.p
            assert not self.page.errors, self.page.errors
            assert not self.page.refused, self.page.refused
        except BaseException:
            self.close()
            raise


@pytest.fixture(scope="module")
def scenes(browser, served):
    """(panel, view) -> its shared page, opened by the first test that asks."""
    made = {}

    def scene(panel, view):
        return made.setdefault((panel, view), Scene(browser, served, panel, view))

    yield scene
    late = []
    for s in made.values():
        if s.page:
            late += s.page.errors + s.page.refused      # said after the last test that used the page had ended
        s.close()
    assert not late, late


# the labels and the camera have not changed over `frames` animation frames in a row. The product writes a turned scene's
# labels in the relayout itself, or in an animation frame while a drag is held, so a count of frames (slower when the
# machine is) is the wait, not a stretch of time
AT_REST = """([s, frames]) => new Promise((done, fail) => { const end = performance.now() + 30000; let was = null, run = 0;
  const tick = () => { const g = document.querySelector(s); const sc = g && g._fullLayout && g._fullLayout.scene && g._fullLayout.scene._scene;
    if (sc && sc.fullSceneLayout) { sc.drawAnnotations(sc);
      const now = JSON.stringify([Object.values(sc.getCamera().eye).map((v) => v.toFixed(3)),
        sc.fullSceneLayout.annotations.map((a) => [a.name, a.x, a.y, a.xanchor, a.yanchor, a.xshift, a.yshift, a.textangle])]);
      run = now === was ? run + 1 : 0; was = now; } else { run = 0; was = null; }
    if (run >= frames) return done(true);
    if (performance.now() > end) return fail(new Error('the labels did not come to rest'));
    requestAnimationFrame(tick); };
  requestAnimationFrame(tick); })"""


def _rest(page, p, frames=5):
    page.evaluate(AT_REST, [p.plot, frames])


def _case(panel, view, *marks):
    return pytest.param(panel, view, id=f"{panel}-{view}", marks=list(marks))


def _xfail(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


def _params(table):
    """Every (panel, view) of the 3D views, the ones named in `table` marked xfail with their reason."""
    return [_case(panel, view, *([_xfail(table[(panel, view)])] if (panel, view) in table else [])) for panel, view in CASES_3D]


def _everywhere(reason, only=None):
    """`reason` as the xfail of every case (of the panel `only`, when given)."""
    return {case: reason for case in CASES_3D if only is None or case[0] == only}


def _open(page, served, panel, view, **fields):
    p = PANELS[panel]
    p.open(page, served, view, **fields)
    return p


# ------------------------------------------------------------------ S8: the labels follow a held drag

@pytest.mark.parametrize("panel, view", _params({}))
def test_labels_follow_a_held_drag(page, served, panel, view):
    p = _open(page, served, panel, view)
    _rest(page, p)
    before = p.labels(page)
    # the button is still down: the camera moves, Plotly says plotly_relayouting, there is no plotly_relayout yet
    p.turn_held(page, TURNED)
    _rest(page, p)
    held = p.labels(page)
    # the same camera, set for good (the label placement a release makes): the labels a held drag must already show
    p.turn_released(page, TURNED)
    _rest(page, p)
    final = p.labels(page)
    assert not same_labels(before, final), "the test turns the scene to where the labels change; they did not"
    assert same_labels(held, final), f"labels mid-drag are not sceneLabels of the camera on screen: {label_diff(held, final)}"


# ------------------------------------------------------------------ S9, S10: a rotated label extends away from the scene

ROTATIONS = {"horizontal": {}, "along": {"rotation": "along"}, "across": {"rotation": "across"},
             "xvertical": {"rotation": "xvertical"}, "angle60": {"rotation": "angle", "angle": 60}}
CAMERAS = [camera_at(azimuth, 30) for azimuth in (45, 135, 225, 315)]   # each axis on each of its two edges


def _rotation_params():
    return [pytest.param(panel, view, rotation, id=f"{panel}-{view}-{rotation}") for panel, view in CASES_3D for rotation in ROTATIONS]


@pytest.mark.parametrize("panel, view, rotation", _rotation_params())
def test_a_rotated_label_extends_away_from_the_scene(scenes, panel, view, rotation):
    with scenes(panel, view).use() as (page, p):
        if rotation != "horizontal":
            p.patch(page, labels3d=ROTATIONS[rotation])
        assert p.rotation_applied(page, rotation), f"{p.name} draws no {rotation} labels: the rotation was not applied"
        for camera in CAMERAS:
            for phase, turn in (("while turning", p.turn_held), ("after", p.turn_released)):
                turn(page, camera)
                _rest(page, p)
                spec = p.spec(page)
                eye = p.camera(page)
                for a in (a for a in p.labels(page) if a["name"] in ("x label", "y label")):
                    assert label_away(a, spec, eye) in (True, None), f"{phase}, eye {camera['eye']}: {a['name']} {a['text']!r} extends into the scene: {a}"


# ------------------------------------------------------------------ S4 to S6: the camera is kept, stored and reset

@pytest.mark.parametrize("panel, view", _params({}))
def test_camera_is_kept_stored_and_reset(page, served, panel, view):
    p = _open(page, served, panel, view)
    steps = p.undo_steps(page)
    # a turn the way a mouse drag ends: the camera moves, the button is released over the scene
    page.evaluate("""([s, c]) => { const g = document.querySelector(s); const sc = g._fullLayout.scene._scene;
        sc.camera.lookAt([c.eye.x, c.eye.y, c.eye.z], [0, 0, 0], [0, 0, 1]); sc.glplot.canvas.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }""",
                  [p.plot, TURNED])
    p.camera_reached(page, TURNED)
    p.stored_camera(page, TURNED)
    assert p.undo_steps(page) == steps, "a turn is no undo step"
    # an option edit redraws the scene: the camera stays
    p.mark(page)
    p.set_field(page, "fontSize", 14)
    p.wait_redrawn(page)
    p.wait_scene(page)
    assert same_camera(p.camera(page), TURNED), p.camera(page)
    # the share link reopens the same view
    payload = page.evaluate(drift.SHARE)
    page.goto("about:blank")
    page.goto(drift._link(served, payload))
    p.wait_ready(page)
    p.wait_scene(page)
    p.camera_reached(page, TURNED)
    assert same_camera(p.camera(page), TURNED), p.camera(page)
    # Reset camera: the default view and no camera stored
    page.click(f"{p.tile} .modebar-btn[data-title='Reset camera']")
    until(page, "(id) => !('camera' in window.PanelManager.getPanel(id).getConfig())", p.pid)
    until(page, "([s, x]) => Math.abs(document.querySelector(s)._fullLayout.scene._scene.getCamera().eye.x - x) < 2e-2", [p.plot, DEFAULT_EYE_X])


# ------------------------------------------------------------------ S7: the wheel zooms at every step and the zoom is stored

@pytest.mark.parametrize("panel, view", _params({}))
def test_wheel_zoom_every_step(page, served, panel, view):
    p = _open(page, served, panel, view)
    scroll_in(page, p.plot)
    # the zoomed camera is in the config once it rests (no undo step, no redraw)
    until(page, "(id) => !!window.PanelManager.getPanel(id).getConfig().camera", p.pid)


# ------------------------------------------------------------------ S17: a resize keeps the camera and the labels

@pytest.mark.parametrize("panel, view", _params({}))
def test_3d_resize_keeps_camera_and_labels(page, served, panel, view):
    p = _open(page, served, panel, view)
    p.turn_released(page, TURNED)
    p.stored_camera(page, TURNED)
    _rest(page, p)
    labels = p.labels(page)
    width = page.evaluate("(s) => document.querySelector(s)._fullLayout.width", p.plot)
    page.set_viewport_size({"width": 1100, "height": 900})
    until(page, "([s, w]) => Math.abs(document.querySelector(s)._fullLayout.width - w) > 60", [p.plot, width], timeout=30)
    p.wait_ready(page)
    p.wait_scene(page)
    _rest(page, p)
    assert same_camera(p.camera(page), TURNED), p.camera(page)
    assert same_camera(p.config(page)["camera"], TURNED), "the stored camera is the one turned to"
    now = p.labels(page)
    assert same_labels(now, labels), f"a resize moved the labels: {label_diff(now, labels)}"


# ------------------------------------------------------------------ S19: the modebar follows the text color

@pytest.mark.parametrize("panel, view", _params({}))
def test_modebar_follows_the_text_color(page, served, panel, view):
    p = _open(page, served, panel, view)
    modebar = "(s) => document.querySelector(s)._fullLayout.modebar.activecolor"
    light = page.evaluate(modebar, p.plot)
    p.mark(page)
    page.click('#theme-toggle button[data-theme-mode="dark"]')
    p.wait_redrawn(page)
    p.wait_scene(page)
    dark = page.evaluate(modebar, p.plot)
    assert dark != light, f"the modebar kept {light!r} in the dark theme"
    # a pinned Text color is the modebar's too
    p.set_field(page, "textColor", "#ff0000")
    until(page, "([s, m]) => document.querySelector(s)._fullLayout.modebar.activecolor.toLowerCase().replace(/\\s/g, '') === m", [p.plot, "#ff0000"], timeout=10)


# ------------------------------------------------------------------ S16: the export of a scene

SVG_SENTENCE = "3D exports as an image only."


@pytest.mark.parametrize("panel, view", _params({}))
def test_3d_export(page, served, panel, view):
    p = _open(page, served, panel, view)
    p.set_field(page, "exportWidth", 640)
    p.set_field(page, "exportHeight", 480)
    p.set_field(page, "export2x", False)
    p.open_options(page)
    svg = "[data-popover='plot-options'] .az-pop-export-btn[data-format='svg']"
    png = "[data-popover='plot-options'] .az-pop-export-btn[data-format='png']"
    assert page.is_disabled(svg), "SVG is refused in 3D"
    assert page.get_attribute(svg, "title") == SVG_SENTENCE, "the one sentence, the same in both panels"
    with page.expect_download(timeout=60000) as download:
        page.click(png)
    with open(download.value.path(), "rb") as fh:
        head = fh.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", head[:8]
    assert struct.unpack(">II", head[16:24]) == (640, 480), "the PNG is the size set"


# ------------------------------------------------------------------ S23: 2D, 3D, 2D, 3D leaves nothing behind

_COUNT_2D = {"heatmap": {"mode": "heatmap", "x": drift.CT, "y": drift.COND, "split": None},
             "hist2d": {"mode": "hist2d", "x": drift.DEPTH, "y": drift.COUNT_SCORE, "split": None},
             "bar+color": {"mode": "bar"}}


@pytest.mark.parametrize("panel, view", _params({}))
def test_2d_3d_round_trip_leaves_nothing_behind(browser, served, panel, view):
    if panel == "cell-count":
        h = drift._count(browser, served, **_COUNT_2D[view])
        toggle = drift._click(f"{drift.C_TILE} .ccnt-3d-btn")
    else:
        h = drift._cell_gene(browser, served, mode=view)
        toggle = drift._click(f"{drift.G_TILE} .cgene-3d-btn")
    try:
        for name in ("3D on", "3D off", "3D on"):
            assert h.step(name, toggle) is not False, f"{name}: the 3D button is not there"
        unknown, known, errors, message = h.check(f"{panel} {view}, 2D-3D-2D-3D")
        assert not errors, errors
        assert not unknown, message
    finally:
        h.close()


# ------------------------------------------------------------------ rows 21, 25-43: the two pop-overs offer the same in 3D

SECTIONS = """() => [...document.querySelectorAll("[data-popover='plot-options'] .az-pop-section")]
  .filter((d) => !d.hidden && !d.closest('[hidden]'))
  .map((d) => ({ title: (d.querySelector('summary') || d).textContent.trim().replace(/\\s+/g, ' '),
    labels: [...d.querySelectorAll('.az-pop-field')].filter((f) => !f.hidden && !f.closest('[hidden]'))
      .map((f) => (f.querySelector('label') || f).textContent.trim().replace(/\\s+/g, ' ')) }))"""
# what only one of the two plots has, and is right to: the Count Plot's level legend, the Cell-Gene Plot's legend column and its
# gene and group label switches (the one Tick labels switch is the common one; design Q2)
# (Color bar and Color bar title are the Cell-Gene Plot's until the Count Plot gets them: rows 45 and 46, 0.9.0)
ONE_SIDED = {"Show legend", "Position", "Title", "Column gap (px)", "Gene labels", "Group labels", "Size legend", "Strip legend", "Color bar", "Color bar title",
             "Size legend title"}
SHARED_SECTIONS = ("Text", "Background", "Axes", "3D", "Legend", "Margins", "Export")


def _sections_of(page, served, panel, view):
    p = _open(page, served, panel, view)
    p.open_options(page)
    return {s["title"]: [label for label in s["labels"] if label not in ONE_SIDED] for s in page.evaluate(SECTIONS)}


def test_plot_options_3d_fields_are_the_same(page, served):
    count = _sections_of(page, served, "cell-count", "heatmap")
    gene = _sections_of(page, served, "cell-gene", "heatmap")
    for title in SHARED_SECTIONS:
        assert count.get(title, []) == gene.get(title, []), f"{title}: Cell Count Plot {count.get(title)} against Cell-Gene Plot {gene.get(title)}"


# ------------------------------------------------------------------ rows 30-32: the Axes fields act in 3D

AXES_3D = """(s) => { const l = document.querySelector(s)._fullLayout.scene; const sc = document.querySelector(s)._fullLayout.scene._scene;
  sc.drawAnnotations(sc);
  const notes = sc.fullSceneLayout.annotations;
  return { grid: ['xaxis', 'yaxis', 'zaxis'].map((a) => l[a].showgrid),
    labels: notes.filter((a) => /label$/.test(a.name)).length, titles: notes.filter((a) => /title$/.test(a.name)).length,
    zTicks: l.zaxis.showticklabels !== false && notes.filter((a) => a.name === 'z label').length === 0 ? 1 : 0,
    zTitle: (l.zaxis.title && l.zaxis.title.text) || '' }; }"""


def _axes_3d(page, p):
    _rest(page, p)
    return page.evaluate(AXES_3D, p.plot)


@pytest.mark.parametrize("panel, view", _params({}))
def test_axes_fields_act_in_3d(page, served, panel, view):
    p = _open(page, served, panel, view)
    _rest(page, p)
    shown = _axes_3d(page, p)
    assert shown["labels"] > 0 and shown["titles"] > 0 and all(shown["grid"]), shown
    p.set_field(page, "tickLabels", False)
    p.set_field(page, "axisTitles", False)
    p.set_field(page, "grid", False)
    p.wait_redrawn(page)
    p.wait_scene(page)
    now = _axes_3d(page, p)
    assert now["labels"] == 0 and now["zTicks"] == 0, f"Tick labels off leaves category or height labels: {now}"
    assert now["titles"] == 0, f"Axis titles off leaves titles: {now}"
    assert now["grid"] == [False, False, False], f"Grid lines off leaves grid on the scene axes: {now}"


# ------------------------------------------------------------------ the centre-line rule: a rotated label is centred on its tick

# each category label as drawn: where its tick is, the centre of its box on screen, its text's direction and the box's own size
CENTRED = """(s) => { const g = document.querySelector(s); const sc = g._fullLayout.scene._scene; sc.drawAnnotations(sc);
  const fl = g._fullLayout; const sz = fl._size; const d = fl.scene.domain; const svg = g.querySelector('.main-svg').getBoundingClientRect();
  return sc.fullSceneLayout.annotations.map((a, i) => { const p = a._pdata; const el = g.querySelector(`g.annotation-scene[data-index="${i}"] rect.bg`);
    if (!/^[xy] label$/.test(a.name) || !p || !el) return null; const r = el.getBoundingClientRect(); const bb = el.getBBox();
    return { name: a.name, angle: a.textangle || 0, w: bb.width, h: bb.height,
      tickX: sz.l + d.x[0] * sz.w + 0.5 * (1 + p[0] / p[3]) * sz.w * (d.x[1] - d.x[0]),
      tickY: sz.t + (1 - d.y[1]) * sz.h + 0.5 * (1 - p[1] / p[3]) * sz.h * (d.y[1] - d.y[0]),
      cx: (r.left + r.right) / 2 - svg.left, cy: (r.top + r.bottom) / 2 - svg.top }; }); }"""
CENTRED_ROTATIONS = {"xvertical": {"rotation": "xvertical"}, "angle60": {"rotation": "angle", "angle": 60}, "angle-45": {"rotation": "angle", "angle": -45}}
CENTRED_CAMERAS = [camera_at(azimuth, 30) for azimuth in (45, 135, 225, 315)]    # each category axis on each of its two edges


def _centred_params():
    return [pytest.param(panel, view, rotation, id=f"{panel}-{view}-{rotation}") for panel, view in CASES_3D for rotation in CENTRED_ROTATIONS]


@pytest.mark.parametrize("panel, view, rotation", _centred_params())
def test_a_rotated_label_is_centred_on_its_tick(scenes, panel, view, rotation):
    with scenes(panel, view).use() as (page, p):
        _assert_centred(page, p, rotation)


def _assert_centred(page, p, rotation):
    import math
    p.patch(page, labels3d=CENTRED_ROTATIONS[rotation])
    assert p.rotation_applied(page, "xvertical" if rotation == "xvertical" else "angle60" if rotation == "angle60" else "across"), \
        f"{p.name} draws no {rotation} labels: the rotation was not applied"
    gaps = []
    for camera in CENTRED_CAMERAS:
        p.turn_released(page, camera)
        _rest(page, p)
        until(page, "(s) => { const g = document.querySelector(s); return g._fullLayout.scene.annotations.every((a, i) => a._pdata"
                    " && g.querySelector(`g.annotation-scene[data-index=\"${i}\"] rect.bg`)); }", p.plot, timeout=15)
        for b in (b for b in page.evaluate(CENTRED, p.plot) if b and b["angle"]):
            t = math.radians(b["angle"])
            dx, dy = math.cos(t), math.sin(t)
            off = abs((b["cx"] - b["tickX"]) * dy - (b["cy"] - b["tickY"]) * dx)
            assert off <= 1, f"{camera['eye']}: the centre line of {b['name']} is {off:.1f} px off its tick"
            ends = [math.hypot(b["cx"] + k * b["w"] / 2 * dx - b["tickX"], b["cy"] + k * b["w"] / 2 * dy - b["tickY"]) for k in (-1, 1)]
            gaps.append(min(ends))
    assert len(gaps) >= 8
    assert max(gaps) - min(gaps) <= 2, f"the gap from the tick to the near end varies from {min(gaps):.1f} to {max(gaps):.1f} px across cameras"




@pytest.mark.parametrize("font", ["Courier, monospace", "Georgia, serif", "'Times New Roman', Times, serif"], ids=["courier", "georgia", "times"])
@pytest.mark.parametrize("panel", ["cell-count", "cell-gene"])
def test_centring_holds_in_any_font(page, served, panel, font):
    """The box's height is measured for the font that is drawn: the 1 px holds in a font the placement was never fitted to (at 24 px
    the lines of Times, Courier and Georgia are 6 px shorter than Open Sans's, which the fitted line would put 3 px off the tick)."""
    p = _open(page, served, panel, PANELS[panel].views[0])
    p.set_field(page, "fontFamily", font)
    p.set_field(page, "fontSize", 24)
    p.wait_redrawn(page)
    p.wait_scene(page)
    _assert_centred(page, p, "angle60")


# ------------------------------------------------------------------ the rendered boxes of turned labels stay out of the scene

# For each label as drawn: how far its deepest corner is inside the scene, along the outward normal of its edge on screen (the
# module's own `edgeOnScreen`), and the two ends of the text: the near one is the end nearer the tick
INTRUSION = """async ([s, camera]) => { const M = await import('/static/js/utils/scene-3d.js');
  const g = document.querySelector(s); const sc = g._fullLayout.scene._scene; sc.drawAnnotations(sc);
  const fl = g._fullLayout; const sz = fl._size; const d = fl.scene.domain; const svg = g.querySelector('.main-svg').getBoundingClientRect();
  const aspect = fl.scene.aspectratio; const edges = M.labelEdges(camera, aspect);
  return sc.fullSceneLayout.annotations.map((a, i) => { const p = a._pdata; const el = g.querySelector(`g.annotation-scene[data-index="${i}"] rect.bg`);
    if (!/^[xy] label$/.test(a.name) || !p || !el) return null; const r = el.getBoundingClientRect(); const bb = el.getBBox();
    const dim = a.name[0]; const o = M.edgeOnScreen(dim, edges[dim], aspect, camera).outward; const n = Math.hypot(o.x, o.y) || 1;
    const tickX = sz.l + d.x[0] * sz.w + 0.5 * (1 + p[0] / p[3]) * sz.w * (d.x[1] - d.x[0]);
    const tickY = sz.t + (1 - d.y[1]) * sz.h + 0.5 * (1 - p[1] / p[3]) * sz.h * (d.y[1] - d.y[0]);
    const cx = (r.left + r.right) / 2 - svg.left, cy = (r.top + r.bottom) / 2 - svg.top;
    const t = (a.textangle || 0) * Math.PI / 180, dx = Math.cos(t), dy = Math.sin(t), nx = -dy, ny = dx;
    const out = (x, y) => ((x - tickX) * o.x + (y - tickY) * o.y) / n;
    const ends = [-1, 1].map((k) => out(cx + k * bb.width / 2 * dx, cy + k * bb.width / 2 * dy));
    const corners = [-1, 1].flatMap((i2) => [-1, 1].map((j) => out(cx + i2 * bb.width / 2 * dx + j * bb.height / 2 * nx, cy + i2 * bb.width / 2 * dy + j * bb.height / 2 * ny)));
    const dist = (k) => Math.hypot(cx + k * bb.width / 2 * dx - tickX, cy + k * bb.width / 2 * dy - tickY);
    const nearIs = dist(-1) <= dist(1) ? 0 : 1;
    return { name: a.name, dim, angle: a.textangle || 0, w: bb.width, h: bb.height, along: Math.abs(dx * o.x + dy * o.y) / n,
      near: ends[nearIs], far: ends[1 - nearIs], deepest: Math.min(...corners) }; }); }"""
ALONG_EDGE = 0.17
INTRUSION_CAMERAS = [camera_at(45, 20), camera_at(135, 20), camera_at(60, 45), camera_at(225, 45), camera_at(15, 45), camera_at(120, 70)]
INTRUSION_ROTATIONS = {"angle60": {"rotation": "angle", "angle": 60}, "angle-60": {"rotation": "angle", "angle": -60}, "along": {"rotation": "along"}, "across": {"rotation": "across"}}


def _intrusion_params():
    return [pytest.param(panel, view, rotation, id=f"{panel}-{view}-{rotation}") for panel, view in CASES_3D for rotation in INTRUSION_ROTATIONS]


@pytest.mark.parametrize("panel, view, rotation", _intrusion_params())
def test_a_rotated_label_as_drawn_stays_out_of_the_scene(scenes, panel, view, rotation):
    with scenes(panel, view).use() as (page, p):
        _assert_stays_out(page, p, rotation)


def _assert_stays_out(page, p, rotation):
    p.patch(page, labels3d=INTRUSION_ROTATIONS[rotation])
    assert p.rotation_applied(page, "angle60" if rotation == "angle60" else "across"), f"{p.name} draws no {rotation} labels: the rotation was not applied"
    worst = []
    for camera in INTRUSION_CAMERAS:
        p.turn_released(page, camera)
        _rest(page, p)
        until(page, "(s) => { const g = document.querySelector(s); return g._fullLayout.scene.annotations.every((a, i) => a._pdata"
                    " && g.querySelector(`g.annotation-scene[data-index=\"${i}\"] rect.bg`)); }", p.plot, timeout=15)
        for b in (b for b in page.evaluate(INTRUSION, [p.plot, camera]) if b and b["angle"]):
            if b["along"] >= ALONG_EDGE:
                assert b["far"] >= b["near"] - 1, f"{camera['eye']}: {b['name']} {b['angle']} deg: the far end is {b['near'] - b['far']:.1f} px nearer the scene than the near end"
            else:
                allowed = b["h"] / 2 + ALONG_EDGE * b["w"] + 1
                worst.append((-b["deepest"] - allowed, b["name"], camera["eye"]))
                assert -b["deepest"] <= allowed, f"{camera['eye']}: {b['name']} runs along its edge and its corner is {-b['deepest']:.1f} px inside the scene (at most {allowed:.1f})"


# ------------------------------------------------------------------ rows 25-29: the five label controls, in both pop-overs

LABEL_CONTROLS = ("labels3dSide", "labels3dJustify", "labels3dRotation", "labels3dPadding")      # Label angle shows with Rotation: Angle
X_ANGLES = """(s) => { const sc = document.querySelector(s)._fullLayout.scene._scene; sc.drawAnnotations(sc);
  return sc.fullSceneLayout.annotations.filter((a) => a.name === 'x label').map((a) => a.textangle || 0); }"""


def _unfolded(page):
    page.wait_for_selector("[data-popover='plot-options']", state="visible")
    page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")


def _control(name):
    return f"[data-popover='plot-options'] [data-option='{name}']"


@pytest.mark.parametrize("panel, view", _params({}))
def test_the_label_controls_are_in_the_pop_over_in_3d_and_act(page, served, panel, view):
    p = _open(page, served, panel, view)
    p.open_options(page)
    _unfolded(page)
    for name in LABEL_CONTROLS:
        assert page.locator(_control(name)).is_visible(), f"{panel}: {name} is not in the pop-over in 3D"
    assert page.locator(_control("labels3dAngle")).count() == 0 or page.locator(_control("labels3dAngle")).is_hidden(), "Label angle shows with Rotation: Angle only"
    assert page.locator(_control("labels3dRotation")).evaluate("(e) => e.closest('.az-pop-field').querySelector('label').textContent.trim()") == "Label rotation"
    _rest(page, p)
    assert set(page.evaluate(X_ANGLES, p.plot)) == {0}
    steps = p.undo_steps(page)
    page.select_option(_control("labels3dRotation"), "xvertical")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().labels3d || {}).rotation === 'xvertical'", p.pid)
    until(page, "([s]) => { const sc = document.querySelector(s)._fullLayout.scene._scene; sc.drawAnnotations(sc);"
                " const a = sc.fullSceneLayout.annotations.filter((x) => x.name === 'x label'); return a.length > 0 && a.every((x) => x.textangle === 90); }", [p.plot], timeout=30)
    assert p.undo_steps(page) == steps + 1, "a label control is one undoable step"
    page.keyboard.press("Escape")
    page.click(p.undo_button)
    until(page, "(id) => !('labels3d' in window.PanelManager.getPanel(id).getConfig())", p.pid)
    until(page, "([s]) => { const sc = document.querySelector(s)._fullLayout.scene._scene; sc.drawAnnotations(sc);"
                " const a = sc.fullSceneLayout.annotations.filter((x) => x.name === 'x label'); return a.length > 0 && a.every((x) => !x.textangle); }", [p.plot], timeout=30)


@pytest.mark.parametrize("panel", ["cell-count", "cell-gene"])
def test_the_label_controls_are_not_in_the_pop_over_in_2d(page, served, panel):
    p = _open(page, served, panel, PANELS[panel].views[0], three_d=False)
    p.open_options(page)
    _unfolded(page)
    for name in (*LABEL_CONTROLS, "labels3dAngle"):
        assert page.locator(_control(name)).count() == 0 or page.locator(_control(name)).is_hidden(), f"{panel}: {name} is shown in 2D"


# ------------------------------------------------------------------ S2, S14: the height axis and the color bar of a scene

HEIGHT_AND_BAR = """(s) => { const g = document.querySelector(s); const sc = g._fullLayout.scene._scene; sc.drawAnnotations(sc);
  const z = g._fullLayout.scene.zaxis; const bar = g._fullData[0].colorbar || {};
  return { zLabels: sc.fullSceneLayout.annotations.filter((a) => a.name === 'z label').length, zTitles: sc.fullSceneLayout.annotations.filter((a) => a.name === 'z title').length,
    nativeLabels: z.showticklabels, nativeTitle: (z.title && z.title.text) || '', thickness: bar.thickness, len: bar.len }; }"""


@pytest.mark.parametrize("panel, view", _params({}))
def test_the_height_axis_and_the_color_bar_are_the_same(page, served, panel, view):
    """The height's labels and title are annotations (Plotly's own would collide with the floor's labels), the color bar is the Cell Plot's: 12 px, 0.7 long."""
    p = _open(page, served, panel, view)
    _rest(page, p)
    got = page.evaluate(HEIGHT_AND_BAR, p.plot)
    assert got["zLabels"] > 0 and got["zTitles"] == 1, got
    assert got["nativeLabels"] is False and got["nativeTitle"] == "", got
    assert got["thickness"] == 12 and abs(got["len"] - 0.7) < 1e-6, got


@pytest.mark.parametrize("panel", ["cell-count", "cell-gene"])
def test_the_3d_section_has_the_nine_controls_and_axes_has_no_label_field(page, served, panel):
    p = _open(page, served, panel, PANELS[panel].views[0])
    p.open_options(page)
    _unfolded(page)
    section = "[data-popover='plot-options'] .az-pop-section[data-section='view3d']"
    assert page.locator(section).is_visible()
    assert page.locator(f"{section} > summary").inner_text().strip() == "3D"
    labels = page.eval_on_selector_all(f"{section} .az-pop-field", "(els) => els.filter((e) => !e.hidden).map((e) => (e.querySelector('label') || e).textContent.trim())")
    heatmap = ["Label side", "Label justification", "Label rotation", "Bar footprint (fraction of the cell)", "Lighting", "Axis box", "Height title", "Label padding (px)"]
    assert sorted(labels) == sorted(heatmap), labels
    axes = "[data-popover='plot-options'] .az-pop-section[data-section='axes']"
    for name in ("labels3dSide", "labels3dJustify", "labels3dRotation", "labels3dPadding"):
        assert page.locator(f"{axes} [data-option='{name}']").count() == 0, f"{name} is still in Axes"
        assert page.locator(f"{section} [data-option='{name}']").count() == 1
