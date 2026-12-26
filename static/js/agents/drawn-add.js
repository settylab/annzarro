/**
 * "Add to view" of a drawn plot (agents/drawn-section.js): the plot opens where a new panel would, under a fresh id, as one step of the view
 * history; the panels of the drawn set it reads come with it, closed. An Undo to a view that does not know them takes them off the page
 * altogether: left closed in Current panels, which is what a step does with any other panel, they would look like something the user made.
 * Redo builds them again from their entry.
 */
import { plotEntries } from './draw-pick.js';
import { isOfOpen } from './open-dataset.js';
import { proposalHost } from '../app/proposal-host.js';
import { onUndecidedPreview, stepUnderWay, viewSettled } from '../app/preview-entry.js';
import { PanelManager } from '../panel-manager.js';
import { decodeViewPayload, parseDeepLinkLocation } from '../utils/deeplink.js';
import { usersOf } from '../utils/panel-references.js';
import { quoted } from './dom.js';

const added = new Set();      // the ids of the panels added on this page, a plot before what it reads
const drawnFrom = new Map();  // the id of an added plot -> the drawing it came from
let watching = false;

/** The ids of the panels, open and closed, that the view in the address holds. */
async function panelsOfEntry() {
    const link = parseDeepLinkLocation(window.location);
    const view = link && link.payload ? await decodeViewPayload(link.payload) : null;
    return new Set(Object.keys((view && view.layout && view.layout.panelConfigs) || {}));
}

/** Those of `ids` that no panel outside them reads: a plot of the user's that is filtered by a table that came along keeps it. */
function unread(ids) {
    const going = new Set(ids);
    let before;
    do {
        before = going.size;
        for (const id of [...going]) if (usersOf(id).some((user) => !going.has(user.panelId))) going.delete(id);
    } while (going.size < before);
    return [...going];
}

async function stepped(detail) {
    if (!detail || !('said' in detail) || detail.failed || !added.size) return;      // `said`: a step has landed
    const address = window.location.href;
    try {
        const known = await panelsOfEntry();
        if (stepUnderWay() || window.location.href !== address) return;              // the next step asks again
        proposalHost().removeClosed(unread([...added].filter((id) => !known.has(id))));
    } catch { /* an address that cannot be read says nothing about the plot: it stays */ }
}

/** Why the plot cannot be added now, or null: a preview's Discard would take it away. */
export function notNow() {
    if (onUndecidedPreview()) return 'Keep or discard the proposal first, then add the plot.';
    if (!viewSettled()) return 'Your view is changing. Try again in a moment.';
    return null;
}

/** `{panel id: drawing id}` of the plots added on this page, since it was loaded. */
export const addedFrom = () => Object.fromEntries(drawnFrom);

/** Whether the drawing was made from the dataset on screen, as the server's last answer says. */
export const ofThisDataset = (drawn) => isOfOpen(drawn, proposalHost().dataset());

/** How long a plot added with its zoom is waited for before it is looked at (chosen). */
const DRAWN_WAIT_MS = 15000;

/**
 * The titles, quoted, of the open plots of `document` whose saved 2D zoom shows no point of the dataset on screen: the plots are looked at once
 * drawn. A plot that cannot be read says nothing.
 */
export async function emptyAtZoom(document, idOf = (id) => id) {
    const zoomed = Object.entries((document.view && document.view.layout && document.view.layout.panelConfigs) || {}).filter(([, c]) => c.viewport2D).map(([id, c]) => [idOf(id), c.title]);
    if (!zoomed.length) return [];
    const headless = globalThis.annzarroHeadless;
    try { if (headless && headless.settled) await headless.settled(zoomed.map(([id]) => id), { timeoutMs: DRAWN_WAIT_MS }); } catch { /* read as it stands */ }
    return zoomed.filter(([id]) => nothingInSight(globalThis.document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"] .js-plotly-plot`))).map(([id, title]) => quoted(title || id, 60));
}

/** Whether a drawn 2D plot has points and none of them within its axes. */
function nothingInSight(plot) {
    const axes = plot && plot._fullLayout && [plot._fullLayout.xaxis, plot._fullLayout.yaxis];
    if (!axes || !axes.every((axis) => axis && axis.type === 'linear' && Array.isArray(axis.range))) return false;
    const [[x0, x1], [y0, y1]] = axes.map((axis) => [Math.min(...axis.range), Math.max(...axis.range)]);
    const points = (plot.data || []).filter((t) => t.x && t.y && t.x.length && typeof t.x[0] === 'number' && t.visible !== false);
    return points.length > 0 && !points.some((t) => { for (let i = 0; i < t.x.length; i++) if (t.x[i] >= x0 && t.x[i] <= x1 && t.y[i] >= y0 && t.y[i] <= y1) return true; return false; });
}

/** Open the drawn plot `panel` of the panel set `document`, which the drawing `drawing` (its id) holds; returns the panel's id. Throws where it did not open, and leaves nothing of it on the page. */
export function addPlot(document, panel, drawing) {
    const entries = plotEntries(document, panel);
    const ids = entries.map((entry) => entry.id);
    try {
        if (!ids.length || PanelManager.restoreClosedPanels(entries).length !== ids.length || !PanelManager.reopenClosedPanel(ids[0])) throw new Error('the plot did not open');
    } catch (error) {
        for (const id of ids) PanelManager.deletePanel(id);
        throw error;
    }
    for (const id of ids) added.add(id);
    drawnFrom.set(ids[0], drawing);
    if (!watching) { watching = true; proposalHost().onStep(stepped); }
    return ids[0];
}
