"""The per-plot point budget of a swarm (design 0.9.1 swarm 3.4): the cost of drawing 50,000 to 400,000 points the way the swarm figure does
(one `scattergl` trace, a color string and a hover string per point), measured in headless Chromium with the vendored Plotly.

The rule: the largest budget at which building the arrays plus the first draw stays under 300 ms, rounded down to 50,000. Reported, never asserted.
Run through the bench lock with a watchdog OUTSIDE Python (a blocked Playwright call ignores SIGALRM):

    run-timed perl -e 'alarm 540; exec @ARGV' python scripts/bench_swarm_budget.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIZES = (50_000, 100_000, 200_000, 400_000)
LIMIT_MS = 300
REPEATS = 3

PAGE = """async ({n, repeats}) => {
  const out = [];
  for (let r = 0; r < repeats; r++) {
    const div = document.createElement('div');
    div.style.cssText = 'width:900px;height:600px';
    document.body.appendChild(div);
    const t0 = performance.now();
    const x = new Float64Array(n), y = new Float64Array(n), color = new Array(n), text = new Array(n);
    for (let i = 0; i < n; i++) {
      x[i] = (i % 24) + ((i * 0.618) % 1 - 0.5) * 0.7; y[i] = Math.sin(i) * 3;
      color[i] = i % 3 ? 'rgba(68, 119, 170, 0.8)' : 'rgba(238, 102, 119, 0.8)';
      text[i] = 'cell ' + i + '<br>G' + (i % 24) + ' \\u00b7 ' + y[i].toFixed(3);
    }
    const t1 = performance.now();
    await Plotly.newPlot(div, [{type: 'scattergl', mode: 'markers', x, y, marker: {size: 4, color}, hovertext: text, hoverinfo: 'text'}], {margin: {l: 40, r: 10, t: 10, b: 30}});
    await new Promise((res) => requestAnimationFrame(() => requestAnimationFrame(res)));
    const t2 = performance.now();
    out.push({build: t1 - t0, draw: t2 - t1});
    Plotly.purge(div); div.remove();
  }
  return out;
}"""


def main():
    bundle = os.path.join(ROOT, "static", "vendor", "js", "plotly-2.35.3-annzarro.min.js")
    best = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1000, "height": 700})
        page.set_content("<html><body></body></html>")
        page.add_script_tag(path=bundle)
        for n in SIZES:
            runs = page.evaluate(PAGE, {"n": n, "repeats": REPEATS})
            runs.sort(key=lambda r: r["build"] + r["draw"])
            mid = runs[len(runs) // 2]
            total = mid["build"] + mid["draw"]
            print(f"{n:>8} points: build {mid['build']:.0f} ms, draw {mid['draw']:.0f} ms, total {total:.0f} ms", flush=True)
            if total <= LIMIT_MS:
                best = n
        browser.close()
    print(f"largest budget within {LIMIT_MS} ms: {best}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
