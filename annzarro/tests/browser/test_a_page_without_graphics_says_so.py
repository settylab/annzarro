"""A browser gives the page no graphics (WebGL), from the start or since an error: the plot's place says that they are off, and claims no cause.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, KINDS, STORE, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_image_and_its_recipe import _open, server  # noqa: F401  (server: a fixture)

#: a browser that never had graphics: it gives no WebGL context to any canvas
NONE = """(() => { const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (kind, ...rest) { return /webgl/.test(kind) ? null : get.call(this, kind, ...rest); }; })()"""


def test_a_browser_that_never_had_graphics_is_not_told_of_an_error(page, server):  # noqa: F811
    page.goto(server[0])
    link = _open(page, server, {C: KINDS[C]}, store=STORE)
    page.goto("about:blank")
    page.add_init_script(NONE)
    page.goto(link)
    words = page.locator(".webgl-blocked__text").filter(visible=True).first
    words.wait_for(timeout=60000)
    said = words.inner_text()
    print("SAID", said)
    assert "Graphics (WebGL) are off for this page" in said and "has turned off" not in said, "AT THE QUESTION: no cause is claimed that the page cannot know"
    assert page.locator(".webgl-blocked__open").first.is_visible(), "a new tab is offered"
