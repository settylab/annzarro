/**
 * The legend of a Cell Plot coloured by a categorical source, as one view of the stored list of hidden levels
 * (utils/hidden-levels.js; grouping-top-level-082.md 4.5). A click on an entry toggles its id in the Color row's `hiddenLevels`, a
 * double click shows only that entry or all again; the entries' traces are restyled `visible` at once, and the list is the plot's
 * own state: it survives a rename, a reorder, a reload and a link. Plotly's own toggling is cancelled (the handlers return
 * false), so there is one state and not two.
 *
 * Traces that are no level of the source (the focused cell, the cells a table filter greys) have no entry here and keep
 * Plotly's behaviour.
 */
import { legendKey } from '../../utils/legend-entries.js';
import { isMoreLine } from '../../utils/legend-shorten.js';
import { hiddenOf, ownIds, toggledLevel, isolatedLevel } from '../../utils/hidden-levels.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { restateLevelsGap } from '../../utils/panel-surface.js';
import { setGlVisible } from '../../utils/gl-scene.js';

const PROXY = 'az-legend';
const POINTS = 'az-points';

const panelOf = (id) => (window.PanelManager && typeof window.PanelManager.getPanel === 'function' ? window.PanelManager.getPanel(id) : null);

/** The ids of the entries of the legend of `gd`, in the order drawn. */
function levelEntries(gd) {
    const seen = new Set();
    // every entry, the ones the legend does not list (Entries, at most) too: a double click isolates against all of them; the "+ k more" line is none
    for (const t of (gd && gd.data) || []) if (t && t.meta === PROXY && t.azMore !== true) seen.add(legendKey(t));
    return [...seen];
}

/** The ids `color` hides, in the ids of the entries of `gd`. */
const hiddenIn = (gd, color) => ownIds(hiddenOf(color), gd && gd.data);

/** Restyle `visible` of every level trace of `gd` to what `hidden` says (in the regl scene where it can: utils/gl-scene.js). */
function showLevels(gd, hidden) {
    const at = []; const visible = [];
    gd.data.forEach((t, i) => {
        if (!t || (t.meta !== PROXY && t.meta !== POINTS) || t.visible === false || t.azMore) return;
        at.push(i);
        visible.push(hidden.has(legendKey(t)) ? 'legendonly' : true);
    });
    if (at.length && !setGlVisible(gd, at, visible)) Plotly.restyle(gd, { visible }, at);
}

/** The levels row `role` of panel `id` hides, or null when it has no list (not a categorical source of levels). */
function setting(panel) {
    const config = panel && typeof panel.getConfig === 'function' ? panel.getConfig() : null;
    const color = config && config.color;
    return color && color.type && color.type !== 'none' ? color : null;
}

/**
 * How many cells the hidden legend entries leave undrawn: the points of their traces, regular plot and large plot alike. A cell that
 * another filter already took out of the figure (Hide NaN, a table filter that removes cells, a group turned off) is in no trace, so it
 * is not counted again, and the reasons add up exactly to total minus drawn. A cell a table filter greys is in the grey trace, not the entry's.
 */
function hiddenCells(gd, hidden) {
    let n = 0;
    for (const t of gd.data || []) if (t && t.meta === POINTS && hidden.has(legendKey(t))) n += (t.x && t.x.length) || 0;
    return n;
}

/**
 * The status bar says how many cells the hidden legend entries leave undrawn (reason `levels`): the list is stored, so a plot
 * opened from a link draws fewer points and the count says so. Asked at every paint of the strip (utils/panel-surface.js), so it
 * follows a change of the Color row too.
 */
function levelsGapOf(gd, panelId) {
    return () => {
        const panel = panelOf(panelId);
        const color = panel && setting(panel);
        const hidden = new Set(color ? hiddenIn(gd, color) : []);
        const count = hidden.size ? hiddenCells(gd, hidden) : 0;
        return count > 0 ? { count, detail: VOCABULARY.legendHide.notDrawn(color.label || '') } : null;
    };
}

function write(gd, panel, list) {
    if (typeof panel.setHiddenLevels !== 'function' || !panel.setHiddenLevels('color', list)) return false;
    showLevels(gd, new Set(list));
    restateLevelsGap(gd);
    return true;
}

const _listeners = new WeakMap();

/**
 * Make the legend of `gd` a view of the Color row's hidden levels. Safe to call after every draw: what was attached is replaced.
 * @param {HTMLElement} gd - the plot's graph div
 * @param {string} panelId
 */
export function watchLegendLevels(gd, panelId) {
    if (!gd || typeof gd.on !== 'function') return;
    const old = _listeners.get(gd);
    if (old && typeof gd.removeListener === 'function') {
        gd.removeListener('plotly_legendclick', old.click);
        gd.removeListener('plotly_legenddoubleclick', old.dbl);
    }
    const level = (e) => {
        const clicked = gd.data && gd.data[e.curveNumber];
        const panel = panelOf(panelId);
        return clicked && clicked.meta === PROXY && clicked.azMore !== true && panel && setting(panel) ? { clicked, panel } : null;
    };
    // the "+ k more" line is no level: a click on it does nothing, and Plotly's toggle is cancelled
    // Plotly waits `doubleClickDelay` after a click for a second one before it acts (a double click is not a click and then another
    // click); the toggle waits the same, and a double click in that time cancels it
    let pending = null;
    const delay = () => (gd._context && Number.isFinite(gd._context.doubleClickDelay) ? gd._context.doubleClickDelay : 300);
    const fns = {
        click: (e) => {
            if (isMoreLine(gd, e)) return false;
            const got = level(e);
            if (!got) return true;
            const key = legendKey(got.clicked);
            clearTimeout(pending);
            pending = setTimeout(() => {
                pending = null;
                const panel = panelOf(panelId);
                if (panel && setting(panel)) write(gd, panel, toggledLevel(hiddenIn(gd, setting(panel)), key));
            }, delay());
            return false;
        },
        dbl: (e) => {
            if (isMoreLine(gd, e)) return false;
            const got = level(e);
            if (!got) return true;
            clearTimeout(pending);
            pending = null;
            const list = isolatedLevel(hiddenIn(gd, setting(got.panel)), levelEntries(gd), legendKey(got.clicked));
            return write(gd, got.panel, list) ? false : true;
        }
    };
    _listeners.set(gd, fns);
    restateLevelsGap(gd, levelsGapOf(gd, panelId));
    gd.on('plotly_legendclick', fns.click);
    gd.on('plotly_legenddoubleclick', fns.dbl);
}
