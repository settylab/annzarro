/**
 * The figures of the Cell-Gene Plot's boxes made outside the matrix, and the model of the matrix's own boxes (moved out of
 * panels/cell-gene.js with no change of behaviour): single cells (`cellsFigure`), the server's boxes over the groups
 * (`serverBoxesFigure`), the shared `boxesFigure` and the browser tier's `boxModelOf`. A factory over what the panel owns.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { PLOT_PALETTES, GAP_COLOUR } from '../../utils/plot-theme.js';
import { currentTheme } from '../../utils/theme.js';
import { boxesOf } from '../../utils/box-summary.js';
import { readBoxes, scaleBox } from '../../utils/box-cells.js';
import { narrowGroups } from '../../utils/drawn-groups.js';
import { groupSources } from '../../utils/group-host.js';
import { planeKey } from '../../utils/plane-zoom.js';
import { resolveStyle } from '../plot-utilities/options-schema.js';
import { applyPlotStyle, styleTheme, cellGeneLegend } from '../plot-utilities/plot-style.js';
import { buildFigure, colourLines } from './draw.js';
import { boxPositions, lowestOf } from './draw-box.js';
import { figureExtras, barSettings } from './options.js';

const TYPE = 'cell-gene';

/**
 * @param {{config: function(): Object, dom: function(): {plot: HTMLElement}, axisId: function(): string}} host - the panel's
 *   current configuration, its DOM and its cell axis's source id
 */
