"""Shared steps of the tests that a plot keeps the zoom the user made (Cell-Gene Plot, Cell Count Plot, 0.8.2)."""
from annzarro.tests.browser.test_memory_guard import until

RANGES = """(s) => { const l = document.querySelector(s)._fullLayout; return [Array.from(l.xaxis.range).map(Number), Array.from(l.yaxis.range).map(Number)]; }"""
SAVED = "(id) => window.PanelManager.getPanel(id).getConfig().viewport2D || null"


def close(a, b, tol=1e-3):
    """Two [[x0, x1], [y0, y1]] views that differ by less than `tol` of their span."""
    return all(abs(p - q) <= tol * max(abs(s[1] - s[0]) for s in b) for r, s in zip(a, b) for p, q in zip(r, s))


def ranges(page, plot):
    return page.evaluate(RANGES, plot)


def zoom(page, plot, pid):
    """A zoom as a drag makes it (a relayout of both ranges, into the middle half, each axis running the way it did).
    Waits until the panel has saved it. Returns (the zoomed ranges, the fitted ones)."""
    fitted = ranges(page, plot)
    view = [[r[0] + (r[1] - r[0]) / 4, r[1] - (r[1] - r[0]) / 4] for r in fitted]
    page.evaluate("""([s, v]) => Plotly.relayout(document.querySelector(s),
        {'xaxis.range[0]': v[0][0], 'xaxis.range[1]': v[0][1], 'yaxis.range[0]': v[1][0], 'yaxis.range[1]': v[1][1]})""", [plot, view])
    until(page, SAVED, pid)
    return view, fitted


def kept(page, plot, view, what, tol=1e-3, timeout=20.0):
    """The graph is at `view` (it is there at once, and stays there): waits on the ranges, not on the clock."""
    try:
        page.wait_for_function(
            """([s, v, tol]) => { const l = document.querySelector(s)._fullLayout;
                const got = [l.xaxis.range, l.yaxis.range];
                return got.every((r, i) => [0, 1].every((j) => Math.abs(r[j] - v[i][j]) <= tol * Math.max(Math.abs(v[0][1] - v[0][0]), Math.abs(v[1][1] - v[1][0])))); }""",
            arg=[plot, view, tol], timeout=timeout * 1000)
    except Exception as error:  # noqa: BLE001  (Playwright's timeout, with what the graph shows)
        raise AssertionError(f"{what}: the graph is at {ranges(page, plot)}, not at {view}") from error
    return ranges(page, plot)


def dblclick_centre(page, plot):
    box = page.query_selector(plot + " .nsewdrag").bounding_box()
    page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
