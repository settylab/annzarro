/**
 * The rules: what the page computes from a panel's configuration, one entry per transform, and what each reports as a number
 * (design-0100-one-source.md section 5; design-0100-plot-spec.md sections 3 and 11). A rule is the one place that says where a
 * computation is, which keys switch it, and which numbers it makes. Pure: no DOM; the schema generator and the page import it.
 *
 *   id          `<prefix>.<name>`, with the rule's `version` after an `@` wherever an agent sees it (`bin.equal_width@1`)
 *   family      [family, id]: the rule of a menu method; its short line and formula are the page's own words (`wordsOf`, from
 *               VOCABULARY.definitions), so `math` is written only where an agent needs more (which edge is closed, ddof)
 *   math        the rule's math in words; required for a rule that is no menu method
 *   params      a parameter is a key path of the configuration, or DATA (the data decides it); every DATA parameter has an output of the
 *               same name, so a number the data decides cannot be missing from the specification
 *   outputs     name -> `out(kind, {by, at})`: the numbers the rule makes (the table of design-0100-plot-spec.md 11.1 is made from them)
 *   code        `<path>#<symbol>`, where the product computes it (a test resolves it, so a moved function fails instead of a line going stale)
 *   reference   the name of the Python reference function the plot specification's evaluator will hold (written with the evaluator), or
 *   pseudocode  the reason there is none; a rule names one of the two
 */
import { FAMILY_LINKS, definitionOf } from '../../utils/definitions.js';

/** A parameter the data decides: the rule says how, and an output of the same name carries its number. */
// export-unused-ok: the generator and the Node tests read it
export const DATA = '@data';

/** The kinds of an output (design-0100-plot-spec.md 11.3 to 11.5): scalars, lists (cut at 256 entries), a grid (listed up to 1,024 values), a value per cell (never listed). */
// export-unused-ok: the generator and the Node tests read it
export const OUTPUT_KINDS = /^(int|float64|float32|approx|text|grid|(int|float64|text)\[\]|cells:(int32|int64|float32|float64))$/;

/** Who gives the number to the specification: the server's evaluator, or the page that drew it. */
// export-unused-ok: the Node tests and the generator read it
export const OUTPUT_OWNERS = Object.freeze(['server', 'page']);

/**
 * One number a rule reports.
 * @param {string} kind - one of OUTPUT_KINDS
 * @param {{by?: 'server'|'page', at?: string[]}} [where] - `by` the owner (default server); a page output says in `at` what of the window it was computed from
 */
// export-unused-ok: the generator and the Node tests read it
export function out(kind, { by = 'server', at } = {}) {
    if (!OUTPUT_KINDS.test(kind)) throw new Error(`rules.js: '${kind}' is no output kind`);
    if (!OUTPUT_OWNERS.includes(by)) throw new Error(`rules.js: '${by}' is no output owner`);
    if (by === 'page' && !Array.isArray(at)) throw new Error('rules.js: a page output says in `at` what of the window it was computed from');
    return Object.freeze({ kind, by, ...(at ? { at: Object.freeze([...at]) } : {}) });
}

/** A rule at a version. A rule of a menu method may leave `math` out; any other says its math. Exactly one of `reference` and `pseudocode`. */
function rule(version, spec) {
    const { family, math, reference, pseudocode } = spec;
    if (!family && !math) throw new Error('rules.js: a rule that is no menu method states its math');
    if (!reference === !pseudocode) throw new Error(`rules.js: a rule names its reference function or says why it has none, not both and not neither (${math || family})`);
    return Object.freeze({ version, params: {}, outputs: {}, ...spec });
}

/** The rules of one family: `common` fields on each, then the fields of its id. A method the family offers and no rule here is the Node test's to name (rule-coverage). */
function methods(family, common, perId) {
    return Object.entries(perId).map(([id, spec]) => [`${FAMILY_LINKS[family].prefix}.${id}`, rule(1, { family: [family, id], ...common, ...spec, params: { ...common.params, ...spec.params } })]);
}

