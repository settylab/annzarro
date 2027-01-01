/**
 * What a plot drew of a grouping's look (names, colors, legend order, groups that are off), and the least Plotly call that
 * brings the figure to the look the grouping has now (grouping-top-level-082.md 4.3). A grouping's look changes with no
 * request: nothing in the codes moves, so no point is made again.
 *
 * Every group has one id (its key), which the point trace and the legend proxy of the group carry as `azKey` and
 * `legendgroup`; a name is only a label. `lookDiff` says what moved; `applyGroupingLook` restyles those traces and says
 * `false` when the figure cannot be brought there from where it is (the caller then draws it again, as it always did): the
 * in-place path is an optimization with a safe fallback, never a second way to draw.
 *
 * Pure but for `Plotly`, which the caller gives.
 */
import { opaqueColour } from '../../utils/opaque-colour.js';
import { plotlyText } from '../../utils/escape-html.js';
import { GROUP_COLOURS } from '../../utils/categories.js';
import { setGlColors } from '../../utils/gl-scene.js';
import { syncLegendColumns } from '../../utils/legend-options.js';
import { usableUnsPalette } from '../../utils/uns-palette.js';
import { notePaletteSource } from '../../ui/palette-select.js';

/**
 * @param {{ids: string[], names: string[], colours: ?string[], rank: ?ArrayLike<number>, off?: ?ArrayLike<number>}} parts
 * @returns {{ids: string[], names: string[], colours: ?string[], rank: ?number[], off: number[], title: string}}
 */
export function lookOf({ ids, names, colours = null, rank = null, off = [], title = '' }) {
    return { ids: ids.slice(), names: names.slice(), colours: colours ? colours.slice() : null,
        rank: rank ? Array.from(rank) : null, off: Array.from(off || []), title };
}

const same = (a, b) => a === b || (Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, i) => v === b[i]));
const indexesWhere = (a, b) => a.map((v, i) => (v === b[i] ? -1 : i)).filter((i) => i >= 0);

/**
 * What moved between two looks of the same groups.
 * @returns {?{names: number[], colours: number[], rank: boolean, off: boolean, title: boolean}} null when the groups are not
 *   the same ones (other ids): the plot is drawn again
 */
// export-unused-ok: unit-tested helper (grouping-look.test.mjs); used in this module
export function lookDiff(before, after) {
    if (!before || !after || !same(before.ids, after.ids) || before.names.length !== after.names.length) return null;
    return {
        names: indexesWhere(before.names, after.names),
        colours: before.colours && after.colours && before.colours.length === after.colours.length ? indexesWhere(before.colours, after.colours) : [],
        rank: !same(before.rank, after.rank),
        off: !same(before.off, after.off),
        title: before.title !== after.title
    };
}

/** The traces of each group, by its id: `{points: index[], proxy: index[]}`. */
function tracesOf(data) {
    const byId = new Map();
    data.forEach((t, i) => {
        if (t && t.azMore) return;       // the "+ k more" line is no group's (utils/legend-shorten.js)
        const id = t && (typeof t.azKey === 'string' && t.azKey !== '' ? t.azKey : t.legendgroup);
        if (typeof id !== 'string' || id === '') return;
        const own = byId.get(id) || { points: [], proxy: [] };
        // a legend entry the legend does not list (Entries, at most) has `showlegend: false` too, and is still a proxy
        (t.showlegend === false && t.meta !== 'az-legend' ? own.points : own.proxy).push(i);
        byId.set(id, own);
    });
    return byId;
}

/**
 * The groups' traces in the grouping's order: the group at the top of its list is drawn last, as a fresh load makes them
 * (plot-make-helper.js processCategories). The point traces keep the places they have among the figure's traces, and so do the
 * proxies; only which group stands in which place changes. No point is touched: Plotly moves the traces.
 */
function moveToDrawOrder(gd, byId, ids, rank, Plotly, large = false) {
    // a large plot's legend entries draw no point (the legend lists them by legendrank): only its point traces move
    for (const kind of large ? ['points'] : ['points', 'proxy']) {
        const slots = [];
        ids.forEach((id, i) => { const own = byId.get(id); if (own) for (const at of own[kind]) slots.push([at, i]); });
        const places = slots.map(([at]) => at).sort((a, b) => a - b);
        // the last place is the top group's: drawn last
        const wanted = slots.slice().sort((p, q) => (rank[q[1]] - rank[p[1]]) || (q[0] - p[0])).map(([at]) => at);
        if (wanted.every((at, k) => at === places[k]) || !Plotly.moveTraces) continue;
        Plotly.moveTraces(gd, wanted, places);
        // moveTraces reorders gd.data itself; the next kind reads the new places
        byId.clear();
        for (const [id, own] of tracesOf(gd.data)) byId.set(id, own);
    }
}

