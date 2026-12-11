/**
 * The image of a panel's plot, decided in one place: what the Export button and a headless export (app/headless.js, the page
 * hook window.annzarroExport) both make.
 *
 * The rules, so that the command can never drift from the button:
 *   - the size and scale come from the panel's Export settings (`options`), and an override (--width and the rest) replaces them;
 *   - an SVG is vector: its scale is 1 whatever was asked, and its size stays as set;
 *   - a full-size image is drawn again off screen, so it first runs the memory check (exportCheck). A refusal comes back as
 *     `{refused}` with the app's own sentence; nothing falls back to "as shown", whose image depends on the window;
 *   - a check that says the export comes close to the ceiling leaves a crash marker while it runs (guarded).
 *
 * `make(opts)` does the drawing and what follows it: the button saves a file, the page hook returns the image.
 */

import { guarded, refusalText } from './memory-guard-ui.js';
import { exportCheckGl } from './gl-export.js';

/** What a refused export advises: the one sentence the button's status strip and the headless report share. */
export const EXPORT_ADVICE = 'Export it as shown instead, close a plot, or show fewer cells.';

/**
 * The size, scale and transparency an image is made with.
 * @param {{width: number, height: number, scale: number, transparent?: boolean}} options - exportOptions(settings)
 * @param {string} format - 'png', 'svg', 'jpeg' or 'webp'
 * @param {{width?: number, height?: number, scale?: number, transparent?: boolean}|null} [overrides] - what the caller chose instead
 * @returns {{width: number, height: number, scale: number, transparent?: boolean, glRatio?: number}} glRatio: an SVG's, the Scale chosen (its own scale is 1)
 */
export function imageOptions(options, format, overrides = null) { // export-unused-ok: panelImage uses it; the Node test pins the size rules through it
    const o = { ...options };
    for (const key of ['width', 'height', 'scale']) {
        if (overrides && Number.isFinite(overrides[key]) && overrides[key] > 0) o[key] = overrides[key];
    }
    if (overrides && typeof overrides.transparent === 'boolean') {
        if (overrides.transparent) o.transparent = true; else delete o.transparent;
    }
    // vector: no pixels to sharpen, and the size stays as set; its WebGL layers are rasters inside it, drawn at the Scale chosen like any image's
    if (format === 'svg') { if (!(o.glRatio > 0)) o.glRatio = o.scale; o.scale = 1; }
    return o;
}

/**
 * Make the image of `gd` as the Export button does.
 * @param {HTMLElement} gd - the plot
 * @param {string} format
 * @param {Object} o
 * @param {Object} o.options - exportOptions(settings), with the panel's transparent background
 * @param {Object} [o.overrides] - see imageOptions
 * @param {string} [o.how] - 'full' (drawn again at the export's size, memory-checked), 'staged' (read from the plot drawn once at that size; the check is for its pixels) or 'shown'
 * @param {string} o.panel - the panel's id, for the crash marker
 * @param {(opts: Object) => Promise<*>} o.make - draws and delivers, given the options the image is made with
 * @returns {Promise<{value: *}|{refused: {check: Object, text: string}}>}
 */
export async function panelImage(gd, format, { options, overrides = null, how = 'full', panel, make }) {
    const opts = imageOptions(options, format, overrides);
    const check = how === 'full' || how === 'staged' ? exportCheckGl(gd, { ...opts, staged: how === 'staged', ...(how === 'staged' ? { glRatio: 1 } : {}) }) : null;
    if (check && check.verdict === 'block') return { refused: { check, text: refusalText(check, EXPORT_ADVICE) } };
    return { value: await guarded(check, { panel, action: 'export', format }, () => make(opts)) };
}