const OUTSIDE = { outside: 'binning.outside' };
const BIN = { code: 'annzarro/core/binning.py#edges', reference: 'bin_edges' };
const BIN_EDGES = { edges_from: 'binning.edges_from', edges_within: 'binning.edges_within', zero_bin: 'binning.zero_bin' };
const LG = { layer: 'layer', gene: 'gene' };
const STAT = { code: 'annzarro/core/group_statistics.py#value_of', reference: 'group_statistic', outputs: { values: out('float64[]') } };
const SCORE = { params: { input: 'input' }, code: 'annzarro/core/gene_score.py#compute', reference: 'gene_score', outputs: { score: out('cells:float32'), genes_found: out('int') } };
const COUNT = { code: 'static/js/utils/count-plot-model.js#shareValues', reference: 'count_share', outputs: { shares: out('grid') } };
const SCALE = { code: 'annzarro/core/group_statistics.py#scale', reference: 'group_scaling', outputs: { lo: out('float32'), hi: out('float32') } };
const ROW = { code: 'static/js/utils/cell-gene-model.js#rowRule', reference: 'row_step', outputs: { values: out('float64[]') } };
const SHARE = { params: { base: 'value.of' } };
const PIXELS = ['points', 'area_px2'];

/** Every rule by id. */
// export-unused-ok: the generator and the Node tests read it
export const RULES = Object.freeze(Object.fromEntries([
    // ---- the methods of the page's menus (family: where the ids come from, utils/definitions.js FAMILIES)
    ...methods('binning', BIN, {
        equal_width: { math: 'edges = linspace(lo, hi, bins + 1); bin i is [e_i, e_i+1) and the last bin is closed; a value outside the edges takes the end bin under `outside: clamp`, else is left out; lo and hi are the stored range where set, else the least and greatest finite value of the cells the edges are taken from',
            params: { ...OUTSIDE, bins: 'binning.bins', range: 'binning.range', ...BIN_EDGES, lo: DATA, hi: DATA }, outputs: { edges: out('float64[]'), lo: out('float64'), hi: out('float64'), outside: out('int') } },
        equal_count: { math: 'edges are quantiles of the finite values at k / bins (exact order statistics, linearly interpolated); equal edges are merged, so fewer bins may be made',
            params: { ...OUTSIDE, bins: 'binning.bins', ...BIN_EDGES }, outputs: { edges: out('float64[]'), bins_made: out('int'), outside: out('int') } },
        log: { math: 'edges = logspace(log10 lo, log10 hi, bins + 1) over the values above 0; lo and hi are the stored range (above 0) where set, else the least and greatest positive value; values of 0 or less have no bin unless `zero_bin` is on: then the zero bin takes every value at or below 0',
            params: { ...OUTSIDE, bins: 'binning.bins', range: 'binning.range', ...BIN_EDGES, lo: DATA, hi: DATA }, outputs: { edges: out('float64[]'), lo: out('float64'), hi: out('float64'), not_positive: out('int'), outside: out('int') } },
        manual: { math: 'the thresholds t sorted ascending make len(t) + 1 bins, (-inf, t0), [t0, t1), …, [t_last, +inf): the first and last are open, so a finite value is never outside; with `zero_bin`, exact zeros take level @zero first, so len(t) + 2 levels',
            params: { thresholds: 'binning.thresholds', zero_bin: 'binning.zero_bin' }, outputs: { edges: out('float64[]') } },
        categories: { math: 'one bin per distinct value, in sorted order; at most 65,534 levels', params: {}, outputs: { levels: out('text[]'), counts: out('int[]') } }
    }),
    ...methods('group', STAT, {
        zscore_mean: { params: { ...LG, clip: 'clip' } },
        mean: { params: LG },
        mean_vs_rest: { params: LG },
        fraction_of_cells: { params: { ...LG, detect_above: 'detect_above' } },
        mean_expressing: { params: { ...LG, detect_above: 'detect_above' } },
        sum: { params: LG },
        sd: { params: LG, math: 'population SD (ddof 0) from the sums of the group; 0 for a constant group' },
        count: {}
    }),
    ...methods('score', SCORE, {
        zscore_mean: { params: { clip: 'clip', down_weight: 'down_weight' } },
        mean: { params: { down_weight: 'down_weight' } },
        sum: {},
        control_adjusted: { params: { bins: 'bins', controls: 'controls', seed: 'seed' }, outputs: { ...SCORE.outputs, controls_used: out('int') } },
        fraction_of_genes: { params: { detect_above: 'detect_above' } },
        fraction_of_total: {}
    }),
    ...methods('count', COUNT, {
        none: { pseudocode: 'one constant colour for every bar: no number is computed', reference: undefined, code: 'static/js/utils/count-plot-model.js#shareValues', outputs: {} },
        count: { code: 'annzarro/core/cell_grid.py#compute', reference: 'cell_grid', outputs: { counts: out('grid'), cells_counted: out('int') } },
        stat: { params: { stat: 'measure.stat', threshold: 'measure.above' }, code: 'static/js/utils/count-plot-model.js#measureValues', reference: 'count_measure', outputs: { values: out('grid') } },
        'share:all': SHARE, 'share:x': SHARE, 'share:split': SHARE, 'share:row': SHARE, 'share:column': SHARE, 'share:total': SHARE,
        top_level: { code: 'static/js/utils/count-plot-model.js#project', reference: 'count_top_level', outputs: { levels: out('text[]'), level: out('int[]'), share: out('float64[]'), held: out('int[]') } },
        fraction_of_total: { params: { stat: 'measure.stat' }, code: 'static/js/utils/count-plot-model.js#measureValues', reference: 'count_measure', outputs: { values: out('grid') } },
        zscore: { params: { stat: 'measure.stat' }, code: 'static/js/utils/count-plot-model.js#measureValues', reference: 'count_measure', outputs: { values: out('grid') } }
    }),
    ...methods('scale', SCALE, {
        none: { math: 'the identity: the values are drawn as they are', reference: 'group_scaling', outputs: {} },
        var: {}, group: {}, z_groups: {}, z_pooled: {}
    }),
    ...methods('rowStep', ROW, {
        mean: {}, mean_vs_rest: {}, mean_expressing: {}, sum: {}, sd: {},
        zscore_mean: { math: 'the section shows the group mean of the source\'s score `score.zscore_mean`, not a combination of its rows', reference: 'group_statistic' },
        fraction_of_cells: { math: 'the section shows the share of cells expressing at least one up gene: `stat.fraction_of_cells` of the source\'s score `score.fraction_of_genes` at threshold 0', reference: 'group_statistic' },
        count: { math: 'the section shows the size of the group, `stat.count`; no gene is read', reference: 'group_statistic' },
        downMean: { math: 'a source with down genes cannot be combined from its rows: the section shows the group mean of the source\'s score (`score.mean`)', reference: 'group_statistic' }
    }),
    // ---- the other transforms: the keys that switch them name them (`rule` in the descriptors)
    ['subset.rank', rule(1, { math: 'rank key of row r = splitmix64(splitmix64(seed) ^ r); the subset is the n eligible rows (those passing `where`, spread by `balance`) with the smallest keys, in dataset order',
        params: { n: 'subset.n', seed: 'subset.seed', where: 'subset.where', balance: 'subset.balance', part: 'subset.part' },
        outputs: { eligible: out('int'), taken: out('int'), rows: out('cells:int64') }, code: 'annzarro/core/subset.py#select_indices', reference: 'subset_rows' })],
    ['color.log10', rule(1, { math: 'v > f ? log10(v) : log10(f); f = the floor when one is given and above 0 (a floor of 0 or less is ignored), else the least positive value, leaving +Infinity out; with no positive value every colour is missing. The output `floor` is the f used: the given floor when one is set, else the least positive value',
        params: { on: 'log', floor: 'logFloor' }, outputs: { floor: out('float32') }, code: 'static/js/utils/array-stats.js#logColorValues', reference: 'log_color_values' })],
    ['color.domain', rule(1, { math: 'the colour range drawn. Unlocked: the least and greatest finite value of the drawn points (in large mode over all cells), and typed bounds are overwritten, except on the first load, where a typed bound is kept and only a missing one is filled; centred and unlocked: -m, m with m = max(abs(v)). Locked: the typed bounds, a missing end filled from the data (centred: plus and minus the larger absolute limit). `units: data` reads a bound in data units, not as log10. A bound still null after that is the least or greatest value that is not NaN (an infinity is kept; inf, -inf when none). hide_outliers drops points outside the typed bounds, else outside the least and greatest value over ALL points, drawn or not; the range also comes from restoreColorRange and createFilterMask',
        params: { min: 'colorMin', max: 'colorMax', units: 'colorRangeUnits', locked: 'lockColorRange', center: 'centeringActive', hide_outliers: 'hideOutliers', lo: DATA, hi: DATA },
        outputs: { lo: out('float32'), hi: out('float32') }, code: 'static/js/panels/plot-utilities/panel-ui-update.js#updateColorSliderUI', reference: 'color_domain' })],
    ['points.drop', rule(1, { math: 'a point is not drawn when its x, y or z is missing (z only when a z axis is set), when hide_nan is on and its colour is missing, or, with hide_outliers, when a numerical colour is below colorMin or above colorMax (else the least and greatest over all points; a NaN colour is never an outlier). The counts are exclusive: each hidden point is counted once, under its first reason in that order (the page also keeps non-exclusive counts, which count a point hidden for another reason too)',
        params: { hide_nan: 'hideNaN', hide_outliers: 'hideOutliers', min: 'colorMin', max: 'colorMax' }, outputs: { drawn: out('int'), no_xyz: out('int'), no_color: out('int'), outliers: out('int') }, code: 'static/js/panels/plot-utilities/plot-make.js#createFilterMask', reference: 'drawn_points' })],
    ['draw.order', rule(1, { math: 'a stable ascending sort of the points by abs(v) when centred, when the colour map is RdBu, Picnic or Bluered, or when the range is empty or not finite; otherwise by the value normalised to [min, max] and clamped to 0 and 1 (the range is colorMin, colorMax, else the finite least and greatest); a non-finite value first; ties keep point order; a 3D plot is not sorted. The strongest colour lies on top',
        params: { by_color: 'sortByColor' }, outputs: { order: out('cells:int64') }, code: 'static/js/panels/plot-utilities/plot-make.js#colorSortOrder', reference: 'draw_order' })],
    ['table.filter', rule(2, { math: 'a row passes when the filter builder\'s group passes it: AND needs every filled criterion and every group to pass; OR needs one filled criterion or group to pass, and passes when nothing is filled; a nested group of another logic passes every row. A criterion\'s type column (its conditions, tag strip and the value list of Equals) is the first column whose title is its data or whose key is its origData, and the cells tested are the last column whose title is its data (the type column itself when no title matches); a criterion on an unknown column, or a condition the column\'s type lacks, is skipped without a word. A cell is read as text (a null is the empty text) and a number condition reads the empty text as 0. An empty value is unfilled only for a typed box (starts, contains, greater than, between, a typed Equals); Equals and Not on a list of the column\'s values treat a saved empty value as filled: it means "is empty". A date condition compares days: a cell\'s leading YYYY-MM-DD (separators -, / or ., a time part dropped as written, no time zone) against a typed YYYY-MM-DD; Between includes both days; a cell with no real day matches none of them, and a typed value that is not a real day leaves the condition unfilled. A criterion whose saved value is there and is not a list (null, a text), on a column the table has and of a condition its type has, makes the build throw: the page clears the whole filter, says so, and every row passes. The live search text (`search`, `regex`, `smart`, `case_insensitive`: regular expression, smart word match, case folding) is DataTables\' own and is NOT computed by the reference (design section 6: pseudocode); the reference gives the rows the conditions pass. A plot draws the passing rows in full and the others grey, or leaves them out under `remove`',
        params: { conditions: 'searchBuilderConfig', search: 'searchText', regex: 'searchRegex', smart: 'searchSmart', case_insensitive: 'searchCaseInsensitive', remove: 'removeNonTableEntries' },
        outputs: { passing: out('int'), rows: out('cells:int64') }, code: 'static/js/panels/table-utilities/table-data.js#initializeDataTable', reference: 'table_rows' })],
    ['point.auto_size', rule(1, { math: 'a function of the point count and the plot area in px²', params: { auto: 'autoPointSize', size: 'pointSize' },
        outputs: { size: out('float64', { by: 'page', at: PIXELS }) }, code: 'static/js/utils/point-style.js#autoPointStyle', pseudocode: 'depends on the window' })],
    ['point.auto_opacity', rule(1, { math: 'a function of the point count, the point size and the plot area in px²', params: { auto: 'autoPointOpacity', opacity: 'pointOpacity' },
        outputs: { opacity: out('float64', { by: 'page', at: PIXELS }) }, code: 'static/js/utils/auto-opacity.js#autoOpacity', pseudocode: 'depends on the window' })],
    ['groups.build', rule(1, { math: 'the group of a cell is the joint level of the factors, in order (a key of one level id per factor, the first factor slowest), named by the level names joined with `separator`; a group with fewer cells than `small.threshold` is small: `small.mode` keep leaves it, collect joins the small groups in one group `@small` placed last, hide leaves their cells in no group (`@small` is a group key; the level `@other` is a different thing, the factor\'s own level for categories not listed under `rest`); `visible` lists the groups shown. The reference starts from per-factor level codes, which the evaluator makes (a bin index for a binned factor, the position in the level list for a categorical one); `codes` is int32 with -1 for a cell in no group, where the product returns uint8 (255) or uint16 (65535)',
        params: { partitionings: 'partitionings', separator: 'separator', small: 'small', visible: 'visible', unticked: 'unticked', ticked: 'ticked', fixed: 'fixed', levels: 'levels', rest: 'rest' },
        outputs: { groups: out('text[]'), sizes: out('int[]'), cells_grouped: out('int'), codes: out('cells:int32') }, code: 'annzarro/core/cell_groups.py#_resolve', reference: 'group_cells' })],
    ['signature.genes', rule(1, { math: 'names are matched to the var index; a gene in both lists counts as up; down genes weigh gene by gene (their signs flipped, all genes averaged) or side by side (mean of up minus mean of down)',
        params: { genes: 'genes', down: 'down' }, outputs: { found: out('int'), missing: out('int'), duplicated: out('int') },
        code: 'annzarro/core/gene_score.py#_resolve_names', reference: 'resolve_genes' })],
    ['order.levels', rule(1, { math: 'categories keep the level order, or are ordered by height or size (`sort`), reversed on request; Cell-Gene groups are ordered by their size under `sort_groups`',
        params: { sort: 'sort', reverse: 'reverse', sort_reverse: 'sortReverse', set_order: 'setOrder', sort_groups: 'sortGroups', group_order: 'order', factor_by: 'order.by', factor_reverse: 'order.reverse' }, outputs: { levels: out('text[]') },
        code: 'static/js/utils/count-plot-model.js#axisOrder', reference: 'level_order' })],
    ['grid.counts', rule(1, { math: 'a dense count of the cells per combination of levels, mixed radix, the first axis slowest; `mode` says which inputs are read',
        params: { mode: 'mode', unticked: 'unticked', ticked: 'ticked', fixed: 'fixed', levels: 'levels', rest: 'rest' }, outputs: { counts: out('grid'), cells_counted: out('int'), cells_shown: out('int') }, code: 'annzarro/core/cell_grid.py#compute', reference: 'cell_grid' })],
    ['count.range', rule(1, { math: 'the colour scale\'s bounds: a fixed Min and Max are the limits; a lone limit takes the other end from the data\'s range (a limit past the data\'s end takes the other with it); a numeric Center is the scale\'s midpoint (Plotly zmid); a z-score colour (`value.kind` measure AND `measure.stat` zscore: the reference\'s `diverging`; a count colour is not diverging even where a 3D height reads the measure) with no Center has the midpoint 0 in a heatmap, a 2D histogram and 3D bars only (`mode` hist2d or heatmap, or `view` 3d; density, UpSet and pie pass no fallback); unset: the scale is automatic over the drawn values',
        params: { min: 'color.min', max: 'color.max', center: 'color.center', mode: 'mode', view: 'view', kind: 'value.kind', stat: 'measure.stat', lo: DATA, hi: DATA }, outputs: { lo: out('float64'), hi: out('float64'), mid: out('float64') },
        code: 'static/js/panels/cell-count/colour.js#scaleKeys', reference: 'count_range' })],
    ['density.kde', rule(1, { math: 'sigma is a sample SD (ddof 1) of the values. The product\'s core computes a range that runs from the 0.001 to the 0.999 quantile padded by 3 times the raw Scott bandwidth sigma × n^(-1/(d+4)), with no adjust and no floor. The page smooths with h = adjust × that bandwidth, at least 1.5 grid steps, a Gaussian product kernel over the counts; `bandwidth` is the page\'s h',
        params: { adjust: 'adjust', scale: 'scale', n: DATA, sigma: DATA, bandwidth: DATA },
        outputs: { n: out('int'), sigma: out('float64'), bandwidth: out('float64'), density: out('approx') }, code: 'static/js/utils/kde.js#bandwidthOf', reference: 'density_bandwidth' })],
    ['bar.height', rule(1, { math: 'a bar\'s height (3D) is the count, a share of a base, or a statistic of the measure, as `height` names it; absent: what the colour shows; in a flat bar or histogram the arrangement `fill` makes the height the share of the x level',
        params: { height: 'height', arrangement: 'arrangement' }, outputs: { values: out('grid') }, code: 'static/js/utils/count-plot-model.js#heightValues', reference: 'bar_height' })],
    ['sets.regions', rule(1, { math: 'a cell is in each set whose condition it meets; a region is one combination of sets; an UpSet plot lists the intersections by `sort`, at most `top`, with at least `min_size` cells',
        params: { sets: 'sets', top: 'top', min_size: 'minSize' }, outputs: { region_sizes: out('int[]'), in_no_set: out('int') }, code: 'static/js/utils/set-plot-model.js#setPlotModel', reference: 'set_regions' })],
    ['venn.fit', rule(1, { math: 'circle areas are fitted to the set sizes and overlaps (`area`), and the fit\'s error is reported',
        params: { area: 'vennArea' }, outputs: { areas: out('float64[]', { by: 'page', at: PIXELS }), error: out('float64', { by: 'page', at: PIXELS }) },
        code: 'static/js/utils/venn-euler.js#intersectionArea', pseudocode: 'the fit is the page\'s own code; no reference function' })],
    ['cellgene.range', rule(1, { math: 'the colour range of the genes\' bar: the least and greatest value that is not NaN over the rows drawn, Min and Max where set, symmetric about Center where set, 0 and 1 when an end is not finite, never empty (lo - 0.5, lo + 0.5); Min, Max and Center apply to the genes\' bar only, a section\'s own bar takes none. The size and height keys (`dot_min`, `dot_max`, `height_limits`) set the dot and bar ranges in the same way; the reference function computes the colour range only and does not take them',
        params: { limits: 'limits', center: 'center', dot_min: 'dotMin', dot_max: 'dotMax', height_limits: 'heightLimits', lo: DATA, hi: DATA },
        outputs: { lo: out('float32'), hi: out('float32') }, code: 'static/js/panels/cell-gene/draw.js#colourRange', reference: 'color_range' })],
    ['cellgene.cluster', rule(1, { math: 'hierarchical clustering (nearest-neighbour chain) of the rows and of the groups with the stored linkage and distance; the order is the leaves of the tree',
        params: { cluster: 'cluster' }, outputs: { order: out('text[]', { by: 'page', at: [] }) }, code: 'static/js/utils/hclust.js#clusterRows', pseudocode: 'the order is the page\'s in 0.10.0 (Q35); a reference function follows' })],
    ['cellgene.boxes', rule(1, { math: 'one box per gene or group over its groups or cells (`boxes`, `cells`): linear quantiles, whiskers at 1.5 IQR (or the range under `look.whiskers`), a histogram and the outliers drawn and not drawn (the page asks for max(rows, groups, 20) extremes); `mode` box, violin or swarm draws them. The page\'s oracle is box-summary.js; annzarro/core/group_boxes.py computes the same',
        params: { mode: 'mode', boxes: 'boxes', cells: 'cells' },
        outputs: { n: out('int'), n_no_value: out('int'), n_zero: out('int'), n_below: out('int'), n_above: out('int'), min: out('float64'), lower: out('float64'), q1: out('float64'), median: out('float64'), q3: out('float64'), upper: out('float64'), max: out('float64'), mean: out('float64'), sd: out('float64'), hist: out('int[]'), low: out('float64'), high: out('float64'), outliers: out('float64[]'), not_drawn: out('int') },
        code: 'static/js/utils/box-summary.js#summarize', reference: 'box_summary' })]
]));

/** The rule ids, in registry order. */
// export-unused-ok: the generator and the Node tests read it
export const RULE_IDS = Object.freeze(Object.keys(RULES));

/**
 * The words of a rule that is a menu method: the page's own short line, formula and notes (VOCABULARY.definitions, through definitionOf). Null for any other rule.
 * @param {string} id - a rule id
 */
// export-unused-ok: the generator and the Node tests read it
export function wordsOf(id) {
    const r = RULES[id];
    if (!r) throw new Error(`rules.js: no rule ${id}`);
    if (!r.family) return null;
    const { short, formula, notes } = definitionOf(...r.family);
    return { short, formula, notes };
}

/** The id of the rule of a menu method, `bin.equal_width` for ('binning', 'equal_width'). */
// export-unused-ok: the generator and the Node tests read it
export const methodRuleId = (family, id) => `${FAMILY_LINKS[family].prefix}.${id}`;