/**
 * Bring the figure to `after`. Nothing is touched unless every change can be made (checked first).
 * @param {Object} gd - the graph div: `data` is what is drawn
 * @param {Object} before - `lookOf` of what it was drawn from
 * @param {Object} after - `lookOf` of the grouping now
 * @param {{restyle: Function}} Plotly
 * @param {{large?: boolean, scene?: boolean}} [options] - `large`: a large plot; `scene`: its points are a 3D scene's (large 3D)
 * @returns {boolean} whether the figure now shows `after`; false: nothing was changed, draw it again
 */
export function applyGroupingLook(gd, before, after, Plotly, { large = false, scene = false } = {}) {
    const diff = lookDiff(before, after);
    // other groups, a group turned off or on (its cells are left out of the points), the title (the legend's and an axis') and
    // past one trace a group (color groups: a group's own color and name are not drawn): drawn again
    if (!diff || diff.off || diff.title || !gd || !Array.isArray(gd.data) || before.ids.length > GROUP_COLOURS) return false;
    // a large plot (large-plot.js): each group's points one trace, a view of the plot's one X and Y, a legend entry of its own, no
    // hover text, its names as given. A reorder moves its traces as in the regular plot: the Plotly fork (annzarro/perf-a) keeps
    // no calc positions for them and knows each by its buffer range, so the move uploads nothing and calculates no point
    const shown = (name) => (large ? String(name) : plotlyText(name));
    const byId = tracesOf(gd.data);
    const names = []; const colours = []; const ranks = []; const templates = [];
    const touched = (i) => byId.get(before.ids[i]);
    // every trace of a changed group must still show what the plot drew from `before`: else something else changed it
    for (const i of diff.names) {
        const own = touched(i);
        if (!own) continue;
        for (const at of own.points.concat(own.proxy)) {
            if (gd.data[at].name !== shown(before.names[i])) return false;
        }
        for (const at of own.points) {
            if (large) {
                if (gd.data[at].hovertemplate !== undefined) return false;
                continue;
            }
            const was = `${plotlyText(before.names[i])}<extra></extra>`;   // the label's last line ends with the group's name
            const t = gd.data[at].hovertemplate;
            if (typeof t !== 'string' || !t.endsWith(was)) return false;
            templates.push([at, t.slice(0, t.length - was.length) + `${plotlyText(after.names[i])}<extra></extra>`]);
        }
        for (const at of own.points.concat(own.proxy)) names.push([at, shown(after.names[i])]);
    }
    for (const i of diff.colours) {
        const own = touched(i);
        if (!own) continue;
        for (const at of own.points.concat(own.proxy)) {
            const m = gd.data[at].marker;
            if (!m || m.color !== (scene ? opaqueColour(before.colours[i]) : before.colours[i])) return false;
            colours.push([at, scene ? opaqueColour(after.colours[i]) : after.colours[i]]);
        }
    }
    if (diff.rank) {
        if (!after.rank || after.rank.length !== after.ids.length) return false;
        for (let i = 0; i < after.ids.length; i++) {
            const own = touched(i);
            if (!own) continue;
            for (const at of own.points.concat(own.proxy)) ranks.push([at, after.rank[i] + 1]);
        }
    }
    // one batch, one call per attribute
    const restyle = (attribute, list) => { if (list.length) Plotly.restyle(gd, { [attribute]: list.map(([, v]) => v) }, list.map(([at]) => at)); };
    restyle('name', names);
    restyle('hovertemplate', templates);
    // single colours go to the regl scene where they can (utils/gl-scene.js): a restyle recomputes every trace
    if (!colours.length || !setGlColors(gd, colours.map(([at]) => at), colours.map(([, v]) => v))) restyle('marker.color', colours);
    restyle('legendrank', ranks);
    // in a 3D scene the depth decides what is in front, opaque or blended by depth: the drawing order is not part of the picture, so a
    // reorder restyles the legend's ranks only (a browser on the draw-order fallback keeps its first order until the next full draw)
    if (diff.rank && !scene) moveToDrawOrder(gd, byId, before.ids, after.rank, Plotly, large);
    // the legend lists the first entries in its order, under their names: a reorder or a rename may change which (utils/legend-shorten.js)
    if (diff.rank || diff.names.length) syncLegendColumns(gd).catch((err) => console.warn('Legend not re-listed:', err && err.message));
    // the palette menu's strip shows the grouping's colors, as after a full draw (plot-update.js)
    if (diff.colours.length) notePaletteSource((gd.closest && gd.closest('[id^="plot-container-"]')) || gd, 'grouping', usableUnsPalette(after.colours, after.names.length));
    return true;
}

