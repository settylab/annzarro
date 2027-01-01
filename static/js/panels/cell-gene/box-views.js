/**
 * The figures of the Cell-Gene Plot's boxes made outside the matrix, and the model of the matrix's own boxes (moved out of
 * panels/cell-gene.js with no change of behaviour): single cells (`cellsFigure`), the server's boxes over the groups
 * (`serverBoxesFigure`), the shared `boxesFigure` and the browser tier's `boxModelOf`. A factory over what the panel owns.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { PLOT_PALETTES, GAP_COLOUR } from '../../utils/plot-theme.js';
import { currentTheme } from '../../utils/theme.js';
import { boxesOf } from '../../utils/box-summary.js';
import { plotOrd } from '../../utils/plot-levels.js';
import { planBoxFeatures, cellScoreOf, boxesRecipe, readBoxes, readPoints, scaleBox } from '../../utils/box-cells.js';
import { cellBoxItems } from './cell-boxes.js';
import { cannotScore } from './cell-score.js';
import { setDotColours } from './dot-colours.js';
import { dotColours } from './options-swarm.js';
import { refLineOf } from './box-config.js';
import { narrowGroups } from '../../utils/drawn-groups.js';
import { offIndexes } from '../../utils/group-shown-codes.js';
import { groupSources } from '../../utils/group-host.js';
import { DataManager } from '../../data-manager.js';
import { planeKey } from '../../utils/plane-zoom.js';
import { resolveStyle } from '../plot-utilities/options-schema.js';
import { applyPlotStyle, styleTheme, cellGeneLegend } from '../plot-utilities/plot-style.js';
import { buildFigure, colourLines } from './draw.js';
import { boxPositions, lowestOf } from './draw-box.js';
import { figureExtras, barSettings } from './options.js';

const TYPE = 'cell-gene';

/**
 * A cell's name by its dataset row for a hover: the name when the names are in the browser, else "cell 48,211", never a wait (design 2.6).
 * @param {number} row
 */
function cellNameOf(row) {
    const cells = DataManager.cellNamesOnDemand() ? null : DataManager.getCellsForPanel();
    const name = cells ? cells[row] : null;
    return typeof name === 'string' && name !== '' ? name : `cell ${Number(row).toLocaleString('en-US')}`;
}

/**
 * @param {{config: function(): Object, dom: function(): {plot: HTMLElement}, axisId: function(): string, plan: function(): Object,
 *   zoom: function(Object, string): Object}} host - the panel's current configuration, its DOM, its cell axis's source id, the plan it
 *   draws and the layout with the saved zoom (for an image export's figure)
 */
