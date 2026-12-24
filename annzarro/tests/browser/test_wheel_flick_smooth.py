"""A trackpad flick over the panels moves the content at once: no pause, no catch-up jump.

A trackpad swipe is a run of ~60 pixel-mode wheel events 16 ms apart, the deltas
ramping up and decaying (the OS momentum), peaking at 50 to 150 px. The page must
follow each event as it arrives, in proportion. Each case sends such a flick through
CDP Input.dispatchMouseEvent (type mouseWheel) and records, every animation frame,
the scrollTop of the page (#tile-container) and of the table body:

- no run of more than 2 frames without movement while the content is behind the wheel (a pause; events that come late are none);
- the content is never more than 1.5 events behind the wheel (no catch-up later);
- no frame steps by more than 1.5 times the largest single event delta (a jump);
- the total moved equals the sum of the deltas, across the hand-over from the table
  to the page.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import time

import pytest

from .test_wheel_handover import (  # noqa: F401  (fixtures and helpers shared with the hand-over tests)
    MAXES, PLOT, RESET, TABLE, _at, _open, browser, server)

BODY = f"{TABLE} .dataTables_scrollBody"

RECORD = """() => {
  const page = document.querySelector('#tile-container');
  const body = document.querySelector("%s");
  const rec = window.__flick = {frames: [], wheels: [], dys: [], stop: false};
  addEventListener('wheel', (e) => { rec.wheels.push(performance.now()); rec.dys.push(e.deltaY); }, {capture: true, passive: true});
  const tick = () => {
    rec.frames.push([performance.now(), page.scrollTop, body ? body.scrollTop : 0]);
    if (!rec.stop) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}""" % BODY
SETTLED = """() => {
  const f = window.__flick.frames, n = f.length;
  if (n < 30) return false;
  const last = f[n - 1];
  return f.slice(n - 30).every(r => r[1] === last[1] && r[2] === last[2]);
}"""


# Momentum-sized wheel deltas (px) of one swipe: a ramp up, a plateau, a decay
IN_TABLE = [25, 50, 75, 75, 50, 25]
FLICK = [50, 100, 150, 120, 100, 80, 60, 50]
SLOW = [4, 8, 12, 16, 20, 24] + [28] * 14 + [20, 16, 12, 8, 4]       # a slow scroll, 400 px
SLOW_ACROSS = [10, 20, 30, 40, 45] + [45] * 18 + [30, 20, 10]       # a slow scroll through the table's end, about 1000 px
LONG_FLICK = [50, 100, 150, 140, 130, 120, 100, 80, 60, 50]


def send(page, x, y, deltas):
    cdp = page.context.new_cdp_session(page)
    t0 = time.perf_counter()
    for i, d in enumerate(deltas):
        while time.perf_counter() - t0 < i * 0.016:       # 16 ms cadence, no clock wait
            pass
        cdp.send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": d})
    cdp.detach()


def behind(frames, wheels, deltas):
    """``(stall, lag)``: the longest run of frames without movement that began and stayed behind the wheel, and the most px it was behind."""
    lag = stall = run = got = k = 0
    start = before = frames[0][1] + frames[0][2]
    for at, page, table in frames:
        while k < len(wheels) and wheels[k] <= at:
            got += deltas[k]
            k += 1
        now = page + table
        late = got - (now - start)
        lag = max(lag, late)
        run = run + 1 if now == before and late > 2 else 0          # 2 px: as the sum below
        stall, before = max(stall, run), now
    return stall, lag


def measure(page, x, y, deltas):
    page.evaluate(RECORD)
    send(page, x, y, deltas)
    page.wait_for_function(SETTLED, timeout=15000)
    rec = page.evaluate("() => { window.__flick.stop = true; return window.__flick; }")
    frames, wheels = rec["frames"], rec["wheels"]
    assert len(wheels) == len(deltas), (len(wheels), len(deltas))
    stall, lag = behind(frames, wheels, rec["dys"])
    moves = [(b[1] + b[2]) - (a[1] + a[2]) for a, b in zip(frames, frames[1:])]
    final = frames[-1]
    return {"lag": round(lag), "stall": stall, "step": max(abs(m) for m in moves), "maxdelta": max(deltas),
            "moved": final[1] + final[2] - frames[0][1] - frames[0][2], "sum": sum(deltas),
            "page": final[1], "table": final[2]}


def check(r):
    assert r["stall"] <= 2, r
    assert r["lag"] <= 1.5 * r["maxdelta"], r              # what has been sent is on screen within an event
    assert r["step"] <= 1.5 * r["maxdelta"], r
    assert abs(r["moved"] - r["sum"]) <= 2, r


def _case(server, browser, name):
    page = _open(browser, server, 32, 1400)      # as many rows as leave the table more to scroll than IN_TABLE
    try:
        maxes = page.evaluate(MAXES)
        assert maxes["table"] > sum(IN_TABLE) and maxes["page"] > sum(FLICK), maxes
        assert maxes["table"] + maxes["page"] > sum(LONG_FLICK) and maxes["table"] < sum(LONG_FLICK), maxes
        page.evaluate(RESET)
        if name == "in_table":
            x, y = _at(page, BODY)
            deltas = IN_TABLE
        elif name == "slow_in_table":
            x, y = _at(page, BODY)
            deltas = SLOW
        elif name == "slow_across":
            x, y = _at(page, BODY)
            deltas = SLOW_ACROSS
        elif name == "at_table_end":
            page.evaluate("([sel, m]) => { document.querySelector(sel).scrollTop = m; }", [BODY, maxes["table"]])
            x, y = _at(page, BODY)
            deltas = FLICK
        elif name == "across_handover":
            x, y = _at(page, BODY)
            deltas = LONG_FLICK
        else:
            x, y = _at(page, f"{PLOT} .plot-controls")
            deltas = FLICK
        r = measure(page, x, y, deltas)
        print(name, r)
        return r
    finally:
        page.close()


@pytest.mark.parametrize("name", ["slow_in_table", "slow_across", "in_table", "at_table_end", "across_handover", "over_page"])
def test_flick_moves_at_once(server, browser, name):
    check(_case(server, browser, name))


def test_a_wheel_that_pauses_is_no_stall_and_a_page_that_pauses_is():
    frames = lambda tops: [(16 * n, top, 0) for n, top in enumerate(tops)]
    assert behind(frames([0, 50, 50, 50, 50, 50, 50, 150]), [10, 100], [50, 100]) == (0, 0)
    assert behind(frames([0, 50, 50, 50, 50, 50, 50, 150]), [10, 20], [50, 100]) == (5, 100)
    assert behind(frames([0, 0, 0, 0, 0]), [10], [50]) == (4, 50), "a page that does not move at all"
