"""The Transparent background option in a Cell Plot's Plot Options, Export (design-next/transparent-export.md, slice S2).

Ticked, the Download buttons, the camera and Copy give a PNG with alpha 0 where nothing is drawn; JPEG is off with its reason.
Unticked it is stored nowhere, and an export is the export it always was, byte for byte.

Same two cell plots as test_plot_options. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402
from annzarro.tests.browser.test_plot_options import A, GD, _cfgs, _menu, _open, _settings  # noqa: E402,F401


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(accept_downloads=True, viewport={"width": 1500, "height": 1000})
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


BOX = f"#export-transparent-{A}"

#: The four corner alphas of a PNG (base64 in) read in the page.
CORNERS = """async (b64) => {
  const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
  const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
  const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0);
  const w = c.width, h = c.height;
  return [[0, 0], [w - 1, 0], [0, h - 1], [w - 1, h - 1]].map(([x, y]) => Array.from(g.getImageData(x, y, 1, 1).data));
}"""


def _download(page, format, tmp_path, name):
    with page.expect_download() as dl:
        page.click(f"#download-{format}-{A}")
    out = tmp_path / name
    dl.value.save_as(out)
    return out


def test_the_box_is_in_export_off_by_default_and_stored_only_when_ticked(page, server):
    _open(page, server)
    _menu(page, A, "export")
    assert page.is_visible(BOX) and not page.is_checked(BOX)
    assert "exportTransparent" not in _settings(page, A)
    page.check(BOX)
    page.wait_for_function("(id) => window.PanelManager.saveLayout().panelConfigs[id].exportTransparent === true", arg=A)
    _menu(page, A, "export")
    page.uncheck(BOX)
    page.wait_for_function("(id) => !('exportTransparent' in window.PanelManager.saveLayout().panelConfigs[id])", arg=A)


def test_jpeg_is_off_with_its_reason_while_the_box_is_ticked(page, server):
    _open(page, server)
    _menu(page, A, "export")
    jpeg = f"#download-jpeg-{A}"
    assert page.is_enabled(jpeg)
    page.check(BOX)
    page.wait_for_function("(sel) => document.querySelector(sel).disabled", arg=jpeg)
    assert page.get_attribute(jpeg, "aria-disabled") == "true"
    assert "JPEG has no transparency" in page.get_attribute(jpeg, "title")
    assert page.is_enabled(f"#download-png-{A}") and page.is_enabled(f"#download-svg-{A}") and page.is_enabled(f"#download-webp-{A}")
    page.uncheck(BOX)
    page.wait_for_function("(sel) => !document.querySelector(sel).disabled", arg=jpeg)
    assert page.get_attribute(jpeg, "title") is None


def test_the_png_download_is_transparent_at_its_corners_when_ticked_and_opaque_when_not(page, server, tmp_path):
    _open(page, server)
    _menu(page, A, "export")
    opaque = base64.b64encode(_download(page, "png", tmp_path, "o.png").read_bytes()).decode()
    assert [c[3] for c in page.evaluate(CORNERS, opaque)] == [255, 255, 255, 255]
    _menu(page, A, "export")
    page.check(BOX)
    page.wait_for_function("(id) => window.PanelManager.saveLayout().panelConfigs[id].exportTransparent === true", arg=A)
    clear = base64.b64encode(_download(page, "png", tmp_path, "t.png").read_bytes()).decode()
    assert [c[3] for c in page.evaluate(CORNERS, clear)] == [0, 0, 0, 0]


def test_the_camera_follows_the_option(page, server, tmp_path):
    _open(page, server)
    _menu(page, A, "export")
    page.check(BOX)
    page.wait_for_function("(id) => window.PanelManager.saveLayout().panelConfigs[id].exportTransparent === true", arg=A)
    with page.expect_download() as dl:
        page.evaluate("(id) => document.querySelector(`.tile[data-tile-id=\"${id}\"] .modebar-btn[data-title=\"Download plot as a png\"]`).click()", A)
    out = tmp_path / "cam.png"
    dl.value.save_as(out)
    got = page.evaluate(CORNERS, base64.b64encode(out.read_bytes()).decode())
    assert [c[3] for c in got] == [0, 0, 0, 0]


COPY = """async ([id, transparent]) => {
  const menu = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js');
  let blob = null;
  window.ClipboardItem = class { constructor(items) { this.items = items; } };
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { write: async (items) => { blob = items[0].items['image/png']; } } });
  const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
  await menu.copyPlotToClipboard(gd, { exportWidth: 600, exportHeight: 400, ...(transparent ? { exportTransparent: true } : {}) });
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let hex = ''; for (const b of bytes) hex += b.toString(16).padStart(2, '0');
  const img = new Image(); img.src = URL.createObjectURL(blob); await img.decode();
  const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
  const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0);
  const w = c.width, h = c.height;
  return { hex, corners: [[0, 0], [w - 1, 0], [0, h - 1], [w - 1, h - 1]].map(([x, y]) => g.getImageData(x, y, 1, 1).data[3]) };
}"""


def test_copy_honours_the_option_and_is_the_copy_it_was_when_off(page, server):
    _open(page, server)
    before = page.evaluate(COPY, [A, False])
    assert before["corners"] == [255, 255, 255, 255]
    clear = page.evaluate(COPY, [A, True])
    assert clear["corners"] == [0, 0, 0, 0], "Copy with Transparent background on has clear corners"
    after = page.evaluate(COPY, [A, False])
    assert after["hex"] == before["hex"], "with it off the copy is byte-identical to what it was"


EXPORT_BYTES = """async ([id, format]) => {
  const { exportImageData } = await import('/static/js/utils/plot-export.js');
  const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
  const o = gd.__exportOptions();
  const image = await exportImageData(gd, 'full', { format, width: 600, height: 400, scale: 1, transparent: o.transparent });
  return String(image);
}"""


@pytest.mark.parametrize("format", ["png", "svg"])
def test_off_is_byte_identical_after_a_tick_and_an_untick(page, server, format):
    _open(page, server)
    before = page.evaluate(EXPORT_BYTES, [A, format])
    _menu(page, A, "export")
    page.check(BOX)
    page.wait_for_function("(id) => window.PanelManager.saveLayout().panelConfigs[id].exportTransparent === true", arg=A)
    on = page.evaluate(EXPORT_BYTES, [A, format])
    _menu(page, A, "export")
    page.uncheck(BOX)
    page.wait_for_function("(id) => !('exportTransparent' in window.PanelManager.saveLayout().panelConfigs[id])", arg=A)
    after = page.evaluate(EXPORT_BYTES, [A, format])
    assert on != before, "the option changed the image"
    assert after == before, "off again: the image is the one it was, byte for byte"
    assert "exportTransparent" not in _settings(page, A)


NOTE = f"details[data-panel='{A}'] .az-pop-transparent-note"


@pytest.mark.parametrize("text, said", [("#f0f0f0", True), ("#222222", False)], ids=["light-text", "dark-text"])
def test_light_text_on_a_transparent_image_is_said_under_the_box(page, server, text, said):
    _open(page, server, _cfgs(extra_a={"textColor": text}))
    _menu(page, A, "export")
    page.check(BOX)
    if said:
        page.wait_for_function("(sel) => { const n = document.querySelector(sel); return n && !n.hidden && n.textContent.includes('suits a dark page'); }", arg=NOTE)
        assert "Publication preset" in page.inner_text(NOTE)
    else:
        page.wait_for_function("(id) => window.PanelManager.saveLayout().panelConfigs[id].exportTransparent === true", arg=A)
        from annzarro.tests.browser import waits
        waits.expect_stays(lambda: not page.is_visible(NOTE), "dark text needs no warning on a transparent image", page=page, seconds=0.5)
    page.uncheck(BOX)
    page.wait_for_function("(sel) => { const n = document.querySelector(sel); return !n || n.hidden; }", arg=NOTE)