// export-unused-ok: the panel (panels/cell-gene.js) is its one caller
export function createBoxViews({ config, dom, axisId }) {
    /**
     * The figure of boxes made outside the matrix (single cells, or the server's boxes over the groups) and the model Plot Options, clicks
     * and the CSV read.
     * @param {Object[]} items - draw-box.js items; `row` indexes `rows`
     * @param {Object[]} rows - `{kind, label, section}` of the rows a click can find
     * @param {{arrangement: string, valueTitle: string, labels: boolean, groupLegend?: Object}} what
     */
    function boxesFigure(items, rows, { arrangement, valueTitle, labels, groupLegend }) {
        const look = config().box || {};
        const style = figureExtras(config());
        let lo = Infinity;
        let hi = -Infinity;
        for (const item of items) if (item.record.n > 0) { lo = Math.min(lo, item.record.min); hi = Math.max(hi, item.record.max); }
        const range = barSettings(config());
        const view = { mode: config().mode, boxes: arrangement, swap: !!config().swap, items, box: look, gap: style.gap,
            labels, sectionTitles: style.annotations.brackets.titles !== false,
            valueRange: { min: range.min, max: range.max }, valueScale: config().mode === 'box' && config().valueScale === 'log' ? 'log' : undefined, refLine: Number.isFinite(config().valueRef) ? config().valueRef : undefined, printMedians: config().printMedians === true,
            valueTitle: config().titles && typeof config().titles.value === 'string' && config().titles.value.trim() ? config().titles.value.trim() : valueTitle,
            plotTitle: style.plotTitle, pixels: { width: dom().plot.clientWidth || 900, height: dom().plot.clientHeight || 600 },
            legendLayout: cellGeneLegend(resolveStyle(config(), TYPE)) };
        if (groupLegend) view.groupLegend = groupLegend;
        view.positions = boxPositions(items, style.gap).pos;
        const th = resolveStyle(config(), TYPE);
        const figure = applyPlotStyle(buildFigure(view, styleTheme(th, PLOT_PALETTES[currentTheme() === 'dark' ? 'dark' : 'light'])), th, TYPE);
        figure.zoomKey = `box:${planeKey(!!config().swap, items.map((i) => i.label), items.map((i) => [i.label, i.section ? i.section.index : 0, 0]))}`;
        // `valueRange` of the view is the axis's own Min and Max; the model's is the range drawn
        const model = { ...view, rows, groups: [], boxView: { arrangement, positions: view.positions, items },
            color: { values: Float64Array.from(Number.isFinite(lo) ? [lo, hi] : []) }, valueRange: Number.isFinite(lo) ? [lo, hi] : null, valueLowest: Number.isFinite(lo) ? lo : null };
        return { figure, model };
    }

    /** The figure of a plot over cells. */
    function cellsFigure(values, plan) {
        const records = readBoxes(values.reply, values.boxes);
        const indexOf = new Map(plan.features.map((f, i) => [f.key, i]));
        const scaling = config().scale || 'none';
        const shown = Number(values.reply.n_shown) || 0;
        const items = [];
        const rows = [];
        for (const row of plan.rows) {
            if (row.kind === 'empty') continue;
            const record = scaleBox(records[indexOf.get(row.key)], scaling);
            const section = { index: row.section, title: row.title };
            items.push({ label: row.label, section, row: rows.length, group: null, count: shown, record, unit: 'cells' });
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
        const ord = sources.orderOf(axisId(), reply);
        const names = sources.namesOf(axisId(), reply);
        const colours = sources.coloursOf(axisId(), reply).groups;
        const byGroup = 'group' in (reply.boxes[0] || {});
        const arrangement = byGroup ? 'group_genes' : 'gene_groups';
        // a group is drawn where the grouping puts it; the sizes of the groups sort them when Plot Options says so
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
                items.push({ label: row.label, section, row: rows.length, group: null, count: b.count, record: records[i], unit: 'groups' });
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
        const items = boxesOf(matrix, rows.map((r) => ({ label: r.label, section: r.section })), model.groups, arrangement,
            // every value is kept as an extreme (a box holds at most one value per group or row, within the matrix limit), so the plot-wide
            // outlier cap, not the box, decides what is drawn
            { whisker: look.whiskers === 'range' ? 'range' : 1.5, extremes: Math.max(rows.length, model.groups.length, 20) });
        const own = narrowGroups(coloured.groups, map);
        for (const item of items) {
            item.unit = arrangement === 'group_genes' ? 'genes' : 'groups';
            // a swarm over groups: each point is a group, in the group's colour
            if (arrangement === 'gene_groups') item.pointColours = model.groups.map((g, j) => own[order.groups[j]] || undefined);
            if (arrangement === 'group_genes' && item.group !== null) item.colour = own[order.groups[item.group]] || undefined;
        }
        // Plot Options' Gene labels and Group labels act on the category axis when it is theirs (A.6), Values ▾ Min and Max on the value axis
        const labels = extras.annotations.labels || {};
        const range = barSettings(config());
        const view = { mode: config().mode, boxes: arrangement, swap: !!config().swap, items, box: look, gap: extras.gap,
            labels: arrangement === 'group_genes' ? labels.groups !== false : labels.genes !== false,
            sectionTitles: extras.annotations.brackets.titles !== false,
            valueRange: { min: range.min, max: range.max }, valueScale: config().mode === 'box' && config().valueScale === 'log' ? 'log' : undefined, refLine: Number.isFinite(config().valueRef) ? config().valueRef : undefined, printMedians: config().printMedians === true,
            valueTitle: config().titles && typeof config().titles.value === 'string' && config().titles.value.trim() ? config().titles.value.trim() : (bars.length ? bars[0].lines.join(' · ') : ''),
            plotTitle: model.plotTitle, pixels: model.pixels, legendLayout: model.legendLayout };
        // Group legend (Group, over genes only): the groups in the order drawn, in their colours, by the strip legend's drawer
        if (arrangement === 'group_genes' && extras.legend && extras.legend.groups === true) {
            const axis = config().cellAxis;
            view.groupLegend = { title: axis ? (axis.label || axis.key) : '',
                entries: model.groups.map((g, j) => ({ label: g.label, colour: own[order.groups[j]] || GAP_COLOUR })) };
        }
        // what a click finds under it (clicks.js): the item at each position
        view.positions = boxPositions(items, extras.gap).pos;
        view.valueLowest = lowestOf(items);
        return view;
    }

    return { boxesFigure, cellsFigure, serverBoxesFigure, boxModelOf };
}
