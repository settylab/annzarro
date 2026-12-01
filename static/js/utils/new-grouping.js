/**
 * "New grouping…" from a plot (0.8.2, grouping-top-level T2): the empty Cell Grouping the entry makes beside a plot, and what
 * the plot does around it, the same in the Cell Plot, the Count Plot and the Cell-Gene Plot.
 *
 *  - `makeEmptyGrouping(plotId)` opens the panel beside the plot, remembers what it was made as, and moves focus to its Add factor
 *    (an empty grouping groups nothing, and the next step can only be taken there).
 *  - `announceMade(plotId, undo)` puts one line in the plot's strip (`role="status"`): "Made an empty Cell Grouping. Add a factor to it to see
 *    groups here." with Undo.
 *  - `settleMade(plotId, config)` is what an Undo of the plot calls with the config it went back to: a grouping the config no longer names
 *    is closed if nothing was changed in it, else it stays and the strip says so. A grouping the user edited is never closed by a plot's Undo.
 */
import { VOCABULARY } from './vocabulary.js';

const G = VOCABULARY.aggregation.groupingEntry;
const GROUPING_PANEL = 'cell-grouping';
const SAID_FOR_MS = 12000;

const _made = new Map();        // plot id -> [{panelId, first, said}]
const manager = () => globalThis.PanelManager || null;

/** What a grouping panel is, for telling whether anything was changed in it: its title and its recipe. */
function stateOf(panel) {
    return JSON.stringify({ title: typeof panel.getTitle === 'function' ? panel.getTitle() : '', recipe: typeof panel.getRecipe === 'function' ? panel.getRecipe() : null });
}

/**
 * Open an empty Cell Grouping beside the plot and focus its Add factor.
 * @param {string} plotId
 * @returns {object|null} the panel, or null when none could be made
 */
export function makeEmptyGrouping(plotId) {
    const pm = manager();
    const panel = pm ? pm.createPanelNextTo(GROUPING_PANEL, plotId) : null;
    if (!panel) return null;
    if (!_made.has(plotId)) _made.set(plotId, []);
    _made.get(plotId).push({ panelId: panel.getId(), first: stateOf(panel), said: false });
    if (typeof panel.focusAddFactor === 'function') panel.focusAddFactor();
    return panel;
}

/** The plot's strip: below its controls, else at the top of its tile. */
function stripHost(plotId) {
    const tile = typeof document !== 'undefined' ? document.querySelector(`.tile[data-tile-id="${CSS.escape(plotId)}"]`) : null;
    return tile;
}

function putStrip(plotId, text, onUndo) {
    const tile = stripHost(plotId);
    if (!tile) return null;
    for (const old of tile.querySelectorAll('.az-made-strip')) old.remove();
    const line = document.createElement('div');
    line.className = 'az-made-strip';
    line.setAttribute('role', 'status');
    line.dataset.madeFor = plotId;
    const span = document.createElement('span');
    span.className = 'az-made-strip__text';
    span.textContent = text;
    line.appendChild(span);
    if (onUndo) {
        line.appendChild(document.createTextNode(' '));
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-sm btn-link az-made-strip__undo';
        button.textContent = G.undo;
        button.addEventListener('click', () => { line.remove(); onUndo(); });
        line.appendChild(button);
    }
    const controls = tile.querySelector('[data-panel-controls]');
    if (controls && controls.parentNode) controls.after(line); else tile.prepend(line);
    setTimeout(() => line.remove(), SAID_FOR_MS);
    return line;
}

/**
 * Say once that the plot made an empty grouping. `undo` is the plot's own Undo, which takes the row back and (through `settleMade`)
 * closes the grouping while it is untouched.
 * @returns {boolean} whether something was said
 */
export function announceMade(plotId, undo) {
    const rec = (_made.get(plotId) || []).filter((r) => !r.said).pop();
    if (!rec) return false;
    rec.said = true;
    return !!putStrip(plotId, G.made, undo);
}

/**
 * The plot went back to `config` by an Undo: close the groupings it made that `config` no longer names, if nothing was changed in
 * them; one that was edited stays, and the strip says so.
 * @returns {{closed: string[], stays: string[]}} the titles
 */
export function settleMade(plotId, config) {
    const out = { closed: [], stays: [] };
    const pm = manager();
    const records = _made.get(plotId);
    if (!pm || !records || !records.length) return out;
    const text = JSON.stringify(config || {});
    for (const rec of records.splice(0)) {
        if (text.includes(`"${rec.panelId}"`)) { records.push(rec); continue; }       // still named: the step that made it stands
        const panel = pm.getPanel(rec.panelId);
        if (!panel) continue;
        const title = typeof panel.getTitle === 'function' ? panel.getTitle() : rec.panelId;
        if (stateOf(panel) === rec.first) { pm.closePanel(rec.panelId); out.closed.push(title); } else out.stays.push(title);
    }
    for (const title of out.stays) putStrip(plotId, G.stays(title), null);
    return out;
}
