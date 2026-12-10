/**
 * The image of a plot that was drawn once, at its export size, on the page (the headless export's staged graph): the same graph a FULL
 * export draws off screen as its copy, settled and finished by the same code (utils/export-figure.js settleExportFigure, utils/plot-export.js
 * finishFigure and encodeImage), so what differs is only where the graph lives.
 *
 * A graph that is not exactly W x H, or that is not the plain 2D kind this path serves, is not read here: the caller exports it by FULL
 * and says so (`StageGuard`).
 */
import { settleGesturePreview } from './panel-surface.js';
import { fontsReady } from './fonts.js';
import { settleExportFigure } from './export-figure.js';
import { finishFigure, encodeImage, transparentApplies, themeBackground } from './plot-export.js';
import { opaquePaper, transparentLayout, hasScene } from './export-background.js';

/** The staged graph cannot be read as it is; `message` says why. */
export class StageGuard extends Error {}

// The two Plotly.relayout calls of this module (the export's background, and the legends redrawn under the static context) are the
// plotly_mutation ceiling of 2 in annzarro/tests/static/frontend_ratchets.json: the staged plot's export size and background are set on
// the graph itself, and no exported relayout helper exists to route them through.
const BG_KEYS = ['paper_bgcolor', 'plot_bgcolor'];
const LEGEND = /^legend\d*$/;

/** The graph's own background colours, kept the first time so each format starts from them. */
function baseBackground(gd) {
    if (!gd.__azStageBase) {
        const own = {};
        for (const key of BG_KEYS) own[key] = gd.layout[key];
        for (const [key, value] of Object.entries(gd.layout)) if (LEGEND.test(key) && value) own[key] = { bgcolor: value.bgcolor };
        gd.__azStageBase = own;
    }
    return gd.__azStageBase;
}

/** Give the graph the background its image has: transparent, or the opaque paper a transparent one is replaced by. */
async function setBackground(gd, clear) {
    const base = baseBackground(gd);
    const from = { ...gd.layout };
    for (const [key, value] of Object.entries(base)) from[key] = LEGEND.test(key) ? { ...gd.layout[key], ...value } : value;
    const want = clear ? transparentLayout(from) : opaquePaper(from, themeBackground());
    const update = {};
    for (const key of BG_KEYS) if (want[key] !== gd.layout[key]) update[key] = want[key];
    for (const key of Object.keys(base)) {
        if (LEGEND.test(key) && want[key] && want[key].bgcolor !== (gd.layout[key] || {}).bgcolor) update[`${key}.bgcolor`] = want[key].bgcolor;
    }
    if (Object.keys(update).length) await Plotly.relayout(gd, update);
}

/**
 * The legends as a static graph draws them. Plotly gives a legend's toggle rectangles their pointer cursor and events when it creates them
 * (and not under `staticPlot`), and draws on the elements that exist, so a legend made for the live page is taken out and drawn again
 * under the static context. The draw is a relayout of the legend's own position: no recalculation of the traces, no upload.
 */
async function remakeLegends(gd) {
    const layer = gd._fullLayout._infolayer;
    const names = Object.keys(gd.layout).filter(k => LEGEND.test(k) && gd.layout[k] && gd._fullLayout[k]);
    if (!layer || !names.length) return;
    // where each legend stood among its siblings: a FULL copy draws them before the titles, and the image's elements keep that order
    const groups = () => Array.from(layer.node().childNodes).filter(n => n.nodeName === 'g' && LEGEND.test(n.getAttribute('class') || ''));
    const isLegend = n => n && n.nodeName === 'g' && LEGEND.test(n.getAttribute('class') || '');
    const after = node => { let n = node.nextSibling; while (isLegend(n)) n = n.nextSibling; return n; };      // the first sibling that is not a legend
    const stood = groups().map(node => ({ next: after(node), parent: node.parentNode, name: node.getAttribute('class') }));
    groups().forEach(node => node.remove());
    const update = {};
    for (const name of names) update[`${name}.x`] = gd._fullLayout[name].x;
    await Plotly.relayout(gd, update);
    const made = groups();
    for (const node of made) {
        const at = stood.find(s => s.name === node.getAttribute('class'));
        if (at && at.next && at.next.parentNode === at.parent) at.parent.insertBefore(node, at.next);
    }
}

/**
 * @param {HTMLElement} gd - the staged plot, drawn at `width` x `height`
 * @param {{format: string, width: number, height: number, scale: number, transparent?: boolean, settle?: Function}} opts
 *   `settle`: awaited after the background and the coverage notice have changed the graph, before it is read (the page's own `settled`)
 * @returns {Promise<string>} SVG text or the data URL of the bitmap
 * @throws {StageGuard} the graph is not W x H, is a 3D scene, or is still a gesture preview
 */
export async function stagedImage(gd, { format = 'png', width, height, scale = 1, transparent = false, settle = null } = {}) {
    const full = gd && gd._fullLayout;
    if (!full) throw new StageGuard('the plot is not drawn');
    if (hasScene(gd.layout)) throw new StageGuard('a 3D scene is not read from a single drawing');
    if (full.width !== width || full.height !== height) throw new StageGuard(`the plot is ${full.width} x ${full.height}, not ${width} x ${height}`);
    settleGesturePreview(gd);
    if (gd.__azLod && (gd.__azLod.state === 'preview' || gd.__azLod.state === 'stale')) throw new StageGuard('the plot is not drawn in full yet');
    const clear = transparentApplies(gd, format, transparent);
    await fontsReady();
    await setBackground(gd, clear);
    if (settle) await settle();
    if (full.width !== width || full.height !== height) throw new StageGuard('the plot changed size while it was settled');
    // the copy of a FULL export is drawn with these (utils/plot-export.js fullImage): no interaction layers, no page background. The legend
    // and the rest are drawn again under them by the settling and the redraw below, and the graph's own context is put back after
    const context = gd._context;
    const own = { staticPlot: context.staticPlot, _exportedPlot: context._exportedPlot, setBackground: context.setBackground };
    Object.assign(context, { staticPlot: true, _exportedPlot: true, setBackground: false });
    try {
        await remakeLegends(gd);
        await settleExportFigure(gd, gd);
        const made = await finishFigure(gd, { format, scale, keep: true });
        return encodeImage(made, { format, scale, clear });
    } finally {
        Object.assign(context, own);
    }
}
