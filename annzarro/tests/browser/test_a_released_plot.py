"""The place of a released plot is used again: a large plot that a subset makes small is drawn anew in the same place."""
from annzarro.tests.browser.test_plot_options import A, DRAWN, _cfgs, _link, page, server  # noqa: F401  (fixtures; `page` asks at its end that no error came)
from annzarro.tests.browser.waits import _wait

AGAIN = """async () => {
    const { releasePlot } = await import('/static/js/utils/release-plot.js');
    const host = document.body.appendChild(document.createElement('div'));
    host.style.cssText = 'position:fixed;left:0;top:0;width:300px;height:200px;z-index:99999;background:white';
    const draw = () => Plotly.newPlot(host, [{ x: [1, 2, 3], y: [1, 2, 3], mode: 'markers' }], { width: 300, height: 200, margin: { l: 0, r: 0, t: 0, b: 0 } });
    window.__told = [];
    await draw();
    releasePlot(host);
    await draw();
    for (const name of ['plotly_hover', 'plotly_relayout']) host.on(name, () => window.__told.push(name));
    await Plotly.relayout(host, { 'xaxis.range': [0, 4], 'yaxis.range': [0, 4] });
}"""


def test_a_plot_drawn_where_one_was_released_tells_its_listeners(page, server):  # noqa: F811
    """Holds what is right already: it answers as any other plot."""
    page.goto(_link(server, _cfgs()))
    page.wait_for_function(DRAWN, arg=A, timeout=60000)
    page.evaluate(AGAIN)
    page.mouse.move(140, 90)
    page.mouse.move(150, 100, steps=4)      # the point in its middle
    _wait(page, lambda: page.evaluate("() => window.__told") == ["plotly_relayout", "plotly_hover"], "the user's hand and a new range are told")
