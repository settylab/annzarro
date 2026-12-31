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
import { finishFigure, encodeImage, transparentApplies, themeBackground, copyObjects, copyLayout } from './plot-export.js';
import { opaquePaper, transparentLayout, hasScene } from './export-background.js';

/** The staged graph cannot be read as it is; `message` says why. */
export class StageGuard extends Error {}

const LEGEND = /^legend\d*$/;

/**
 * The legends as a static graph draws them. Plotly gives a legend's toggle rectangles their pointer cursor and events when it creates them
 * (and not under `staticPlot`), and draws on the elements that exist, so the legend groups the live page made are taken out before the
 * figure is drawn again, and Plotly makes them anew under the static context. Each is put back where it stood among its siblings: a FULL
 * copy draws the legends before the titles, and the image's elements keep that order. For the second file of a figure Plotly finds nothing
 * changed and makes no legend: the groups taken out are the first file's then, and go back themselves.
 * @param {HTMLElement} gd
 * @returns {() => void} puts the new groups in the places the old ones had
 */
function takeLegends(gd) {
    const layer = gd._fullLayout && gd._fullLayout._infolayer;
    if (!layer) return () => {};
    const isLegend = (n) => n && n.nodeName === 'g' && LEGEND.test(n.getAttribute('class') || '');
    const groups = () => Array.from(layer.node().childNodes).filter(isLegend);
    const after = (node) => { let n = node.nextSibling; while (isLegend(n)) n = n.nextSibling; return n; };      // the first sibling that is not a legend
    const stood = groups().map((node) => ({ node, next: after(node), parent: node.parentNode, name: node.getAttribute('class') }));
    groups().forEach((node) => node.remove());
    return () => {
        const full = gd._fullLayout, made = new Set(groups().map((node) => node.getAttribute('class')));
        for (const { node, name } of stood) if (!made.has(name) && full.showlegend && full[name]) layer.node().appendChild(node);
        for (const node of groups()) {
            const at = stood.find((s) => s.name === node.getAttribute('class'));
            if (at && at.next && at.next.parentNode === at.parent) at.parent.insertBefore(node, at.next);
        }
    };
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
    // the figure a FULL export draws for its copy, put on the staged graph: the panel's first draw at this size (gd.__azExportFigure), with
    // the export's background, under the context its copy is drawn with (utils/plot-export.js fullImage): no interaction layers, no page
    // background. The traces' arrays are the same ones, so Plotly finds nothing to calculate or upload again. The graph's own context is
    // put back after.
    const figure = typeof gd.__azExportFigure === 'function' ? gd.__azExportFigure({ width, height })
        : { data: (gd.data || []).map(copyObjects), layout: copyLayout(gd.layout) };
    const layout = { ...(clear ? transparentLayout(figure.layout) : opaquePaper(figure.layout, themeBackground())), width, height };
    const context = gd._context;
    const own = { staticPlot: context.staticPlot, _exportedPlot: context._exportedPlot, setBackground: context.setBackground };
    Object.assign(context, { staticPlot: true, _exportedPlot: true, setBackground: false });
    try {
        // the page's own placing of the legends after each draw would race the export's (settleExportFigure places them to their fixed
        // points, as the copy of a FULL export does); the staged plot is closed after its files, so nothing is lost by it
        if (typeof gd.removeAllListeners === 'function') gd.removeAllListeners('plotly_afterplot');
        const putBack = takeLegends(gd);
        // silent-gap-ok: export copy; the figure is the panel's export figure and already carries the coverage notice
        await Plotly.react(gd, figure.data, layout);
        putBack();
        if (settle) await settle();
        if (gd._fullLayout.width !== width || gd._fullLayout.height !== height) throw new StageGuard('the plot changed size while it was settled');
        await settleExportFigure(gd, gd);
        const made = await finishFigure(gd, { format, scale, keep: true });
        return encodeImage(made, { format, scale, clear });
    } finally {
        Object.assign(context, own);
    }
}
