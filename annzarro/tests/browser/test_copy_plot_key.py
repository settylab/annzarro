"""Cmd/Ctrl+C copies the plot under the pointer as an image (app/copy-controls.js), and F1 says so.

The panel is the one under the pointer, else the one holding the focus. The image is Export's: its width, height and Scale (the size the PNG
download would have). Selected text anywhere, a text field, a dialog and a plot not under any pointer or focus leave the key to the browser.
The F1 help lists the key and the paste rules in force, live, and says whether they accept what C copies.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import _serve, until  # noqa: E402
from annzarro.tests.browser.test_plot_options import A, B, GD, _cfgs, _open  # noqa: E402,F401

SHOTS = os.environ.get("ANNZARRO_SHOTS")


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
            context = browser.new_context(viewport={"width": 1500, "height": 1000}, permissions=["clipboard-read", "clipboard-write"])
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


MARKER = "marker-text-not-an-image"

#: What the clipboard holds: its types, the text if any, the size of the image if any.
CLIP = """async () => {
  const items = await navigator.clipboard.read();
  const types = items.flatMap((i) => i.types);
  let text = null, w = null, h = null;
  for (const i of items) {
    if (i.types.includes('text/plain')) text = await (await i.getType('text/plain')).text();
    if (i.types.includes('image/png')) { const b = await createImageBitmap(await i.getType('image/png')); w = b.width; h = b.height; }
  }
  return { types, text, w, h };
}"""


def _seed(page):
    page.evaluate("(t) => navigator.clipboard.writeText(t)", MARKER)


def _over(page, pid):
    box = page.locator(f'.tile[data-tile-id="{pid}"] .js-plotly-plot').bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def _copied(page):
    page.wait_for_selector("text=Plot copied", timeout=30000)
    return page.evaluate(CLIP)


def _nothing_started(page):
    """The copy starts inside the key press (its status tag shows at once), so a press that took none has no tag and no toast."""
    assert not page.locator("text=Copying").count() and not page.locator("text=Plot copied").count()


def _open_two(page, server, **a):
    cfgs = _cfgs(extra_a={"exportWidth": 600, "exportHeight": 400, **a}, extra_b={"exportWidth": 500, "exportHeight": 300, "scaleExport": False})
    _open(page, server, cfgs)
    _seed(page)


def test_the_key_over_a_plot_copies_it_at_exports_size_and_scale(page, server):
    _open_two(page, server)
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    assert clip["types"] == ["image/png"] and clip["text"] is None
    assert (clip["w"], clip["h"]) == (1200, 800), "600 x 400 at the default Scale 2"


def test_scale_off_gives_the_plain_size(page, server):
    _open_two(page, server, scaleExport=False)
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    assert (clip["w"], clip["h"]) == (600, 400)


def test_the_plot_under_the_pointer_beats_the_focused_one_and_the_focus_serves_when_the_pointer_is_elsewhere(page, server):
    _open_two(page, server)
    page.focus(f"#aesthetics-menu-btn-{A}")
    _over(page, B)
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    assert (clip["w"], clip["h"]) == (500, 300), "B, under the pointer, not A, holding the focus"
    _seed(page)
    page.wait_for_selector("text=Plot copied", state="detached", timeout=30000)
    page.mouse.move(5, 5)          # over the header: no panel, so the focus decides
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    assert (clip["w"], clip["h"]) == (1200, 800), "A, holding the focus"


def test_selected_text_a_text_field_and_no_panel_leave_the_key_to_the_browser(page, server):
    _open_two(page, server)
    _over(page, A)
    # text selected anywhere: the browser copies it, the plot is not
    page.evaluate("""() => { const h = document.querySelector('.app-title'); const r = document.createRange(); r.selectNodeContents(h);
      const s = getSelection(); s.removeAllRanges(); s.addRange(r); }""")
    want = page.evaluate("() => getSelection().toString()")
    assert want.strip()
    page.keyboard.press("ControlOrMeta+c")
    until(page, "(w) => navigator.clipboard.readText().then((t) => t === w)", want, timeout=30)
    assert "image/png" not in page.evaluate(CLIP)["types"]
    assert not page.locator("text=Plot copied").count()
    # no panel under the pointer or holding the focus
    page.evaluate("() => getSelection().removeAllRanges()")
    _seed(page)
    page.mouse.move(5, 5)
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    page.keyboard.press("ControlOrMeta+c")
    _nothing_started(page)
    assert page.evaluate(CLIP)["text"] == MARKER
    assert not page.locator("text=Plot copied").count()
    # an empty text field has the key, though the pointer is over a plot
    page.evaluate("""() => { const i = document.createElement('input'); i.id = 'scratch'; document.body.append(i); i.focus(); }""")
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    _nothing_started(page)
    assert page.evaluate(CLIP)["text"] == MARKER
    assert not page.locator("text=Plot copied").count()


def test_the_copy_button_says_the_key(page, server):
    _open_two(page, server)
    page.click(f"#aesthetics-menu-btn-{A}")
    button = page.locator(f"#copy-to-clipboard-{A}")
    button.wait_for()
    assert "Ctrl+C" in button.get_attribute("title") or "⌘C" in button.get_attribute("title")
    assert button.get_attribute("aria-keyshortcuts") in ("Control+C", "Meta+C")


POLICY = """async (rules) => {
  const { Policy } = await import('/static/js/policy.js');
  await Policy.fresh();
  return Policy.version();
}"""


def _policy(page, rules):
    page.route("**/api/v1/policy/effective*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({"version": "t", "values": {"ui.paste_focus.rules": rules}})))
    page.evaluate(POLICY, rules)


def _shot(page, name):
    if SHOTS:
        page.set_viewport_size({"width": 1500, "height": 1500})
        page.locator("#keyboard-shortcuts-modal .modal-content").screenshot(path=os.path.join(SHOTS, name))


def test_f1_lists_the_copy_key_and_the_paste_rules_in_force_and_follows_them_live(page, server):
    _open_two(page, server)
    page.keyboard.press("F1")
    page.wait_for_selector("#keyboard-shortcuts-modal.show")
    text = page.inner_text("#keyboard-shortcuts-modal")
    for word in ("Copy the plot under the pointer", "selected text is copied as usual", "Paste a cell or gene name to focus it", "Move the panel", "Undo the last change"):
        assert word in text, word
    rules = "#shortcut-paste-rules"
    page.wait_for_selector(f"{rules} [data-compat]")
    assert "Currently matches: a cell name, else a gene symbol or Ensembl ID" in page.inner_text(rules)
    assert page.get_attribute(f"{rules} [data-compat]", "data-compat") == "no", "the standard rule takes one word, and C writes the hover label"
    assert "it carries the cell" in page.inner_text(rules)
    _shot(page, "f1-standard-rule.png")
    # the policy changes while the dialog is open: the row follows, and now accepts C's text
    _policy(page, [{"pattern": "^(?<cell>\\S+)\\n", "dataset_match": "prefix", "enabled": True}])
    page.wait_for_selector(f"{rules} [data-compat=yes]")
    assert "C copies a text these rules accept" in page.inner_text(rules)
    assert "Set by this server" in page.inner_text(rules)
    _shot(page, "f1-accepting-rule.png")


EDIT_COPY = """() => { const e = new CustomEvent('annzarro:edit-copy', { cancelable: true }); document.dispatchEvent(e); return e.defaultPrevented; }"""


def test_the_desktop_edit_menus_copy_is_taken_by_the_page_under_the_same_rules(page, server):
    _open_two(page, server)
    _over(page, A)
    assert page.evaluate(EDIT_COPY) is True
    clip = _copied(page)
    assert clip["types"] == ["image/png"] and (clip["w"], clip["h"]) == (1200, 800)
    # selected text: not taken, so the main process does the native copy
    page.evaluate("""() => { const h = document.querySelector('.app-title'); const r = document.createRange(); r.selectNodeContents(h);
      const s = getSelection(); s.removeAllRanges(); s.addRange(r); }""")
    assert page.evaluate(EDIT_COPY) is False
    # a text field has the key too
    page.evaluate("""() => { getSelection().removeAllRanges(); const i = document.createElement('input'); document.body.append(i); i.focus(); }""")
    assert page.evaluate(EDIT_COPY) is False
