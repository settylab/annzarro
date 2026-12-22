/**
 * The descriptor of the Cell Count Plot (`cell-count`): the keys of its saved configuration
 * (`layout.panelConfigs[<tile id>]`, the output of the panel's `getConfig()`) that are its own. The look (fonts, grid, legend, margins,
 * 3D labels, Points, 3D section) is the shared Plot Options registry's: `look: 'cell-count'` (cell-count/options.js registers the
 * panel's fields). Values are read from utils/count-plot-model.js `normalizeCountPlot`, cell-count/controls-model.js `drawOptions`
 * and utils/set-plot-model.js `upsetOptions`; defaults are what those assume when the key is absent.
 */
import { string, number, boolean, enumOf, list, object, dataRef, factor } from './vocabulary.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { binningOf, factorKeys } from './factor.js';
import { OUTSIDE } from '../../utils/binning.js';
import { SCORE_TYPE } from '../../utils/score-source.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { HEIGHT_CHOICE, COUNT_MODES, MODES, MEASURE_STATS, SHARE_BASES, ARRANGEMENTS, VALUE_KINDS, SET_OPS, BIN_SPACINGS } from '../../utils/count-plot-model.js';
import { VENN_LABEL_KINDS, LABEL_KINDS, ADJUST } from '../cell-count/controls-model.js';
import { UPSET, TOP_MAX, UPSET_SORTS } from '../../utils/set-plot-model.js';
import { CELL_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { TABLE_TYPE } from '../../utils/grouping-entry.js';
import limits from '../../limits-defaults.json' with { type: 'json' };
import '../cell-count/options.js';   // registers the panel's own Plot Options fields, so fieldsOf('cell-count') works

/** The source types a number or a column of the dataset may come from (`key` of a panel source is a panel id). */
const DATA_SLOTS = [...CELL_BUILT_IN_TYPES, TABLE_TYPE, SCORE_TYPE, cellGroupType()];

/** The inputs each mode reads as numbers (x for a histogram, x and y for a 2D one), from the model's own table of modes. */
const NUMERIC_INPUTS = Object.fromEntries(COUNT_MODES.map((m) => [m, [...(MODES[m].numeric || [])]]));

/** What a Count input's binning holds beyond a grouping's: it may leave the values beyond the range out (and does by default). */
const COUNT_BINNING = binningOf({ maxBins: limits['limits.grid_1d_bins'], outside: OUTSIDE, outsideDefault: 'exclude', edgesFrom: 'shown',
    outsideDoc: 'What happens to values beyond the range: clamp counts them in the end bins, exclude leaves them out.' });

/** The structure of an input: a Cell Grouping's factor (schema/factor.js), its `source` a data reference, and the lock of a gene or cell. */
const COUNT_FACTOR_KEYS = {
    source: dataRef('The column the cells are grouped by: {type, key, column?, layer?}. type obs: an obs column (key); a table, score or cell-group source names a panel by id (key); a gene on a layer, obsm or obsp is `column` of that source.',
        DATA_SLOTS, { role: 'factor', via: 'partitioning' }),
    ...factorKeys(COUNT_BINNING),
    locked: boolean('true: a gene or cell of a layer, obsp or varp source stays, not following the focus; absent follows the focus.', { plots: 'none', why: 'whether the source follows the focused gene or cell; the view\'s `constants` hold the one it read, the formula is the same' })
};

const input = (role, doc, label) => factor(`${doc} A column the cells are grouped by, in the shape of a Cell Grouping's factor (see \`keys\`); a numeric column is binned.`,
    { slots: DATA_SLOTS, role, via: 'partitioning', keys: COUNT_FACTOR_KEYS, ...(label ? { label } : {}) });

// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const descriptor = {
    type: 'cell-count',
    label: 'Cell Count Plot',
    summary: 'Counts cells over one to three columns of the dataset (or over sets of cells) and draws the counts as bars, a histogram, a 2D histogram, ' +
        'a density, a pie, a heatmap, a Venn diagram or an UpSet plot; a Color by splits the counts by another column, and a statistic of a measure can replace the counts.',
    look: 'cell-count',
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'cells',
    // which rules make each part of a plot, in the order they apply (rules.js; design-0100-one-source.md 5.2)
    // empty lists are aspects that carry a reference or no rule (design-0100-plot-spec.md section 4)
    aspects: { factor: [{ family: 'binning' }], sets: [], counts: ['grid.counts', 'count.table'], measure: [], values: [{ family: 'count' }, { family: 'group' }], color: ['count.range'], draw: ['bar.height', 'order.levels', 'density.kde', 'sets.regions', 'venn.fit', 'pie.slices'] },
    defaultTitle: 'Cell Count Plot 1',
    tileMinHeight: 300,
    notCaptured: [{ what: 'the focused cell or gene behind an unlocked reference', why: 'the view\'s `constants` hold it at capture time; a stored configuration does not' }],
    keys: {
        version: number('Version of this configuration format; the normalizer writes 1 and returns a newer one untouched.', { integer: true, min: 1, default: 1, plots: 'none', why: 'a version marker of the stored format', label: 'Version' }),
        title: string('Panel title shown in the tile header.', { plots: 'none', why: 'the title names the panel; nothing is computed from it', label: 'Title' }),
        mode: enumOf('How the counts are drawn. Which inputs a mode reads: bar and pie read x (and bar a split); histogram and density read a numeric x (and a split); ' +
            'hist2d and density2d read numeric x and y (and a split); heatmap reads x and y; venn and upset read sets.', COUNT_MODES, { numeric: NUMERIC_INPUTS, default: 'bar', plots: 'data', rule: 'grid.counts', param: 'mode', label: 'Mode' }),
        x: input('x', 'The first axis (the categories of a bar or pie, the numeric axis of a histogram or density, the columns of a heatmap).', 'X'),
        y: input('y', 'The second axis (the rows of a heatmap, the vertical numeric axis of a 2D histogram or 2D density).', 'Y'),
        split: input('split', 'The Color by: each of its levels is a color (a stack, a side-by-side group, an overlaid curve). Inputs a mode does not read are kept but ignored.', 'Color by'),
        arrangement: enumOf('How the levels of a Color by sit in a bar or histogram: stacked, side by side (dodge), overlaid and translucent, or as shares of 100% (fill). ' +
            'A histogram reads dodge as overlay and a bar reads overlay as dodge.', ARRANGEMENTS, { default: 'stack', plots: 'data', rule: 'bar.height', param: 'arrangement', label: 'Arrangement' }),
        sets: list('The sets of cells a Venn (up to 3) or an UpSet plot (up to 16) compares.',
            object('One set: a source column and which of its values are members.', {
                source: dataRef('Where the membership is read from: a categorical or boolean obs column, a gene on a layer with a threshold, a neighbor graph, a Cell Grouping panel or a table panel.',
                    DATA_SLOTS, { role: 'set', via: 'set' }),
                member: object('Which cells are in the set; exactly one of levels, op with value, or group.', {
                    levels: list('Level ids of the column that are members (ids as written by the panel, such as "c:HSPC").', string('A level id.'), { plots: 'data', rule: 'sets.regions', param: 'sets' }),
                    op: enumOf('Comparison of a numeric source with `value` (members are the cells that satisfy it).', SET_OPS, { plots: 'data', rule: 'sets.regions', param: 'sets' }),
                    value: number('The number `op` compares with.', { plots: 'data', rule: 'sets.regions', param: 'sets' }),
                    group: list('Group ids of a Cell Grouping that are members.', string('A group id.'), { plots: 'data', rule: 'sets.regions', param: 'sets' })
                }, { open: true }),
                color: string('Color of the set (any CSS color); absent is the automatic color. Text that is no color is dropped.', { nullable: true , plots: 'look' }),
                name: string('The set\'s own name, shown in the list, on the circles and bars and in the CSV; absent names the set after what it reads.', { plots: 'look' }),
                follows: boolean('A condition on a layer (a gene) tracks the Focused gene: its source `column` is replaced by the focused gene when the focus moves. ' +
                    'A set with neither `follows` nor `locked` keeps the gene it holds.', { default: false, plots: 'none', why: 'whether a condition follows the focused gene is how the set is written; the view\'s `constants` hold the gene it read' }),
                locked: boolean('A condition on a layer is pinned to the gene it holds (its `column`), whatever the focus; only a layer condition is lockable.', { default: false , plots: 'none', why: 'whether a condition follows the focused gene is how the set is written; the view\'s `constants` hold the gene it read' })
            }, { open: true }), { maxItems: 16, default: [], plots: 'data', label: 'Sets' }),
        value: object('What a bar height or a color shows instead of the plain count (absent: the count; hist2d, heatmap and upset color by it).', {
            kind: enumOf('count: the cell count; share: a fraction of a base; measure: the statistic in `measure`; top_level: the most frequent level of `factor` (hist2d and heatmap).', VALUE_KINDS, { plots: 'data', rule: ['count.count', 'count.stat', 'count.top_level', 'count.share:all', 'count.share:x', 'count.share:split', 'count.share:row', 'count.share:column', 'count.share:total'] }),
            of: enumOf('For kind share: what the share is of (all cells, the x level, the split level, the row, the column or the total).', SHARE_BASES, { default: 'all' , plots: 'data', rule: ['count.share:all', 'count.share:x', 'count.share:split', 'count.share:row', 'count.share:column', 'count.share:total'], param: 'base' }),
            factor: input('factor', 'For kind top_level: the column whose most frequent level colors each rectangle.')
        }, { open: true, requires: [{ when: { kind: 'top_level' }, key: 'factor' }], plots: 'data', label: 'Value' }),
        measure: object('The statistic of a column that replaces the counts when `value.kind` is measure (and the Labels option "measure").', {
            source: dataRef('The column or gene the statistic is computed over (a numeric obs column, a gene on a layer, a score or table panel).', DATA_SLOTS, { role: 'measure', via: 'measure' }),
            stat: enumOf('The statistic per bar, rectangle or cell of the grid.', MEASURE_STATS, { plots: 'data', rule: ['count.stat', 'count.fraction_of_total', 'count.zscore'], param: 'stat' }),
            locked: boolean('true: the gene or cell of `source` stays, not following the focus; absent follows the focus.', { plots: 'none', why: 'whether the statistic follows the focused gene or cell; the view\'s `constants` hold the one it read, the formula is the same' }),
            above: number('For the statistics that count cells above a threshold (fraction of cells, mean expressing): the expression threshold; absent uses the Cell Grouping axis\'s own, else 0.', { plots: 'data', rule: 'count.stat', param: 'threshold' })
        }, { open: true, nullable: true, plots: 'data', label: 'Measure' }),
        height: string('3D only: what the bars\' height shows. "count", "share:<base>" (base one of all, x, split, row, column, total) or "stat:<statistic>" ' +
            '(a statistic of MEASURE_STATS); absent is the same as the color.', { nullable: true, pattern: HEIGHT_CHOICE.source, plots: 'data', rule: 'bar.height', param: 'height', label: 'Bar height' }),
        view: enumOf('"3d" draws bars, a heatmap or a 2D histogram as a 3D scene; absent is the flat 2D view.', ['3d'], { plots: 'look', label: 'View' }),
        camera: object('The 3D camera as Plotly stores it; saved when the user turns the scene. Not authored.', {
            eye: object('Camera position.', { x: number('x'), y: number('y'), z: number('z') }),
            center: object('Point looked at.', { x: number('x'), y: number('y'), z: number('z') }),
            up: object('Up direction.', { x: number('x'), y: number('y'), z: number('z') })
        }, { transient: true }),
        color: object('The colors of the plot: a continuous scale for numbers and densities, a palette for the levels of a Color by.', {
            map: string('Name of the continuous color scale (a Plotly or app scale name such as Viridis); absent is Viridis.', { plots: 'look' }),
            reverse: boolean('Flip the color scale.', { default: false , plots: 'look' }),
            min: number('Fixed low end of the color scale; absent is automatic.', { plots: 'data', rule: 'count.range', param: 'min' }),
            max: number('Fixed high end of the color scale; absent is automatic.', { plots: 'data', rule: 'count.range', param: 'max' }),
            center: number('Fixed midpoint of a diverging color scale; absent is automatic.', { plots: 'data', rule: 'count.range', param: 'center' }),
            palette: string('Name of the discrete palette that colors the levels of a Color by.', { plots: 'look' }),
            slices: enumOf('A pie whose slices are bins of a number: "levels" colors them with the palette; absent or "continuous" uses the color scale.', ['continuous', 'levels'], { plots: 'look' })
        }, { open: true, plots: 'data', label: 'Colors' }),
        binSpacing: object('How a binned axis is drawn: each bin at its index with one width ("even") or at its values ("value"). Absent: value for equal-width bins, even otherwise.', {
            x: enumOf('Spacing of the x bins.', BIN_SPACINGS),
            y: enumOf('Spacing of the y bins.', BIN_SPACINGS)
        }, { plots: 'look', label: 'Bin spacing' }),
        labels: enumOf('What a bar, bin, pie slice or heatmap cell prints on it (bar, histogram, pie, hist2d, heatmap). "measure" needs a `measure`. ' +
            'UpSet: what its bars print, "count" (the default when absent), "percent" or "none" ("share" and "measure" read as count).', LABEL_KINDS, { default: 'none', plots: 'look', label: 'Labels' }),
        reverse: boolean('Reverse the order of the categories (bar, pie) or of a heatmap\'s color scale.', { default: false, plots: 'data', rule: 'order.levels', param: 'reverse', label: 'Reverse order' }),
        sort: enumOf('Order of the categories or intersections. Bar and pie: "height" orders by height, absent keeps the level order. UpSet (Intersections): "size" (by cells, the default when absent), ' +
            '"degree" or "sets" (the bars that hold the first set, then those that hold the second without it, and so on, in the order of the sets).',
            ['height', ...UPSET_SORTS], { plots: 'data', rule: 'order.levels', param: 'sort', label: 'Sort' }),
        sortReverse: boolean('UpSet: turn the order of the intersections round (stored only as true).', { default: UPSET.reverse, plots: 'data', rule: 'order.levels', param: 'sort_reverse', label: 'Reverse sort' }),
        setOrder: object('Venn and UpSet: a rule that orders the sets for display, over the order of `sets` (which stays the manual order); absent is Manual. It changes the list, the letters, the matrix rows and the Venn places, never what is counted.', {
            by: enumOf('"size" orders by cells, "name" by the shown name.', ['size', 'name']),
            reverse: boolean('Turn the rule round (stored only as true).', { default: false })
        }, { plots: 'data', rule: 'order.levels', param: 'set_order', label: 'Set order' }),
        horizontal: boolean('Bar and histogram: draw the bars horizontally.', { default: false, plots: 'look', label: 'Horizontal' }),
        log: boolean('Bar, histogram and UpSet: logarithmic count axis.', { default: false, plots: 'look', label: 'Log axis' }),
        ring: boolean('Pie: draw a ring (donut); `hole` sets how large the hole is.', { default: false, plots: 'look', label: VOCABULARY.countPlot.buttons.ring }),
        rings: object('Pie of a Cell Grouping with two factors or more on x: one ring for each factor. Absent: the groups alone. The ring widths, gap and legends are Plot options.', {
            by: enumOf('factors: draw the grouping’s factors as rings.', ['factors']),
            groups: boolean('Also draw the groups themselves, as a last ring outside the factors.', { default: false }),
            factors: list('The factors that are rings, from the core outwards, each by its source. Absent: every factor, in the grouping’s order.',
                object('The `source` of a factor of the grouping.', {
                    type: string('The slot, as in the grouping.'), key: string('The key in that slot.'),
                    column: string('The column or name, where the source has one.', { accepts: ['number'] }), layer: string('The layer, for a score.')
                }, { open: true }))
        }, { plots: 'look', label: 'Rings' }),
        names: boolean('Pie: print the slice names on the slices.', { default: false, plots: 'look', label: 'Slice names' }),
        fade: boolean('Density: fade by density.', { default: false, plots: 'look', label: 'Fade' }),
        adjust: number('Density and 2D density: multiplier of the smoothing bandwidth.', { min: ADJUST.min, max: ADJUST.max, default: 1, plots: 'data', rule: 'density.kde', param: 'adjust', label: 'Bandwidth' }),
        scale: enumOf('Density: "level" scales each level\'s curve to the same height, "size" keeps their relative sizes.', ['level', 'size'], { default: 'level', plots: 'data', rule: 'density.kde', param: 'scale', label: 'Density scale' }),
        layers: object('2D density: which layers are drawn; at least one is true. Absent: filled isolines, plus isolines when there is a Color by.', {
            image: boolean('An opacity image of the density.', { default: false }),
            lines: boolean('Isolines.', { default: false }),
            fill: boolean('Filled isolines in bands.', { default: false }),
            points: boolean('Each cell as a point (its size, opacity and fade are the Points section of the Plot options).', { default: false })
        }, { plots: 'look', label: 'Layers' }),
        style: enumOf('Legacy 2D density style of old links, read when `layers` is absent: "image" is the image layer, "contours" is isolines (filled when there is no Color by). Prefer `layers`.',
            ['image', 'contours'], { plots: 'look', label: 'Legacy style' }),
        vennLabels: enumOf('Venn: what each region prints.', VENN_LABEL_KINDS, { default: 'both', plots: 'look', label: 'Venn labels' }),
        vennNames: boolean('Venn: print the set names on the circles; stored only as false.', { default: true, plots: 'look', label: 'Venn names' }),
        vennArea: boolean('Venn: make the circle areas follow the counts; stored only as true.', { default: false, plots: 'data', rule: 'venn.fit', param: 'area', label: 'Venn areas' }),
        top: number('UpSet: show at most this many intersections.', { integer: true, min: 1, max: TOP_MAX, default: UPSET.top, plots: 'data', rule: 'sets.regions', param: 'top', label: 'Top intersections' }),
        minSize: number('UpSet: hide intersections with fewer cells than this.', { integer: true, min: 0, default: UPSET.minSize, plots: 'data', rule: 'sets.regions', param: 'min_size', label: 'Minimum size' }),
        id: string('The panel\'s own id, copied into the stored configuration by the panel manager; the panel ignores it. Not authored.', { transient: true }),
        viewport2D: object('The zoom of a 2D view as Plotly axis ranges; saved by the panel when the user zooms. Not authored.', {}, { open: true, zoom: true, transient: true }),
        controlsVisible: boolean('Whether the panel\'s control strip is shown.', { transient: true })
    },
    normalizer: { name: 'normalizeCountPlot', file: 'static/js/utils/count-plot-model.js' }
};
