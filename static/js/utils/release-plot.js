/**
 * Free what a Plotly graph holds on the GPU, then purge it.
 *
 * Plotly.purge (2.20) removes a WebGL plot's canvases from the page and
 * drops its data, but never destroys the scattergl scene, the regl context
 * or the WebGL context itself: their GPU buffers and the context stay until
 * the canvas is garbage-collected, and anything that still refers to the
 * scene keeps them for good. A page may hold about 16 live WebGL contexts
 * (each plot holds one since our plotly.js fork, see ANNZARRO_CHANGES.md there; two before); past that the browser drops the oldest, and a
 * panel goes blank. Every image export draws an off-screen copy of the plot
 * and purges it the same way.
 *
 * releasePlot(gd) destroys the scenes and regl contexts and loses each
 * WebGL context first, so closing a panel, redrawing one from scratch, or
 * exporting gives the memory back when it says it does.
 */

import { rememberLegendHidden } from './legend-entries.js';

/** The regl (WebGL) contexts of a graph, as Plotly keeps them on its canvases. */
function reglsOf(gd) {
    const fl = gd && gd._fullLayout;
    const out = [];
    if (fl && fl._glcanvas && typeof fl._glcanvas.each === 'function') {
        fl._glcanvas.each((d) => { if (d && d.regl) out.push(d); });
    }
    return out;
}

/** Destroy every subplot scene (2D WebGL and 3D) of `gd`. */
function destroyScenes(fl) {
    for (const plot of Object.values(fl._plots || {})) {
        const scene = plot && plot._scene;
        if (scene && typeof scene.destroy === 'function') {
            try { scene.destroy(); } catch { /* already gone */ }
        }
    }
    const gl3d = (fl._subplots && fl._subplots.gl3d) || [];
    for (const id of gl3d) {
        const scene = fl[id] && fl[id]._scene;
        if (scene && typeof scene.destroy === 'function') {
            try { scene.destroy(); } catch { /* already gone */ }
        }
    }
}

/**
 * Free the GPU side of `gd` without purging it: scenes, regl contexts and
 * the WebGL contexts. The graph cannot draw afterwards; purge or redraw it.
 * @returns {number} WebGL contexts released
 */
export function releaseGl(gd) {
    const fl = gd && gd._fullLayout;
    if (!fl) return 0;
    destroyScenes(fl);
    let released = 0;
    const lost = [];
    for (const d of reglsOf(gd)) {
        const gl = d.regl._gl;
        try { d.regl.destroy(); } catch { /* already destroyed */ }
        d.regl = null;
        try {
            const ext = gl && gl.getExtension && gl.getExtension('WEBGL_lose_context');
            if (ext && !gl.isContextLost()) {
                if (gl.canvas && typeof gl.canvas.addEventListener === 'function') lost.push(lostEvent(gl.canvas));
                ext.loseContext();
                released++;
            }
        } catch { /* no context to lose */ }
    }
    // the browser says a context is lost in a later task, and Plotly's listener on the old canvas says it to the graph div
    // ('plotly_webglcontextlost'): a graph drawn into the same div before then hears it as its own (the fork's level of detail
    // stops its refinement on it). A draw into the div waits for these first (panel-surface.js drawPlot)
    if (lost.length) {
        const settled = Promise.all(lost).then(() => { if (gd.__azGlLost === settled) gd.__azGlLost = null; });
        gd.__azGlLost = settled;
    }
    return released;
}

/** How long a draw waits at most for the context-lost events of the plot it replaces. */
const LOST_WAIT_MS = 250;

/** Resolves when `canvas` has said its context is lost, or after LOST_WAIT_MS. */
function lostEvent(canvas) {
    return new Promise((resolve) => {
        const done = () => { clearTimeout(timer); canvas.removeEventListener('webglcontextlost', done); setTimeout(resolve, 0); };
        const timer = setTimeout(done, LOST_WAIT_MS);
        canvas.addEventListener('webglcontextlost', done);
    });
}

/**
 * Release the GPU side of `gd`, then Plotly.purge it. Safe on a div that is
 * not (or no longer) a plot.
 */
export function releasePlot(gd) {
    if (!gd) return;
    // a large plot's level of detail (panels/plot-utilities/gesture-lod-host.js) stops listening before the plot is purged
    if (gd.__azLodHandle) { try { gd.__azLodHandle.destroy(); } catch (e) { console.warn('releasePlot: the gesture preview did not let go', e); } }
    // the next draw into this div hides what the legend hides now (a large plot redraws from scratch)
    try { rememberLegendHidden(gd); } catch { /* not a plot */ }
    try { releaseGl(gd); } catch (e) { console.warn('releasePlot: could not free the WebGL side', e); }
    if (typeof Plotly !== 'undefined' && Plotly.purge && gd._fullLayout) {
        try { Plotly.purge(gd); } catch { /* not a plot container */ }
    }
}

/** Live WebGL contexts held by Plotly graphs in `root` (the page by default). */
export function liveWebglContexts(root = typeof document !== 'undefined' ? document : null) {
    if (!root || !root.querySelectorAll) return 0;
    let n = 0;
    for (const gd of root.querySelectorAll('.js-plotly-plot')) {
        for (const d of reglsOf(gd)) {
            const gl = d.regl && d.regl._gl;
            if (!gl || typeof gl.isContextLost !== 'function' || !gl.isContextLost()) n++;
        }
    }
    return n;
}
