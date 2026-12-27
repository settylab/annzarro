/**
 * The size of a plot on screen as an export size, and the two Copy actions of Export (operator, 2026-12-10).
 *
 * "Use the size on screen" is an action, not a mode: it writes Width and Height once, from the whole figure the panel draws (`_fullLayout`, CSS px),
 * as one undoable step, and the numbers stay as they are when the plot is resized later. Copy (Ctrl/Cmd+C) is made at that size, so the paste looks like
 * the screen; Copy at export size uses Export's Width and Height. Both keep Export's Scale and Transparent background: the layout is made at
 * width x height, and Scale only multiplies the pixels at rasterization (utils/plot-export.js fullImage).
 *
 * The size is the settled one: a plot that follows a resize by stretching its picture (resize-stretch.js) or sits in a layout transition
 * (utils/layout-motion.js) has no settled size yet, and the action waits for the fit.
 */
import { isStretched } from './resize-stretch.js';
import { moving } from '../../utils/layout-motion.js';
import { pythonFile } from '../../utils/python-script.js';
import { focusRing, heldWords, namesHeld, saidBeside } from '../../utils/plain-python.js';
import { isGuest } from '../../utils/guest.js';

/** Copy at size on screen draws the WebGL layers at Scale x the screen's pixel ratio (utils/gl-export.js); the other copies at Scale. */
const ON_SCREEN = Object.freeze({ onScreen: true });

const sizeOf = (gd) => {
    const f = gd && gd._fullLayout;
    return f && f.width > 0 && f.height > 0 ? { width: Math.round(f.width), height: Math.round(f.height) } : null;
};

/**
 * The size of the figure now when it is settled, else null (a stretch or a layout transition is on screen, or nothing is drawn).
 * @param {?HTMLElement} gd
 * @returns {?{width: number, height: number}}
 */
// export-unused-ok: held by the Node test (export-size.test.mjs)
export function settledNow(gd) {
    return gd && !isStretched(gd) && !moving() ? sizeOf(gd) : null;
}

/**
 * The settled size, waiting for the fit that follows a resize (at most about 3 s; then the size drawn).
 * @param {?HTMLElement} gd
 * @returns {Promise<?{width: number, height: number}>}
 */
// export-unused-ok: held by the Node test (export-size.test.mjs)
export async function settledSize(gd) {
    let waited = false;
    for (let i = 0; i < 60 && gd && (isStretched(gd) || moving()); i++) { waited = true; await new Promise((r) => setTimeout(r, 50)); }
    if (waited) await new Promise((r) => setTimeout(r, 80));      // the fit that clears the stretch lays the figure out, a frame later
    return sizeOf(gd);
}

/** `style` with its Width and Height set to `size`: what an export or a copy at the size on screen reads. */
// export-unused-ok: held by the Node test (export-size.test.mjs)
export function atSize(style, size) {
    return size ? { ...style, exportWidth: size.width, exportHeight: size.height } : style;
}

/**
 * Export's actions that start from the plot: "Use the size on screen", Copy (at the size on screen), Copy at export size, and the rows of
 * Copy Python and Save Python (utils/python-script.js; `pythonRows`, none without a plot).
 * @param {Object} o
 * @param {Function} o.el
 * @param {Object} o.ctx - the pop-over's context (copyImage, plot, commit, ids)
 * @param {string|number} o.panelId
 * @param {() => Object} o.config
 * @param {() => Object} o.style - the settings an export reads (exportSettings of the resolved style)
 * @param {(next: Object, field: string, value: number) => Object} o.write - the config with one export field set
 * @param {(field: string) => ?{min?: number, max?: number}} o.limits
 * @param {Function} o.register - registerPlotCopy
 * @param {{title: string, keys: string}} o.hint - the Copy key's words
 * @returns {{copyBtn: ?HTMLElement, copyAtExportBtn: ?HTMLElement, screenRow: HTMLElement, pythonBtns: HTMLElement[], pythonRows: HTMLElement[], paintPython: Function}}
 */