/**
 * The categories of an axis in their order (grouping-top-level-082.md 5.2), the ones with a cell drawn only, as a column's
 * categories that have no cell are not on its axis. A grouping's are in the grouping's order (`legendRank`), a column's in the
 * column's own (the dataset's category list); the cells of a grouping that are in no group are one last category, named by the
 * series' `missingLabel` ("Not in any group").
 * @param {{categories: ?string[], legendRank?: ?number[], values: Array, hide?: ?ArrayLike<number>, missingLabel?: ?string}} series
 * @returns {?Array} the categories in axis order; null when the series has no category list (the plot leaves the order to Plotly)
 */
export function axisOrder(series) {
    if (!series || !Array.isArray(series.categories) || !series.categories.length || !Array.isArray(series.values)) return null;
    const rank = Array.isArray(series.legendRank) && series.legendRank.length === series.categories.length ? series.legendRank : series.categories.map((_, i) => i);
    const present = new Map();
    const { values, hide } = series;
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        if (v !== null && v !== undefined && !(hide && hide[i]) && !present.has(String(v))) present.set(String(v), v);
    }
    const out = series.categories.map((name, i) => [name, rank[i]]).filter(([name]) => present.has(String(name)))
        .sort((a, b) => a[1] - b[1]).map(([name]) => present.get(String(name)));
    if (series.missingLabel && present.has(series.missingLabel)) out.push(series.missingLabel);
    return out.length ? out : null;
}

/**
 * Bring a grouping's axis to `after`: a reorder is one relayout of `categoryarray`, a rename is the renamed groups' names in the
 * `x`/`y`/`z` of the traces that hold them and the same relayout. Nothing is requested and no trace is made again.
 * @param {Object} gd
 * @param {'x'|'y'|'z'} role
 * @returns {boolean} false (nothing changed): the figure is not what was drawn from `before`, draw it again
 */
export function applyAxisLook(gd, role, before, after, Plotly) {
    const diff = lookDiff(before, after);
    if (!diff || diff.off || diff.title || !gd || !Array.isArray(gd.data) || !gd.layout) return false;
    if (!diff.names.length && !diff.rank) return true;
    const holder = gd.layout.scene && gd.layout.scene[`${role}axis`] ? gd.layout.scene[`${role}axis`] : gd.layout[`${role}axis`];
    const was = holder && holder.categoryarray;
    // the last category may be the cells in no group, which no rename reaches
    const tail = Array.isArray(was) && was.length && !before.names.includes(was[was.length - 1]) ? was[was.length - 1] : null;
    const body = tail === null ? was : was.slice(0, -1);
    if (!Array.isArray(was) || body.some((n) => !before.names.includes(n))) return false;
    const renamed = new Map(diff.names.map((i) => [before.names[i], after.names[i]]));
    const traces = []; const arrays = [];
    gd.data.forEach((t, i) => {
        const values = t && t[role];
        if (!Array.isArray(values) || !renamed.size || !values.some((v) => renamed.has(v))) return;
        traces.push(i);
        arrays.push(values.map((v) => (renamed.has(v) ? renamed.get(v) : v)));
    });
    const present = new Set(body.map((n) => (renamed.has(n) ? renamed.get(n) : n)));
    const order = after.names.map((name, i) => [name, after.rank ? after.rank[i] : i]).filter(([name]) => present.has(name))
        .sort((a, b) => a[1] - b[1]).map(([name]) => name);
    if (tail !== null) order.push(tail);
    if (traces.length) Plotly.restyle(gd, { [role]: arrays }, traces);
    Plotly.relayout(gd, { [`${gd.layout.scene ? `scene.${role}axis` : `${role}axis`}.categoryarray`]: order });
    return true;
}