// export-unused-ok: the panel (panels/cell-gene.js) is its one caller
export function createBoxViews({ config, dom, axisId, plan: currentPlan, zoom }) {
    let _boxPlan = null;
    /** What a plot over cells asks the server for: the plan's sections, one feature per gene on the Value layer. Made once per plan. */
    function boxPlan() {
        const plan = currentPlan();
        if (!_boxPlan || _boxPlan.of !== plan) {
            const made = planBoxFeatures({ sections: plan.entries, layer: (config().color && config().color.layer) || 'X', method: cellScoreOf(config()), cannot: cannotScore });
            // the same recipe object while the request is the same: the sources memoize by it, and an edit that asks nothing new is none
            const recipe = _boxPlan && _boxPlan.plan.key === made.key ? _boxPlan.recipe : boxesRecipe(made);
            _boxPlan = { of: plan, plan: made, recipe };
        }
        return _boxPlan;
    }

    /**
     * The figure of boxes made outside the matrix (single cells, or the server's boxes over the groups) and the model Plot options, clicks
     * and the CSV read.
     * @param {Object[]} items - draw-box.js items; `row` indexes `rows`
     * @param {Object[]} rows - `{kind, label, section}` of the rows a click can find
     * @param {{arrangement: string, valueTitle: string, labels: boolean, groupLegend?: Object}} what
     */
    function boxesFigure(items, rows, { arrangement, valueTitle, labels, groupLegend }) {
        const look = config().box || {};
        // the server's records are made for 1.5 x IQR; with Min to max a box ends at its own lowest and highest value and has no outliers, as `summarize` makes it
        if (look.whiskers === 'range' && config().mode === 'box') items = items.map((item) => ({ ...item, record: { ...item.record, lower: item.record.min, upper: item.record.max, nBelow: 0, nAbove: 0 } }));
        const style = figureExtras(config());
        let lo = Infinity;
        let hi = -Infinity;
        for (const item of items) if (item.record.n > 0) { lo = Math.min(lo, item.record.min); hi = Math.max(hi, item.record.max); }
        const range = barSettings(config());
        const view = { mode: config().mode, boxes: arrangement, swap: !!config().swap, items, box: look, gap: style.gap,
            labels, sectionTitles: style.annotations.brackets.titles !== false,
            valueRange: { min: range.min, max: range.max }, valueScale: (config().mode === 'box' || config().mode === 'swarm') && config().valueScale === 'log' ? 'log' : undefined, refLine: refLineOf(config()), printMedians: config().printMedians === true,
            valueTitle: config().titles && typeof config().titles.value === 'string' && config().titles.value.trim() ? config().titles.value.trim() : valueTitle,
            plotTitle: style.plotTitle, pixels: { width: dom().plot.clientWidth || 900, height: dom().plot.clientHeight || 600 },
            legendLayout: cellGeneLegend(resolveStyle(config(), TYPE)) };
        if (groupLegend) view.groupLegend = groupLegend;
        view.positions = boxPositions(items, style.gap).pos;
        const th = resolveStyle(config(), TYPE);
        const figure = applyPlotStyle(buildFigure(view, styleTheme(th, PLOT_PALETTES[currentTheme() === 'dark' ? 'dark' : 'light'])), th, TYPE);
        figure.zoomKey = `box:${planeKey(!!config().swap, items.map((i) => i.label), items.map((i) => [i.label, i.section ? i.section.index : 0, 0]))}`;
        // the same figure drawn for another size, with the zoom: what an image export is (utils/plot-export.js), not the tile's drawing
        figure.again = (px) => {
            const f = applyPlotStyle(buildFigure({ ...view, pixels: px }, styleTheme(th, PLOT_PALETTES[currentTheme() === 'dark' ? 'dark' : 'light'])), th, TYPE);
            return { data: f.data, layout: zoom ? zoom(f.layout, figure.zoomKey) : f.layout };
        };
        // `valueRange` of the view is the axis's own Min and Max; the model's is the range drawn
        const model = { ...view, rows, groups: [], boxView: { arrangement, positions: view.positions, items },
            color: { values: Float64Array.from(Number.isFinite(lo) ? [lo, hi] : []) }, valueRange: Number.isFinite(lo) ? [lo, hi] : null, valueLowest: Number.isFinite(lo) ? lo : null };
        return { figure, model };
    }

    /** The figure of a plot over cells. */
    function cellsFigure(values, plan) {
        const records = readBoxes(values.reply, values.boxes);
        const points = readPoints(values.reply, values.boxes);
        const indexOf = new Map(plan.features.map((f, i) => [f.key, i]));
        const scaling = config().scale || 'none';
        const shown = Number(values.reply.n_shown) || 0;
        const items = [];
        const rows = [];
        for (const row of plan.rows) {
            if (row.kind === 'empty') continue;
            const f = indexOf.get(row.key);
            const record = scaleBox(records[f], scaling);
            const section = { index: row.section, title: row.title };
            // the sample of cells (design 3.2): this feature's value in each, under the same Scale as the record
            let held;
            let at;
            if (points) {
                const raw = points.values.subarray(f * points.total, (f + 1) * points.total);
                const was = records[f];
                held = scaling === 'none' || scaling === 'group' || !(record.n > 0) || !(was.n > 0) ? Float64Array.from(raw)
                    : Float64Array.from(raw, (v) => (record.max === record.min ? 0 : record.min + (v - was.min) * ((record.max - record.min) / (was.max - was.min || 1))));
                at = (k) => cellNameOf(points.rows[k]);
            }
            items.push({ feature: f, label: row.label, section, row: rows.length, group: null, count: shown, record, unit: 'cells', values: held, drawn: held ? held.length : 0, pointName: at,
                ...(row.kind === 'set' ? { scoredBy: { method: row.method, layer: row.layer } } : {}) });
            rows.push({ kind: row.kind, label: row.label, section });
        }
        const layer = (config().color && config().color.layer) || 'X';
        const scaled = VOCABULARY.cellGene.box.cellsScaled[scaling];
        const labels = figureExtras(config()).annotations.labels || {};
        return boxesFigure(items, rows, { arrangement: 'gene_cells', labels: labels.genes !== false,
            valueTitle: [`${VOCABULARY.cellGene.box.valueTitle} \u00b7 ${layer}`, ...(scaled ? [scaled] : [])].join(' \u00b7 ') });
    }

    /**
     * The figure of the boxes the server made over the groups (above the matrix limit): the reply's boxes in the order of the rows
     * and, within a section, of the groups as the grouping orders them. Scale was applied there.
     */
    function serverBoxesFigure(values, plan) {
        const { reply } = values;
        const records = readBoxes(reply, values.boxes);
        const sources = groupSources().sources;
        const ord = plotOrd(sources.orderOf(axisId(), reply), reply.groups, config().cellAxis);
        const names = sources.namesOf(axisId(), reply);
        const colours = sources.coloursOf(axisId(), reply).groups;
        const byGroup = 'group' in (reply.boxes[0] || {});
        const arrangement = byGroup ? 'group_genes' : 'gene_groups';
        // a group is drawn where the grouping puts it; the sizes of the groups sort them when Plot options says so
        const rank = new Map((ord && ord.groups ? Array.from(ord.groups) : reply.groups.map((_, g) => g)).map((g, k) => [g, k]));
        if (config().sortGroups === true) {
            const bySize = reply.groups.map((g, k) => k).sort((a, b) => reply.groups[b].n - reply.groups[a].n || a - b);
            bySize.forEach((g, k) => rank.set(g, k));
        }
        const off = new Set(reply.groups_off || []);
        const titleOf = (section) => (plan.entries[section] ? plan.entries[section].title : '');
        const items = [];
        const rows = [];
        reply.boxes.forEach((b, i) => {
            const section = { index: b.section, title: titleOf(b.section) };
            if (byGroup) {
                items.push({ label: names[b.group] || '', section, row: null, group: b.group, count: b.count, record: records[i],
                    unit: 'genes', colour: colours[b.group] || undefined });
            } else {
                const row = plan.rows[b.row];
                items.push({ label: row.label, section, row: rows.length, group: null, count: b.count, record: records[i], unit: 'groups', oneRow: row.kind === 'set' });
                rows.push({ kind: row.kind, label: row.label, section });
            }
        });
        if (byGroup) {
            // the boxes of a section are in the grouping's order; sections stay in the order the rows name them
            const order = [...new Set(items.map((it) => it.section.index))];
            items.sort((a, b) => order.indexOf(a.section.index) - order.indexOf(b.section.index) || rank.get(a.group) - rank.get(b.group));
        }
        const settings = { stat: config().color.stat, layer: config().color.layer, detectAbove: plan.threshold, scaling: config().scale || 'none', ...barSettings(config()) };
        const labels = figureExtras(config()).annotations.labels || {};
        const legend = figureExtras(config()).legend;
        const groupLegend = byGroup && legend && legend.groups === true
            ? { title: config().cellAxis ? (config().cellAxis.label || config().cellAxis.key) : '',
                entries: Array.from(rank.keys()).filter((g) => !off.has(g)).sort((a, b) => rank.get(a) - rank.get(b)).map((g) => ({ label: names[g] || '', colour: colours[g] || GAP_COLOUR })) }
            : null;
        return boxesFigure(items, rows, { arrangement, labels: byGroup ? labels.groups !== false : labels.genes !== false,
            valueTitle: colourLines(settings).join(' \u00b7 '), groupLegend });
    }

    /**
     * The model of a Box or Violin figure (draw-box.js): one box per row, or per group and section, from the matrix as it is
     * drawn (scaled and in the order of the rows and groups on screen). `Group, over genes` colours each box by its group.
     */
    function boxModelOf(model, rows, bars, extras, coloured, map, order) {
        const arrangement = config().boxes === 'group_genes' ? 'group_genes' : 'gene_groups';
        const look = config().box || {};
        const matrix = { values: model.color.values, rows: rows.length, groups: model.groups.length };
        const items = boxesOf(matrix, rows.map((r) => ({ label: r.label, section: r.section, kind: r.kind })), model.groups, arrangement,
            // every value is kept as an extreme (a box holds at most one value per group or row, within the matrix limit), so the plot-wide
            // outlier cap, not the box, decides what is drawn
            { whisker: look.whiskers === 'range' && config().mode === 'box' ? 'range' : 1.5, extremes: Math.max(rows.length, model.groups.length, 20) });
        const own = narrowGroups(coloured.groups, map);
        for (const item of items) {
            item.unit = arrangement === 'group_genes' ? 'genes' : 'groups';
            if (arrangement === 'group_genes' && item.group !== null) item.colour = own[order.groups[item.group]] || undefined;
        }
        // Plot options' Gene labels and Group labels act on the category axis when it is theirs (A.6), Values ▾ Min and Max on the value axis
        const labels = extras.annotations.labels || {};
        const range = barSettings(config());
        const view = { mode: config().mode, boxes: arrangement, swap: !!config().swap, items, box: look, gap: extras.gap,
            labels: arrangement === 'group_genes' ? labels.groups !== false : labels.genes !== false,
            sectionTitles: extras.annotations.brackets.titles !== false,
            valueRange: { min: range.min, max: range.max }, valueScale: (config().mode === 'box' || config().mode === 'swarm') && config().valueScale === 'log' ? 'log' : undefined, refLine: refLineOf(config()), printMedians: config().printMedians === true,
            valueTitle: config().titles && typeof config().titles.value === 'string' && config().titles.value.trim() ? config().titles.value.trim() : (bars.length ? bars[0].lines.join(' · ') : ''),
            plotTitle: model.plotTitle, pixels: model.pixels, legendLayout: model.legendLayout };
        // the dots of a Swarm over groups or genes: a dot is a group (Gene, over groups) or a gene (Group, over genes), in its own color
        const kind = dotColours(config());
        const geneOf = setDotColours(items, { kind, arrangement, groupColours: model.groups.map((g, j) => own[order.groups[j]]), rows, palette: look.palette });
        const legend = extras.legend || {};
        const axis = config().cellAxis;
        const groupEntries = () => model.groups.map((g, j) => ({ label: g.label, colour: own[order.groups[j]] || GAP_COLOUR }));
        // one legend slot: the colors of the dots when they say something, else (Group, over genes) the groups' colors of the boxes
        if (geneOf) {
            if ((config().legend || {}).genes !== false) view.groupLegend = { title: 'Genes', entries: [...geneOf].map(([label, colour]) => ({ label, colour })) };
        } else if (kind !== 'genes' && (arrangement === 'group_genes' || kind === 'groups') && legend.groups === true) {
            view.groupLegend = { title: axis ? (axis.label || axis.key) : '', entries: groupEntries() };
        }
        // what a click finds under it (clicks.js): the item at each position
        view.positions = boxPositions(items, extras.gap).pos;
        view.valueLowest = lowestOf(items);
        return view;
    }

    /**
     * The figure of the boxes of single cells in each group (`over: 'group_cells'`), in either orientation (cell-boxes.js): the reply's records and
     * sample under the grouping's own order, names and colours, read from the page's group sources, so a colour or a move in the grouping draws again.
     * @returns {{figure: Object, model: Object, perSlot: number}}
     */
    function groupCellsFigure(values, plan) {
        const { reply } = values;
        const sources = groupSources().sources;
        const ord = plotOrd(sources.orderOf(axisId(), reply), reply.groups, config().cellAxis);
        const colours = sources.coloursOf(axisId(), reply).groups;
        // a group that is off (in the grouping or in this plot) has no rank: no boxes, no legend entry (cell-boxes.js)
        const off = new Set(offIndexes(ord));
        const rank = new Map((ord && ord.groups ? Array.from(ord.groups) : reply.groups.map((_, g) => g)).filter((g) => !off.has(g)).map((g, k) => [g, k]));
        if (config().sortGroups === true) reply.groups.map((g, k) => k).filter((g) => !off.has(g)).sort((a, b) => reply.groups[b].n - reply.groups[a].n || a - b).forEach((g, k) => rank.set(g, k));
        const arrangement = config().boxes === 'group_cells' ? 'group_cells' : 'gene_cells';
        const made = cellBoxItems({ reply, records: readBoxes(reply, values.boxes), points: readPoints(reply, values.boxes), plan, arrangement,
            scaling: config().scale || 'none', groups: { names: sources.namesOf(axisId(), reply), colours, rank }, palette: (config().box || {}).palette, cellName: cellNameOf });
        const layer = (config().color && config().color.layer) || 'X';
        const scaled = VOCABULARY.cellGene.box.cellsScaled[config().scale || 'none'];
        const extras = figureExtras(config());
        const labels = extras.annotations.labels || {};
        const legend = config().legend || {};
        const show = made.legend.kind === 'genes' ? legend.genes !== false : legend.groups !== false;
        const title = made.legend.kind === 'genes' ? 'Genes' : (config().cellAxis ? (config().cellAxis.label || config().cellAxis.key) : '');
        const out = boxesFigure(made.items, made.rows, { arrangement, labels: arrangement === 'group_cells' ? labels.genes !== false : labels.groups !== false,
            valueTitle: [`${VOCABULARY.cellGene.box.valueTitle} \u00b7 ${layer}`, ...(scaled ? [scaled] : [])].join(' \u00b7 '),
            groupLegend: show && made.legend.entries.length ? { title, entries: made.legend.entries } : null });
        out.perSlot = made.perSlot;
        out.figure.perSlot = made.perSlot;
        out.figure.slotKind = made.legend.kind;
        return out;
    }

    return { boxPlan, boxesFigure, cellsFigure, serverBoxesFigure, groupCellsFigure, boxModelOf };
}
