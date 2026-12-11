/**
 * The WebGL canvas of an export (operator, 2026-12-10). A figure's WebGL layers (scattergl, large-plot mode, 3D) are drawn on a canvas of
 * width x height x `plotGlPixelRatio` per side, and the SVG that becomes the image takes that raster as it is. So the ratio, not the screen, makes
 * the points of an export sharp, and it is chosen by the action that asks for the image, never read from the window inside `fullImage`:
 *   - export downloads, Copy at export size and the headless export: Scale, so a 2x image has 2x points, on any screen;
 *   - Copy at size on screen (Ctrl/Cmd+C): Scale x the screen's device pixel ratio, the image is Scale x the size and the layer is supersampled.
 * This module is that choice, what such a canvas costs the memory check, and the limit of a canvas (a browser draws at most about 16,384 pixels per
 * side, and a bigger one comes back blank).
 */
import { Config } from '../config.js';
import { exportCheck } from './memory-guard-ui.js';
import { canSnapshot } from './plot-export.js';

/** The most pixels per side any browser's canvas keeps (Chrome 16,384). A WebGL context reports its own, which may be less. */
const SIDE_CEILING = 16384;

let _side = null;

/** The longest side of a WebGL canvas in this browser: the context's texture, renderbuffer and viewport limits, up to the ceiling. */
function glSide() {
    if (_side) return _side;
    let side = SIDE_CEILING;
    try {
        const gl = document.createElement('canvas').getContext('webgl');
        if (gl) {
            const view = gl.getParameter(gl.MAX_VIEWPORT_DIMS) || [];
            side = Math.min(side, gl.getParameter(gl.MAX_TEXTURE_SIZE) || side, gl.getParameter(gl.MAX_RENDERBUFFER_SIZE) || side, view[0] || side, view[1] || side);
        }
    } catch { /* no context: the ceiling */ }
    _side = side;
    return side;
}

/** The longest side allowed: ui.memory.canvas_px when the site sets it (or a test), else what the browser keeps. */
function canvasSide() {
    const own = Number(Config.DEFAULTS && Config.DEFAULTS.MEMORY && Config.DEFAULTS.MEMORY.canvas_px);
    return own > 0 ? Math.min(own, SIDE_CEILING) : glSide();
}

/** Whether the graph draws WebGL (large-plot mode, a 3D scene, scattergl): only then does the ratio matter, or cost anything. */
function hasGl(gd) {
    const fl = gd && gd._fullLayout;
    if (gd && gd.__isLarge) return true;
    if (fl && typeof fl._has === 'function' && fl._has('gl')) return true;
    return ((gd && gd.data) || []).some((t) => t && /gl$|3d$|^(mesh3d|surface|volume|isosurface)$/.test(t.type || ''));
}

/** What the WebGL canvas holds per pixel while the export runs: the colour and the picking canvas, and a 3D scene's depth-blending buffers beside them. */
const pixelBytes = (gd) => (!hasGl(gd) ? 0 : ((gd._fullLayout && gd._fullLayout.scene) ? 24 : 8));

/**
 * The ratio of the WebGL canvas of an image: Scale, or Scale x the screen's device pixel ratio for a copy at the size on screen.
 * @param {{scale?: number}} opts
 * @param {{onScreen?: boolean, dpr?: number}} [how]
 */
// export-unused-ok: held by the Node test (gl-export.test.mjs)
export function glRatioFor(opts, how = {}) {
    const scale = Math.max(1, Number(opts && opts.scale) || 1);
    return how.onScreen ? scale * Math.max(1, Number(how.dpr) || 1) : scale;
}

/** The check of a refused canvas, shaped like the memory guard's (utils/memory-guard.js check). */
function tooBig(width, height, ratio, side) {
    const w = Math.round(width * ratio), h = Math.round(height * ratio);
    const fmt = (n) => n.toLocaleString('en-US');
    return { verdict: 'block', fits: false, risky: false, binding: 'canvas', needBytes: 0, freeBytes: 0, limitBytes: 0, measured: false, hopeless: true, doomed: true,
        why: `its WebGL canvas would be ${fmt(w)} by ${fmt(h)} pixels, and this browser draws at most ${fmt(side)} on a side` };
}

/**
 * The memory check of an image export of `gd`, with its WebGL canvas: the check itself (utils/memory-guard-ui.js exportCheck, whose estimate takes the canvas's
 * pixels) and, before it, the browser's limit of a canvas, which refuses cleanly instead of returning a blank image.
 * @param {HTMLElement} gd
 * @param {{width: number, height: number, scale: number, glRatio?: number}} opts - glRatio defaults to Scale
 */
export function exportCheckGl(gd, opts = {}) {
    const ratio = opts.glRatio > 0 ? opts.glRatio : Math.max(1, Number(opts.scale) || 1);
    const bytes = pixelBytes(gd);
    if (bytes > 0) {
        const side = canvasSide();
        if (Math.max(opts.width || 1200, opts.height || 800) * ratio > side) return tooBig(opts.width || 1200, opts.height || 800, ratio, side);
    }
    return exportCheck(gd, { ...opts, glRatio: ratio, glPixelBytes: bytes });
}

/** What a copy to the clipboard says when the 2x it asked for was too large and it was made from what is on screen instead. */
export const SCREEN_RESOLUTION_NOTICE = 'Copied at screen resolution: 2x was too large for this browser';

/**
 * The plan of a copy: the options of its image with the ratio of its WebGL canvases, the memory check, and whether it falls back to the image AS SHOWN.
 * Copy at size on screen (Ctrl/Cmd+C) does, when its Scale x the screen's ratio is refused: a 2D plot is made of what is drawn, which needs no second canvas
 * and no second set of point buffers (utils/plot-export.js snapshotImage reads the canvases that are there); a 3D scene, which cannot be read as shown, is drawn
 * again at Scale 1 on a canvas of the screen's density (a quarter of the pixels at 2x, with a check of its own). Either says so (`notice`); it is refused
 * cleanly only when even that does not fit. Every other image is refused cleanly at once.
 * @param {HTMLElement} gd
 * @param {{width: number, height: number, scale: number}} opts - exportOptions(settings)
 * @param {{onScreen?: boolean}} [how]
 * @returns {{gl: Object, check: ?Object, shown: boolean, notice: boolean}} check is null when the copy is made AS SHOWN; notice: it is not at the size asked for
 */
export function copyPlan(gd, opts, how = {}) {
    const gl = { ...opts, glRatio: glRatioFor(opts, { onScreen: how.onScreen, dpr: globalThis.devicePixelRatio }) };
    const check = exportCheckGl(gd, gl);
    if (check.verdict !== 'block' || !how.onScreen) return { gl, check, shown: false, notice: false };
    if (canSnapshot(gd)) return { gl, check: null, shown: true, notice: true };
    const less = { ...opts, scale: 1, glRatio: glRatioFor({ scale: 1 }, { onScreen: true, dpr: globalThis.devicePixelRatio }) };
    const again = exportCheckGl(gd, less);
    return again.verdict === 'block' ? { gl, check, shown: false, notice: false } : { gl: less, check: again, shown: false, notice: true };
}
