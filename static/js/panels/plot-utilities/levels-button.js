/**
 * The Choose groups / Choose levels button of a Cell Plot's Color row (grouping-top-level-082.md 3.2): after the row's item select,
 * on a categorical source with two to 64 entries, in a regular plot. It opens the list of level-chooser.js, whose ticks are the
 * row's stored `hiddenLevels`, as the legend's clicks are (legend-levels.js).
 *
 * `ensureLevelsButton` is called after every draw: it makes the button once, shows or hides it for what the plot drew, and keeps
 * its pop-over's anchor.
 */
import { createPopover } from '../../ui/popover.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { legendKey } from '../../utils/legend-entries.js';
import { hiddenOf } from '../../utils/hidden-levels.js';
import { GROUP_COLOURS } from '../../utils/categories.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { showLevels } from './legend-levels.js';
import { restateLevelsGap } from '../../utils/panel-surface.js';
import { levelRowsOf, mountChooser, tickRows } from './level-chooser.js';

const W = VOCABULARY.plotLevels;

/** What the plot drew of its Color, as the chooser's entries; null when the Color has no list of levels to choose. */
function entriesOf(data, gd) {
    if (!data || data.colorType !== 'categorical' || data.colorRanked || !Array.isArray(data.colorCategories) || !Array.isArray(data.color)) return null;
    const names = data.colorCategories;
    if (names.length < 2 || names.length > GROUP_COLOURS) return null;
    const allIds = Array.isArray(data.colorIds) && data.colorIds.length === names.length ? data.colorIds : names.slice();
    // a group that is off in the grouping is no entry of this plot: it is listed apart
    const off = Array.isArray(data.colorOffGroups) ? data.colorOffGroups : [];
    const offIds = new Set(off.map((g) => g.id));
    const keep = allIds.map((id, i) => i).filter((i) => !offIds.has(allIds[i]));
    if (keep.length < 2) return null;
    const ids = keep.map((i) => allIds[i]);
    const counts = names.map(() => 0);
    const at = new Map(names.map((n, i) => [n, i]));
    for (const v of data.color) { const i = at.get(v); if (i !== undefined) counts[i]++; }
    const swatch = new Map();
    for (const t of (gd && gd.data) || []) {
        if (t && t.meta === 'az-legend' && t.showlegend !== false && t.marker && typeof t.marker.color === 'string') swatch.set(legendKey(t), t.marker.color);
    }
    const colours = ids.map((id) => swatch.get(id) || null);
    const rank = Array.isArray(data.colorLegendRank) && data.colorLegendRank.length === names.length ? data.colorLegendRank : null;
    return { ids, names: keep.map((i) => names[i]), counts: keep.map((i) => counts[i]), off, colours: colours.some(Boolean) ? colours : null,
        order: rank ? keep.map((i) => rank[i]) : null };
}

/**
 * The entries of a large plot, read off its figure: the legend's entries (ids, names, colors, place) and the points of their
 * chunk traces. A large plot holds no per-cell labels, so the cells are counted from what is drawn.
 */
function entriesOfLarge(gd) {
    const proxies = (gd.data || []).filter((t) => t && t.meta === 'az-legend' && t.showlegend !== false && t.name !== 'Focused Cell');
    if (proxies.length < 2 || proxies.length > GROUP_COLOURS) return null;
    const ids = proxies.map(legendKey);
    if (new Set(ids).size !== ids.length) return null;
    const count = new Map(ids.map((id) => [id, 0]));
    for (const t of gd.data) if (t && t.meta === 'az-points' && count.has(legendKey(t))) count.set(legendKey(t), count.get(legendKey(t)) + ((t.x && t.x.length) || 0));
    return { ids, names: proxies.map((t) => t.name), counts: ids.map((id) => count.get(id)),
        colours: proxies.map((t) => (t.marker && typeof t.marker.color === 'string' ? t.marker.color : null)),
        order: proxies.map((t, i) => (Number.isFinite(t.legendrank) ? t.legendrank : i)) };
}

/** Open the grouping `id` beside the plot: its panel reopened when closed, else brought forward. */
function openGrouping(id) {
    const pm = window.PanelManager;
    if (!pm) return;
    const panel = typeof pm.getPanel === 'function' ? pm.getPanel(id) : null;
    if (panel) {
        const el = document.querySelector(`[data-tile-id="${id}"]`);
        if (el && el.scrollIntoView) el.scrollIntoView({ block: 'nearest' });
    } else if (typeof pm.reopenClosedPanel === 'function') pm.reopenClosedPanel(id, {});
}

