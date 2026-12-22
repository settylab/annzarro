"""Cmd/Ctrl+C copies the plot under the pointer as an image (app/copy-controls.js), and F1 says so.

The panel is the one under the pointer, else the one holding the focus. The image is at the plot's size on screen, with Export's Scale (operator, 2026-12-10; Copy at export size is the button's other action). Selected text anywhere, a text field, a dialog and a plot not under any pointer or focus leave the key to the browser.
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
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402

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
            wait_for_late_errors(page)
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


def _shown(page, pid):
    """The plot's whole figure on screen in whole CSS px: what Copy (Ctrl/Cmd+C) is made at (operator, 2026-12-10)."""
    return tuple(page.evaluate("(id) => { const L = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)._fullLayout; return [Math.round(L.width), Math.round(L.height)]; }", pid))


def _open_two(page, server, **a):
    cfgs = _cfgs(extra_a={"exportWidth": 600, "exportHeight": 400, **a}, extra_b={"exportWidth": 500, "exportHeight": 300, "scaleExport": False})
    _open(page, server, cfgs)
    _seed(page)


def test_the_key_over_a_plot_copies_it_at_the_size_on_screen_and_exports_scale(page, server):
    _open_two(page, server)
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    assert clip["types"] == ["image/png"] and clip["text"] is None
    w, h = _shown(page, A)
    assert (clip["w"], clip["h"]) == (2 * w, 2 * h), "the size on screen at the default Scale 2, not Export's 600 x 400"


def test_scale_off_gives_the_plain_size(page, server):
    _open_two(page, server, scaleExport=False)
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    assert (clip["w"], clip["h"]) == _shown(page, A), "the size on screen at Scale 1"


def test_the_plot_under_the_pointer_beats_the_focused_one_and_the_focus_serves_when_the_pointer_is_elsewhere(page, server):
    _open_two(page, server)
    page.focus(f"#aesthetics-menu-btn-{A}")
    _over(page, B)
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    assert (clip["w"], clip["h"]) == _shown(page, B), "B, under the pointer, not A, holding the focus (its Scale is off)"
    _seed(page)
    page.wait_for_selector("text=Plot copied", state="detached", timeout=30000)
    page.mouse.move(5, 5)          # over the header: no panel, so the focus decides
    page.keyboard.press("ControlOrMeta+c")
    clip = _copied(page)
    w, h = _shown(page, A)
    assert (clip["w"], clip["h"]) == (2 * w, 2 * h), "A, holding the focus (Scale 2)"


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
    for word in ("Copy the plot under the pointer", "selected text is copied as usual", "Move the panel", "Undo the last change",
                 "A copied view or a dataset link is applied or opened too."):
        assert word in text, word
    mac = page.evaluate("() => /Mac|iPod|iPhone|iPad/.test(navigator.platform)")
    assert ("On Mac, use" in text) != mac, "the note about the Mac's keys shows off macOS only: the table shows them on a Mac"
    assert "t, l) only work" in text, "L is in the single-key list"
    assert "Paste it with \u2318V" in text or "Paste it with Ctrl+V" in text, "the C row names the paste key as the keys column does"
    rules = "#shortcut-paste-rules"
    page.wait_for_selector(f"{rules} [data-compat]")
    row = page.inner_text(rules)
    assert "Set the focused cell or gene from the text in the clipboard, if it matches: a cell name, else a gene symbol or Ensembl ID." in row
    assert "Compatible with the hover info copied with C." in row, "the default rule takes the hover label C copies"
    assert "Settings" not in row and "administrator" not in row, "the source is in the hover, not the row"
    assert "Settings, Features, Paste to focus" in page.get_attribute(f"{rules} [data-compat]", "title")
    _shot(page, "f1-compatible.png")
    # the policy changes while the dialog is open: the row follows, and the sentence about C is gone, not negated
    _policy(page, [{"pattern": "^(?<cell>[ACGT]{3})$", "dataset_match": "prefix", "enabled": True}])
    page.wait_for_function("(sel) => document.querySelector(sel).dataset.compat === 'no'", arg=f"{rules} [data-compat]")
    row = page.inner_text(rules)
    assert "if it matches: pattern ^(?<cell>[ACGT]{3})$." in row
    assert "hover info" not in row and "Compatible" not in row
    assert "Set by the administrator" in page.get_attribute(f"{rules} [data-compat]", "title")
    _shot(page, "f1-not-compatible.png")


EDIT_COPY = """() => { const e = new CustomEvent('annzarro:edit-copy', { cancelable: true }); document.dispatchEvent(e); return e.defaultPrevented; }"""


def test_the_desktop_edit_menus_copy_is_taken_by_the_page_under_the_same_rules(page, server):
    _open_two(page, server)
    _over(page, A)
    assert page.evaluate(EDIT_COPY) is True
    clip = _copied(page)
    w, h = _shown(page, A)
    assert clip["types"] == ["image/png"] and (clip["w"], clip["h"]) == (2 * w, 2 * h)
    # selected text: not taken, so the main process does the native copy
    page.evaluate("""() => { const h = document.querySelector('.app-title'); const r = document.createRange(); r.selectNodeContents(h);
      const s = getSelection(); s.removeAllRanges(); s.addRange(r); }""")
    assert page.evaluate(EDIT_COPY) is False
    # a text field has the key too
    page.evaluate("""() => { getSelection().removeAllRanges(); const i = document.createElement('input'); document.body.append(i); i.focus(); }""")
    assert page.evaluate(EDIT_COPY) is False


def _clip_text_and_types(page):
    return page.evaluate(CLIP)


