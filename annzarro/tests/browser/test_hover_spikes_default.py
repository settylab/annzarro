"""Hover spikes of a 3D plot are off by default (operator, 2026-12-09: "they seem slow to render in large plots").

A 3D Cell Plot opens without the lines to the axes; Plot Options' Hover spikes (Axes) draws them; a link that says showSpikes: true
opens with them on, and one that says nothing about them (it was written when they were on by default) opens with them off.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import (  # noqa: F401  (fixtures and helpers)
    A, GD, _cfgs, _link, _menu, page, server)

Z = {"type": "obs", "key": "total_counts", "column": ""}
SPIKES = """(id) => { const gd = (%s)(id); const s = gd && gd._fullLayout && gd._fullLayout.scene;
    return s && s.zaxis && s.zaxis.range ? [s.xaxis.showspikes, s.yaxis.showspikes, s.zaxis.showspikes] : null; }""" % GD


def _open_3d(page, server, **extra):
    page.goto(_link(server, _cfgs(extra_a={"z": Z, **extra})))
    return until(page, SPIKES, A, timeout=60)


def test_a_3d_plot_opens_without_hover_spikes_and_the_check_is_unticked(page, server):
    assert _open_3d(page, server) == [False, False, False]
    _menu(page, A, "axes")
    assert page.is_visible(f"#show-spikes-{A}") and not page.is_checked(f"#show-spikes-{A}")
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().showSpikes !== true", A)


def test_ticking_hover_spikes_draws_them_and_unticking_hides_them(page, server):
    _open_3d(page, server)
    _menu(page, A, "axes")
    page.check(f"#show-spikes-{A}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showSpikes === true", A)
    until(page, "(id) => { const s = (%s)(id)._fullLayout.scene; return s.xaxis.showspikes && s.yaxis.showspikes && s.zaxis.showspikes; }" % GD, A)
    page.uncheck(f"#show-spikes-{A}")
    until(page, "(id) => { const s = (%s)(id)._fullLayout.scene; return !s.xaxis.showspikes && !s.yaxis.showspikes && !s.zaxis.showspikes; }" % GD, A)


def test_a_link_that_says_spikes_on_opens_with_them_on(page, server):
    assert _open_3d(page, server, showSpikes=True) == [True, True, True]
    _menu(page, A, "axes")
    assert page.is_checked(f"#show-spikes-{A}")


@pytest.mark.parametrize("value", [False, None], ids=["says-off", "says-nothing"])
def test_a_link_that_says_off_or_nothing_opens_with_them_off(page, server, value):
    extra = {} if value is None else {"showSpikes": value}
    assert _open_3d(page, server, **extra) == [False, False, False]