/** The entries of an axis row: its series' categories, in the grouping's order, with the cells each has (all of them: the row's hidden ones are listed ticked off). */
function entriesOfAxis(series) {
    if (!series || series.type !== 'categorical' || !Array.isArray(series.categories) || !Array.isArray(series.values)) return null;
    const names = series.categories;
    if (names.length < 2 || names.length > GROUP_COLOURS) return null;
    const ids = Array.isArray(series.ids) && series.ids.length === names.length ? series.ids : names.map(String);
    const counts = names.map(() => 0);
    const at = new Map(names.map((n, i) => [String(n), i]));
    for (const v of series.values) { const i = v === null || v === undefined ? undefined : at.get(String(v)); if (i !== undefined) counts[i]++; }
    return { ids, names: names.map(String), counts, colours: null, order: Array.isArray(series.legendRank) && series.legendRank.length === names.length ? series.legendRank : null };
}

/**
 * @param {Object} o
 * @param {HTMLElement} o.controls - the panel's controls
 * @param {HTMLElement} o.gd - the graph div
 * @param {() => Object} o.panel - the panel's public API (getConfig, getPlotData, setHiddenLevels, refreshPlot)
 */
export function ensureLevelsButton({ controls, gd, panel }) {
    for (const role of ['color', 'x', 'y', 'z']) ensureRoleButton({ controls, gd, panel, role });
}

function ensureRoleButton({ controls, gd, panel, role }) {
    const select = controls && controls.querySelector(`select.axis-column-select[data-axis="${role}"]`);
    if (!select) return;
    const api = panel();
    const config = api.getConfig();
    const setting = config[role];
    const color = role === 'color';
    let entries = null;
    if (gd && setting && setting.type && setting.type !== 'none') {
        if (color) entries = gd.__isLarge ? entriesOfLarge(gd) : entriesOf(api.getPlotData(), gd);
        else if (!gd.__isLarge) entries = entriesOfAxis((api.getPlotData() || {})[role]);
    }
    let made = select.__levels || null;
    if (color && gd) {
        // the strip says how many cells the unticked Color levels leave undrawn, now and after every legend click or tick
        const restate = () => {
            const e = select.__levels && select.__levels.entries;
            const hidden = new Set(hiddenOf(panel().getConfig().color));
            const count = e ? e.ids.reduce((n, id, i) => n + (hidden.has(id) ? (e.counts[i] || 0) : 0), 0) : 0;
            restateLevelsGap(gd, count > 0 ? { count, detail: W.colorNotDrawn(e.title || '') } : null);
        };
        gd.__azLevelsChanged = restate;
    }
    if (!entries) {
        if (color && gd) restateLevelsGap(gd, null);
        if (made) made.button.hidden = true;
        if (made && made.pop.isOpen()) made.pop.close('api');
        return;
    }
    const grouping = setting.type === cellGroupType();
    // what a tick does: the Color row restyles its entries (greyed in the legend), an axis row draws again without the level's cells
    const apply = (m, list) => {
        if (color) showLevels(m.gd, new Set(list));
        else Promise.resolve(m.api().refreshPlot()).catch(() => {});
    };
    if (!made) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-sm btn-link az-levels-btn';
        button.dataset.axis = role;
        const state = { search: '' };
        made = { button, state, pop: null, redraw: null };
        made.pop = createPopover({
            anchor: button, name: 'plot-levels', wide: false, title: '',
            render: (body) => {
                const now = () => select.__levels;
                const title = body.parentElement && body.parentElement.querySelector('.az-popover-title');
                if (title) title.textContent = now().title;
                state.search = '';
                made.redraw = mountChooser(body, {
                    state,
                    rows: () => levelRowsOf(now().entries, hiddenOf(now().api().getConfig()[role])),
                    tick: (ids, on) => {
                        const m = now();
                        const list = tickRows(hiddenOf(m.api().getConfig()[role]), ids, on);
                        if (!m.api().setHiddenLevels(role, list)) return;
                        apply(m, list);
                        if (color && m.gd.__azLevelsChanged) m.gd.__azLevelsChanged();
                        made.redraw();
                        paint();
                    },
                    grouping: now().grouping ? { title: now().groupTitle, run: () => openGrouping(now().groupKey) } : null
                });
                return () => { made.redraw = null; };
            }
        });
        select.__levels = made;
    }
    const paint = () => {
        const m = select.__levels;
        const hidden = m.entries.ids.filter((id) => hiddenOf(m.api().getConfig()[role]).includes(id)).length;
        m.button.textContent = (m.grouping ? W.chooseGroups : W.chooseLevels) + (hidden ? ` (${W.hiddenCount(hidden)})` : '') + ' ▾';
    };
    made.api = panel;
    made.gd = gd;
    made.entries = entries;
    made.grouping = grouping;
    made.groupKey = setting.key;
    made.groupTitle = setting.label || '';
    made.title = (grouping ? W.titleGroups : W.titleLevels)(setting.label || setting.key || '');
    made.button.hidden = false;
    paint();
    // after the item select, and its member and aggregation button when it has them
    const anchor = select.__agg ? select.__agg.button : (select.__member || select);
    if (made.button.previousElementSibling !== anchor) anchor.after(made.button);
    if (made.redraw) made.redraw();
    if (color && gd.__azLevelsChanged) { made.entries.title = setting.label || ''; gd.__azLevelsChanged(); }
}
