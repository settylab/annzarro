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
import { levelRowsOf, mountChooser, tickRows } from './level-chooser.js';

const W = VOCABULARY.plotLevels;

/** What the plot drew of its Color, as the chooser's entries; null when the Color has no list of levels to choose. */
function entriesOf(data, gd) {
    if (!data || data.colorType !== 'categorical' || data.colorRanked || !Array.isArray(data.colorCategories) || !Array.isArray(data.color)) return null;
    const names = data.colorCategories;
    if (names.length < 2 || names.length > GROUP_COLOURS) return null;
    const ids = Array.isArray(data.colorIds) && data.colorIds.length === names.length ? data.colorIds : names.slice();
    const counts = names.map(() => 0);
    const at = new Map(names.map((n, i) => [n, i]));
    for (const v of data.color) { const i = at.get(v); if (i !== undefined) counts[i]++; }
    const swatch = new Map();
    for (const t of (gd && gd.data) || []) {
        if (t && t.meta === 'az-legend' && t.showlegend !== false && t.marker && typeof t.marker.color === 'string') swatch.set(legendKey(t), t.marker.color);
    }
    const colours = ids.map((id) => swatch.get(id) || null);
    return { ids, names, counts, colours: colours.some(Boolean) ? colours : null, order: Array.isArray(data.colorLegendRank) && data.colorLegendRank.length === names.length ? data.colorLegendRank : null };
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

/**
 * @param {Object} o
 * @param {HTMLElement} o.controls - the panel's controls
 * @param {HTMLElement} o.gd - the graph div
 * @param {() => Object} o.panel - the panel's public API (getConfig, getPlotData, setHiddenLevels)
 */
export function ensureLevelsButton({ controls, gd, panel }) {
    const select = controls && controls.querySelector('select.axis-column-select[data-axis="color"]');
    if (!select) return;
    const api = panel();
    const config = api.getConfig();
    const setting = config.color;
    const entries = gd && !gd.__isLarge && setting ? entriesOf(api.getPlotData(), gd) : null;
    let made = select.__levels || null;
    if (!entries) {
        if (made) made.button.hidden = true;
        if (made && made.pop.isOpen()) made.pop.close('api');
        return;
    }
    const grouping = setting.type === cellGroupType();
    if (!made) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-sm btn-link az-levels-btn';
        button.dataset.axis = 'color';
        const state = { search: '' };
        made = { button, state, pop: null, redraw: null };
        made.pop = createPopover({
            anchor: button, name: 'plot-levels', wide: false, title: '',
            render: (body) => {
                const title = body.parentElement && body.parentElement.querySelector('.az-popover-title');
                const now = () => select.__levels;
                if (title) title.textContent = now().title;
                state.search = '';
                made.redraw = mountChooser(body, {
                    state,
                    rows: () => levelRowsOf(now().entries, hiddenOf(select.__levels.api().getConfig().color)),
                    tick: (ids, on) => {
                        const api2 = now().api();
                        const list = tickRows(hiddenOf(api2.getConfig().color), ids, on);
                        if (!api2.setHiddenLevels('color', list)) return;
                        showLevels(now().gd, new Set(list));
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
        const hidden = m.entries.ids.filter((id) => hiddenOf(m.api().getConfig().color).includes(id)).length;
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
}