def test_plain_c_and_the_copy_key_do_not_cross(page, server):
    _open_two(page, server)
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    assert _copied(page)["types"] == ["image/png"]
    page.keyboard.press("c")                          # the hover label or the view of the plot, as text
    page.wait_for_selector("text=/View copied|Copied hover info/", timeout=30000)
    clip = _clip_text_and_types(page)
    assert "image/png" not in clip["types"] and clip["text"], "C replaced the image with its text"
    page.locator("text=Plot copied").first.wait_for(state="detached", timeout=30000)
    page.keyboard.press("ControlOrMeta+c")
    page.wait_for_selector("text=Plot copied", timeout=30000)
    assert page.evaluate(CLIP)["types"] == ["image/png"], "and the key replaced the text with the image"


REFUSE = """() => { navigator.clipboard.write = () => Promise.reject(new DOMException('refused', 'NotAllowedError')); }"""
NO_API = """() => { Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined }); }"""


@pytest.mark.parametrize("script, sentence", [
    (REFUSE, "The image could not be copied; use Download instead."),
    (NO_API, "The browser copies images only on https or localhost; use Download instead."),
])
def test_a_refused_write_shows_the_not_copied_tag_and_no_toast(page, server, script, sentence):
    _open_two(page, server)
    page.evaluate(script)
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    tag = page.locator(f'.tile[data-tile-id="{A}"] .ps-tag[data-tag="export"]')
    tag.wait_for(timeout=30000)
    page.wait_for_function("(s) => s.textContent.trim() === 'Not copied'", arg=tag.element_handle())
    assert sentence in (tag.get_attribute("title") or "")
    assert not page.locator("text=Plot copied").count()


LOAD_TITLE = "() => { const t = document.getElementById('session-modal-title'); return !!t && t.closest('.modal').classList.contains('show') && t.textContent === 'Load panel set'; }"


def test_plain_l_opens_load_panel_set_but_not_in_a_text_field_or_over_a_dialog(page, server):
    _open_two(page, server)
    page.evaluate("""() => { const i = document.createElement('input'); i.id = 'scratch'; document.body.append(i); i.focus(); }""")
    page.keyboard.press("l")
    assert page.input_value("#scratch") == "l"
    assert not page.evaluate(LOAD_TITLE), "typing l in a field is typing"
    page.evaluate("() => document.getElementById('scratch').blur()")
    page.keyboard.press("F1")
    page.wait_for_selector("#keyboard-shortcuts-modal.show")
    page.keyboard.press("l")
    assert not page.evaluate(LOAD_TITLE), "not over another dialog"
    page.click("#keyboard-shortcuts-modal .modal-footer button")
    page.wait_for_selector("#keyboard-shortcuts-modal.show", state="detached")
    page.keyboard.press("l")
    page.wait_for_function(LOAD_TITLE)


def test_the_chord_still_opens_it(page, server):
    _open_two(page, server)
    page.keyboard.press("ControlOrMeta+Shift+L")
    page.wait_for_function(LOAD_TITLE)


@pytest.mark.parametrize("platform, mac", [("MacIntel", True), ("Win32", False)])
def test_the_footnote_about_the_macs_keys_shows_off_macos_only(page, server, platform, mac):
    page.add_init_script(f"Object.defineProperty(navigator, 'platform', {{ get: () => '{platform}' }})")
    _open_two(page, server)
    page.keyboard.press("F1")
    page.wait_for_selector("#keyboard-shortcuts-modal.show")
    text = page.inner_text("#keyboard-shortcuts-modal")
    assert ("On Mac, use" in text) is not mac
    assert ("⌘S" in text) is mac and ("Ctrl+S" in text) is not mac, "the table's keys follow the platform"
    assert "t, l) only work" in text


# Set the page's JS heap ceiling so that `free` bytes are left after what the ledger holds now (test_memory_guard.SET_FREE).
def test_a_copy_the_memory_check_blocks_says_so_and_leaves_the_clipboard_alone(page, server):
    """Design test 8: the check runs before the write, so a blocked copy never touches the clipboard (the marker text stays), shows the
    status tag `Not copied: <limit>` and no toast."""
    from annzarro.tests.browser.test_memory_guard import SET_FREE
    _open_two(page, server)
    page.evaluate(SET_FREE, 1000)                      # a thousand bytes left: the export of a plot never fits
    page.click(f"#aesthetics-menu-btn-{A}")           # Copy at export size is refused cleanly; Ctrl/Cmd+C falls back to the image as shown (the next test)
    page.click("[data-popover='plot-options'] .az-pop-copy-btn >> text=/^Copy at export size$/")
    tag = page.locator(f'.tile[data-tile-id="{A}"] .ps-tag[data-tag="memory"]')
    tag.wait_for(timeout=30000)
    assert tag.inner_text() == "Not copied: JS memory"
    clip = _clip_text_and_types(page)
    assert clip["types"] == ["text/plain"] and clip["text"] == MARKER, clip
    assert not page.locator("text=Plot copied").count()


def test_the_copy_key_the_memory_check_blocks_falls_back_to_the_image_as_shown_and_says_so(page, server):
    """Operator, 2026-12-10: Copy at size on screen, refused at Scale x the screen's ratio, copies what is already drawn instead."""
    from annzarro.tests.browser.test_memory_guard import SET_FREE
    _open_two(page, server)
    page.evaluate(SET_FREE, 1000)
    _over(page, A)
    page.keyboard.press("ControlOrMeta+c")
    page.wait_for_selector("text=Copied at screen resolution: 2x was too large for this browser", timeout=30000)
    clip = page.evaluate(CLIP)
    assert clip["types"] == ["image/png"] and clip["w"] > 0, clip
    assert not page.locator(f'.tile[data-tile-id="{A}"] .ps-tag[data-tag="memory"]').count()