export function exportSizeActions({ el, ctx, panelId, config, style, write, limits, register, hint }) {
    const graph = () => (ctx.plot ? ctx.plot() : null);
    const size = () => (ctx.plot ? settledNow(graph()) : null);
    // Copy starts inside the key press: with the figure settled it needs no wait; while it is not, it waits for it and goes on
    const onScreen = () => {
        const gd = graph();
        if (!gd || !gd._fullLayout) return ctx.copyImage(style());      // not drawn: the panel's own copy says so
        const now = size();
        return now ? ctx.copyImage(atSize(style(), now), ON_SCREEN) : settledSize(gd).then((s) => ctx.copyImage(atSize(style(), s), ON_SCREEN));
    };
    const copyNow = ctx.copyImage ? register(panelId, onScreen) : null;
    const button = (text, id, title, click) => el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-pop-copy-btn', id: ctx.ids && id ? `${id}-${panelId}` : null, title, on: { click } }, text);
    const copyBtn = copyNow ? el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-pop-copy-btn', id: ctx.ids ? `copy-to-clipboard-${panelId}` : null,
        title: hint.title, 'aria-keyshortcuts': hint.keys, on: { click: copyNow } }, 'Copy at size on screen') : null;
    const copyAtExportBtn = copyNow ? button('Copy at export size', 'copy-at-export-size', 'Copy the plot as an image at the Width and Height set below', copyNow.other(() => ctx.copyImage(style()))) : null;
    const clamp = (field, v) => { const l = limits(field) || {}; return Math.min(l.max ?? Infinity, Math.max(l.min ?? 0, v)); };
    const use = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-pop-use-screen-size', id: ctx.ids ? `use-screen-size-${panelId}` : null,
        title: 'Set Width and Height to the size this plot has on screen now. They stay as they are when the plot is resized.',
        on: { click: async () => {
            const s = await settledSize(graph());
            if (!s) return;
            const now = config();
            let next = write(now, 'exportWidth', clamp('exportWidth', s.width));
            next = write(next, 'exportHeight', clamp('exportHeight', s.height));
            if (JSON.stringify(next) !== JSON.stringify(now)) ctx.commit(next, 'export size to the size on screen');
        } } }, 'Use the size on screen');
    const pythonNote = el('div', { class: 'az-pop-help az-pop-python-note', role: 'status' });
    const pythonPair = (plain, labels) => [['copy', ...labels.copy], ['save', ...labels.save]]
        .map(([how, text, title]) => el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-pop-python-btn', title,
            data: plain ? { plainPython: how } : { python: how },
            on: { click: async () => { if (plain) paintPython(); pythonNote.textContent = ''; pythonNote.textContent = await pythonFile(ctx.plot(), how, plain); } } }, text));
    const same = ctx.plot ? pythonPair(false, { copy: ['Copy Python', 'Copy Python code that draws this plot again'], save: ['Save Python', 'Save that code as a .py file'] }) : [];
    // the short file is written for Cell, Gene, Cell-Gene and Cell Count Plots so far, and not for who came by a share link (the server refuses them too)
    const short = ctx.plot && /^(cell|gene)-(plot|gene|count)/.test(panelId) && !isGuest()
        ? pythonPair(true, { copy: ['Copy plain Python', 'Copy a short matplotlib script of this plot'], save: ['Save plain Python', 'Save that script as a .py file'] }) : [];
    const pythonBtns = [...same, ...short];
    const shortWhat = 'Short script with matplotlib, without AnnZarro. It holds the path of your dataset (its name alone where the path is not shown)';
    const shortWords = el('span', {}, `${shortWhat}${heldWords(panelId, ['shown'])}:`);
    // the names the file holds that the picture need not show: asked at each paint, the plot being drawn by then, and before each file
    const paintPython = () => {
        const gd = graph(), held = namesHeld(panelId, config(), !!(gd && focusRing(gd)));
        if (gd) saidBeside.set(gd, held);
        shortWords.textContent = `${shortWhat}${heldWords(panelId, held)}:`;
    };
    const row = (words, buttons) => [el('div', { class: 'az-pop-help az-pop-python-what' }, words), el('div', { class: 'az-pop-buttons az-pop-python' }, buttons)];
    const pythonRows = !same.length ? [] : !short.length ? [el('div', { class: 'az-pop-buttons az-pop-python' }, same), pythonNote]
        : [...row('Same figure, needs AnnZarro:', same), ...row(shortWords, short), pythonNote];
    return { copyBtn, copyAtExportBtn, screenRow: el('div', { class: 'az-pop-buttons az-pop-export-screen' }, use), pythonBtns, pythonRows, paintPython };
}
