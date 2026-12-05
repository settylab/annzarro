/**
 * Whether this browser can draw a large 3D plot on the Plotly fork's typed path (design-next/large-3d-083.md 3.3).
 *
 * A marker larger than the GPU's point size limit (ALIASED_POINT_SIZE_RANGE; the fork checks 2 x (size x devicePixelRatio + 1)
 * device pixels), or a disc shader that does not compile, sends a scatter3d trace to the fork's per-point glyph path, which at tens of
 * millions of points ends the tab. Nothing of ours computes that limit: before the first large 3D draw of a page (and again if the
 * pixel ratio changed) a 2-point typed trace is drawn in a hidden 64x64 plot with the same marker attributes, and the fork's own
 * answer is read from its trace object (`flatState` is an object, `discBlocker` is ''). When the largest size is blocked the canary
 * tries 10, 5 and 2 px, and the first that passes is the most large 3D draws here. When none does, large 3D is refused on this browser.
 */
import { Config } from '../config.js';
import { releasePlot } from './release-plot.js';
import { drawScratchPlot } from './panel-surface.js';

/** The marker sizes tried, largest first, at most `largest`. */
// export-unused-ok: unit-tested (large-plot.test.mjs)
export function canarySizes(largest) {
  return [...new Set([largest, 10, 5, 2].filter((s) => s <= largest && s > 0))].sort((a, b) => b - a);
}

let _result = null;           // { ok, blocker, maxSize, dpr }
let _running = null;

/** What the canary found, or null before it has run (a size is clamped to it as soon as it is known). */
// export-unused-ok: read by the browser tests (test_large_3d.py) and the harness
export function discCanaryResult() {
  return _result && _result.dpr === (window.devicePixelRatio || 1) ? _result : null;
}

/** The largest marker (px) a large 3D plot may draw here; no limit before the canary has run. */
export function discCanaryLimit() {
  const r = discCanaryResult();
  return r && r.ok ? r.maxSize : Infinity;
}

/** Draw the 2-point trace at `size`; the fork's verdict on it: '' when it takes the typed path, else the blocker. */
async function tryOnce(size) {
  const div = document.createElement('div');
  div.style.cssText = 'position: fixed; left: -10000px; top: 0; width: 64px; height: 64px; visibility: hidden';
  document.body.appendChild(div);
  try {
    const uid = `az-canary-${size}`;
    const trace = { type: 'scatter3d', mode: 'markers', uid, x: new Float32Array([0, 1]), y: new Float32Array([0, 1]), z: new Float32Array([0, 1]),
      hoverinfo: 'skip', marker: { symbol: 'circle', size, opacity: 1, color: '#000000', line: { width: 0 } } };
    await drawScratchPlot(div, [trace], { width: 64, height: 64, margin: { l: 0, r: 0, t: 0, b: 0 }, showlegend: false,
      scene: { xaxis: { type: 'linear' }, yaxis: { type: 'linear' }, zaxis: { type: 'linear' } } });
    const scene = div._fullLayout && div._fullLayout.scene && div._fullLayout.scene._scene;
    const plot = scene && scene.traces && scene.traces[uid] && scene.traces[uid].scatterPlot;
    if (!plot) return 'no scatter object (WebGL is not available)';
    if (plot.discBlocker) return plot.discBlocker;
    return plot.flatState && typeof plot.flatState === 'object' ? '' : 'the trace did not take the typed path';
  } catch (error) {
    return `the check failed: ${error && error.message ? error.message : error}`;
  } finally {
    try { releasePlot(div); } catch { /* not a plot */ }
    div.remove();
  }
}

/**
 * Run the canary once per page and pixel ratio (concurrent callers share one run). Never throws.
 * @returns {Promise<{ok: boolean, blocker: string, maxSize: number}>}
 */
export function runDiscCanary() {
  const have = discCanaryResult();
  if (have) return Promise.resolve(have);
  if (_running) return _running;
  _running = (async () => {
    let blocker = '';
    for (const size of canarySizes(Number(Config.DEFAULTS.LARGE_3D_MAX_POINT_SIZE) || 20)) {
      blocker = await tryOnce(size);
      if (!blocker) { _result = { ok: true, blocker: '', maxSize: size, dpr: window.devicePixelRatio || 1 }; return _result; }
    }
    _result = { ok: false, blocker, maxSize: 0, dpr: window.devicePixelRatio || 1 };
    return _result;
  })().finally(() => { _running = null; });
  return _running;
}
