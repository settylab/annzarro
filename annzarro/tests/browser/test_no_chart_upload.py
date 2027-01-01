"""No plot offers to send its data to Plotly's cloud.

Plotly.js 4 shows a "Share chart..." button by default (`showSendToCloud`): it opens cloud.plotly.com in a new tab and posts the whole
figure to it, which no content security policy of the page stops. main.js turns it off for every plot and leaves it no address.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import pytest

from annzarro.tests.browser.test_plot_options import A, _cfgs, page, server  # noqa: F401
from annzarro.tests.browser.test_url_history_layout import _drawn, _tile, _view_link

OFFER = """() => { const gd = document.querySelector('.js-plotly-plot');
  return { on: gd._context.showSendToCloud, to: gd._context.plotlyServerURL,
           buttons: [...gd.querySelectorAll('.modebar-btn')].map(b => b.dataset.title) }; }"""


@pytest.mark.parametrize("z", [None, {"type": "obs", "key": "total_counts", "column": ""}], ids=["2d", "3d"])
def test_no_plot_offers_to_upload_its_data(page, server, z):
    page.goto(_view_link(server, [_tile(A)], {A: {**_cfgs()[A], "z": z}}))
    _drawn(page, A)
    page.wait_for_selector(".js-plotly-plot .modebar-btn", state="attached")
    offer = page.evaluate(OFFER)
    assert offer["buttons"], "the toolbar is drawn"
    assert not [b for b in offer["buttons"] if b and "hare" in b], offer
    assert offer["on"] is False and offer["to"] == "", offer
