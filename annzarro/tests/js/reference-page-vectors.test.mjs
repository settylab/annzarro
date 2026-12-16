/**
 * The page's own colour and drawing numbers as a shared vector file, for the Python reference functions of the plot
 * specification (annzarro/agent/plotspec/reference/page.py): log colour (`logColorValues`), the colour domain
 * (`updateColorSliderUI`, with the filter masks and the fallback of plot-make.js), the points not drawn
 * (`createFilterMask`), the draw order (`colorSortKey`, `colorSortOrder`), a colour bar's range (`colourBars`) and a
 * categorical colour column's colours (`processCategories`). Every number is written by the page's own code.
 * annzarro/tests/agent/plotspec/test_reference_page.py holds the reference to annzarro/tests/data/reference_page_vectors.json.
 *
 * Stand-ins, all named. WRITER GLUE (copied or rebuilt here, not the page's own code): (1) jQuery and the colour controls
 * are an empty fake (no control is found, so only the settings are written, which is what the domain is read from);
 * (2) the colour domain's sequence in `domainOf`: `restoreColorRange` (called by cell-plot.js and gene-plot.js before the
 * plot), `createFilterMask`, `applyFilterMask` (which `createPlot` skips when the mask drops nothing: the same data comes
 * out) and `updateColorSliderUI`, which `createPlot` runs in this order; (3) plot-make.js fills a bound left null from the
 * drawn colours inside `createPlot`, a function that needs a page: `domainOf` and `tableBounds` RUN the guarded text of
 * those lines (`new Function` over the same constants the test below finds in the source), so the fallback is not a second
 * copy; the test 'the glue is still what plot-make.js does' asserts each form occurs in createPlot exactly once, that every
 * updateColorSliderUI call of createPlot is one of them, and the calls in this order; (4) `colourRange` of draw.js is not exported: it is read through `colourBars`, which calls it.
 * Everything else is the page's own function, called.
 * `null` as a colour is the one input the page never sees (its loaders turn it to NaN): its cases record what the
 * page's fallback does with it, so the reference equals the page code and not only the page's data.
 *
 * NaN is written as "__nan__", infinities as "__inf__" and "__-inf__" (a JSON file has neither).
 * Rewrite the file after a deliberate change with `UPDATE_VECTORS=1 node --test annzarro/tests/js/reference-page-vectors.test.mjs`.
 * Level L3 (not in an L1 manifest).
 *
 * Run:  node --test annzarro/tests/js/reference-page-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = {
    createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, appendChild() {}, setAttribute() {} }),
    getElementById: () => null, addEventListener() {}, dispatchEvent() {}, querySelectorAll: () => []
};
globalThis.Plotly = new Proxy({}, { get: () => () => Promise.resolve() });
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });
// a control that is not there: jQuery(container).find(selector) is an empty set
const none = { length: 0, val() { return none; }, attr() { return none; }, data() { return none; }, prop() { return none; }, text() { return none; }, html() { return none; }, css() { return none; }, addClass() { return none; }, removeClass() { return none; }, toggleClass() { return none; }, off() { return none; }, on() { return none; }, each() { return none; }, find() { return none; }, closest() { return none; }, parent() { return none; }, show() { return none; }, hide() { return none; }, remove() { return none; } };
globalThis.jQuery = () => none;

const { DataManager } = await import('../../../static/js/data-manager.js');
void DataManager;
const { logColorValues, arrayMin, arrayMax, restoreColorRange } = await import('../../../static/js/utils/array-stats.js');
const { updateColorSliderUI } = await import('../../../static/js/panels/plot-utilities/panel-ui-update.js');
const { createFilterMask, applyFilterMask, colorSortOrder, colorSortKey, colorSortApplies } = await import('../../../static/js/panels/plot-utilities/plot-make.js');
const { processCategories, isLegendProxy } = await import('../../../static/js/panels/plot-utilities/plot-make-helper.js');
const { colourBars } = await import('../../../static/js/panels/cell-gene/draw.js');
const { DIVERGING_SCALES } = await import('../../../static/js/utils/color-scales.js');
const { categoricalColours } = await import('../../../static/js/utils/categorical-colours.js');
const { generateDiscreteColors, groupColours } = await import('../../../static/js/panels/plot-utilities/colors.js');
const { GROUP_COLOURS } = await import('../../../static/js/utils/categories.js');

const FILE = new URL('../data/reference_page_vectors.json', import.meta.url);
const SOURCE = new URL('../../../static/js/panels/plot-utilities/plot-make.js', import.meta.url);

const NAN = NaN, INF = Infinity;
const f32 = (a) => Array.from(Float32Array.from(a));
/** A number as the file holds it. */
const enc = (v) => {
    if (typeof v === 'number') return Number.isNaN(v) ? '__nan__' : v === INF ? '__inf__' : v === -INF ? '__-inf__' : v;
    if (v === undefined) return null;
    if (ArrayBuffer.isView(v)) return Array.from(v, enc);
    if (Array.isArray(v)) return v.map(enc);
    if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, enc(x)]));
    return v;
};
/** A deterministic sequence of small integers (a linear congruential generator), for the cases with ties. */
const lcg = (n, mod, seed = 12345) => { let s = seed; return Array.from({ length: n }, () => { s = (s * 1103515245 + 12345) % 2147483648; return s % mod; }); };

// ---- log colour: logColorValues ------------------------------------------------------------------------------------------

const LOG_CASES = [
    { case: 'zeros and negatives are at the floor, the floor is the least positive value', values: [0, 1, 10, 100, -5, 0.5], floor: null },
    { case: 'a floor given: values at or below it, and at it, are at log10(floor)', values: [0, 0.001, 0.01, 0.1, 1, 10], floor: 0.01 },
    { case: 'a floor that is not positive is ignored', values: [2, 4, 0, 8], floor: 0 },
    { case: 'a negative floor is ignored', values: [2, 4, 0, 8], floor: -1 },
    { case: 'missing values stay missing, infinities', values: [NAN, 3, INF, -INF, 0, 30], floor: null },
    { case: 'nothing positive: no floor, every value missing', values: [0, -1, NAN, 0], floor: null },
    { case: 'only +Infinity is positive: it is no floor', values: [INF, INF, 0], floor: null },
    { case: 'float32 values (a gene score), no floor', values: f32([0, 0.1, 0.7, 1e-7, 3.3, 250.5, 0]), floor: null },
    { case: 'float32 values with a floor', values: f32([0, 0.1, 0.7, 1e-7, 3.3, 250.5]), floor: 0.5 },
    { case: 'a floor above every value', values: [1, 2, 3], floor: 10 },
    { case: 'a single positive value', values: [0, 0, 7], floor: null },
    { case: 'an empty column', values: [], floor: null }
];
const logVectors = () => LOG_CASES.map((c) => ({ ...c, out: logColorValues(c.values, c.floor) }));

// ---- the points not drawn: createFilterMask ------------------------------------------------------------------------------

/** A case's z column is read when the settings name a z axis (`zSetting`, true by default when there is a z column). */
const drawnRun = (c) => {
    const n = c.x.length;
    const data = { entities: 'cells', cells: Array.from({ length: n }, (_, i) => `c${i}`), x: { values: c.x }, y: { values: c.y },
        colorType: c.kind ?? 'numerical', color: c.color ?? null, tableEntities: null, tableFilterMask: null };
    if (c.z) data.z = { values: c.z };
    const settings = { tableFilter: 'none', z: c.z && c.zSetting !== false ? 'z' : null, hideNaN: !!c.hideNaN, hideOutliers: !!c.hideOutliers,
        colorMin: c.colorMin ?? null, colorMax: c.colorMax ?? null };
    return createFilterMask(data, settings);
};
const DRAWN_CASES = [
    { case: 'nothing missing', x: [0, 1, 2, 3], y: [0, 1, 2, 3], color: [1, 2, 3, 4] },
    { case: 'x, y and z missing in their ways: null, NaN, empty text; Infinity and a label are values', x: [0, null, NAN, '', INF, 'g'], y: [0, 1, 2, 3, undefined, 5], z: [1, 1, 1, 1, 1, NAN], color: [1, 2, 3, 4, 5, 6] },
    { case: 'a z column that no z setting reads is not looked at', x: [0, 1, 2], y: [0, 1, 2], z: [NAN, NAN, NAN], zSetting: false, color: [1, 2, 3] },
    { case: 'hide NaN drops a missing colour; Infinity is a colour', x: [0, 1, 2, 3, 4], y: [0, 1, 2, 3, 4], color: [1, NAN, INF, -INF, NAN], hideNaN: true },
    { case: 'a missing colour stays when hide NaN is off', x: [0, 1, 2], y: [0, 1, 2], color: [1, NAN, 3] },
    { case: 'a point with no x and no colour is counted once, as no x', x: [0, NAN, 2, 3], y: [0, 1, 2, 3], color: [1, NAN, NAN, 4], hideNaN: true },
    { case: 'hide outliers, bounds typed: drops below Min and above Max, keeps NaN and the bounds', x: [0, 1, 2, 3, 4, 5], y: [0, 1, 2, 3, 4, 5], color: [-1, 0, 5, 10, 11, NAN], hideOutliers: true, colorMin: 0, colorMax: 10 },
    { case: 'hide outliers, one bound typed: the other is the data\'s', x: [0, 1, 2, 3], y: [0, 1, 2, 3], color: [-4, 2, 6, 9], hideOutliers: true, colorMin: 0 },
    { case: 'hide outliers, no bound: the data range, nothing dropped', x: [0, 1, 2, 3], y: [0, 1, 2, 3], color: [-4, 2, 6, 9], hideOutliers: true },
    { case: 'hide outliers with an infinite colour: the bound is infinite', x: [0, 1, 2, 3], y: [0, 1, 2, 3], color: [-4, INF, 6, 9], hideOutliers: true },
    { case: 'hide outliers and hide NaN and a missing y: each point under its first reason', x: [0, 1, 2, 3, 4, 5], y: [0, NAN, 2, 3, 4, 5], color: [1, 50, NAN, 99, 3, -50], hideNaN: true, hideOutliers: true, colorMin: 0, colorMax: 10 },
    { case: 'a colour column that is not a list draws every point', x: [0, 1], y: [0, 1], color: null, hideNaN: true, hideOutliers: true },
    { case: 'categorical colour: hide NaN drops null, NaN, empty text and "nan" in any case', kind: 'categorical', x: [0, 1, 2, 3, 4, 5, 6], y: [0, 1, 2, 3, 4, 5, 6], color: ['a', null, NAN, '', 'nan', 'NaN', 'b'], hideNaN: true },
    { case: 'categorical colour: hide outliers does nothing', kind: 'categorical', x: [0, 1, 2], y: [0, 1, 2], color: ['a', 'b', null], hideOutliers: true, colorMin: 0, colorMax: 1 },
    { case: 'no point at all', x: [], y: [], color: [] },
    { case: 'hide outliers, bound from all colours, also one of a point with no x: no outlier', x: [0, NAN, 2, 3], y: [0, 1, 2, 3], color: [1, 100, 3, 4], hideOutliers: true },
    { case: 'hide outliers, Min typed, Max from all colours, also one of a point with no x', x: [0, NAN, 2, 3], y: [0, 1, 2, 3], color: [1, 100, 3, 4], hideOutliers: true, colorMin: 2 },
    { case: 'hide outliers, no bound, the extreme is on a point with no y and no z', x: [0, 1, 2, 3], y: [0, 1, NAN, 3], z: [1, 1, 1, NAN], color: [1, 2, -90, 90], hideOutliers: true },
    { case: 'hide outliers with typed bounds: infinite colours are outside them', x: [0, 1, 2, 3], y: [0, 1, 2, 3], color: [INF, -INF, 3, NAN], hideOutliers: true, colorMin: 0, colorMax: 5 },
    { case: 'hide outliers, only Max typed, an infinite colour below it', x: [0, 1, 2, 3], y: [0, 1, 2, 3], color: [-INF, 1, 9, 2], hideOutliers: true, colorMax: 5 },
    { case: 'hide outliers, hide NaN, infinite colours and a missing colour', x: [0, 1, 2, 3, 4], y: [0, 1, 2, 3, 4], color: [INF, -INF, NAN, 4, 20], hideOutliers: true, hideNaN: true, colorMin: 0, colorMax: 10 }
];
const drawnVectors = () => DRAWN_CASES.map((c) => {
    const r = drawnRun(c);
    const ex = r.filterStats.exclusive ?? { coords: 0, nan: 0, outliers: 0 };
    return { ...c, out: { mask: r.indexMask === null ? [] : r.indexMask.map(Boolean), drawn: r.filterStats.total - r.filterStats.filtered,
        no_xyz: ex.coords, no_color: ex.nan, outliers: ex.outliers, color_nan: r.filterStats.colorNaN, color_outliers: r.filterStats.colorOutliers } };
});

// ---- the colour domain: updateColorSliderUI, with the masks before it and the fallback after it --------------------------------

/**
 * WRITER GLUE. plot-make.js, createPlot: a bound still null after updateColorSliderUI is the min or max of the drawn colours
 * that are not NaN. The page has this block twice (the table branch, then the plain numerical branch). The text below is
 * what is guarded, as ONE string per form (each occurs once), AND the text `domainOf` and `tableBounds` RUN (through
 * `new Function`, with the page's arrayMin and arrayMax): there is no second copy to drift.
 */
const SLIDER_CALL = 'updateColorSliderUI(container, filteredData, settings, id, isFirstLoad); ';
const FALLBACK_READ = 'let cmin = settings.colorMin; let cmax = settings.colorMax; ';
const FALLBACK_COMMENT = '// If either setting is not defined (i.e. null or undefined), compute valid values and update only the missing one. ';
const FALLBACK_IF = 'if (cmin == null || cmax == null) { const validValues = filteredData.color.filter(v => !isNaN(v)); '
    + 'if (cmin == null) { cmin = arrayMin(validValues); } if (cmax == null) { cmax = arrayMax(validValues); } } ';
const FALLBACK_BLOCK = SLIDER_CALL + FALLBACK_READ + FALLBACK_COMMENT + FALLBACK_IF;
const FALLBACK_FORMS = [FALLBACK_BLOCK + '// Common colorbar settings for table entities', FALLBACK_BLOCK + 'baseTrace.marker.cmin = cmin;'];
/** The guarded fallback, run: what follows the call, without the comment (a comment would swallow the one-line text). */
const fallbackOf = new Function('settings', 'filteredData', 'arrayMin', 'arrayMax', `${FALLBACK_READ}${FALLBACK_IF}return { lo: cmin, hi: cmax };`);
/** WRITER GLUE. The table branch's outlier bounds (createPlot), over the colours that are not NaN. */
const TABLE_BOUNDS_DECLS = 'const cmin = settings.colorMin ?? arrayMin(filteredData.color.filter(v => !isNaN(v))); '
    + 'const cmax = settings.colorMax ?? arrayMax(filteredData.color.filter(v => !isNaN(v))); ';
const TABLE_BOUNDS = TABLE_BOUNDS_DECLS + 'if (colorVal < cmin || colorVal > cmax) {';
const tableBoundsOf = new Function('settings', 'filteredData', 'arrayMin', 'arrayMax', `${TABLE_BOUNDS_DECLS}return { lo: cmin, hi: cmax };`);
const tableBounds = (c) => tableBoundsOf({ colorMin: c.colorMin ?? null, colorMax: c.colorMax ?? null }, { color: c.values }, arrayMin, arrayMax);
const BOUNDS_CASES = [
    { case: 'no bound typed: the min and max of what is not NaN', values: [3, -1, NAN, 5] },
    { case: 'both typed', values: [3, -1, 5], colorMin: 0, colorMax: 2 },
    { case: 'Min typed as 0 is typed', values: [3, -1, 5], colorMin: 0 },
    { case: 'only Max typed', values: [3, -1, 5], colorMax: 4 },
    { case: 'nothing but NaN: Infinity and -Infinity', values: [NAN, NAN] },
    { case: 'infinities are values', values: [-INF, 2, INF] },
    { case: 'float32 values', values: f32([0.1, 0.7, -0.3]) },
    { case: 'no value', values: [] }
];
const boundsVectors = () => BOUNDS_CASES.map((c) => ({ ...c, out: tableBounds(c) }));
const domainOf = (c) => {
    const n = c.values.length;
    const x = c.x ?? Array.from({ length: n }, (_, i) => i), y = c.y ?? x;
    const data = { entities: 'cells', cells: x.map((_, i) => `c${i}`), x: { values: x }, y: { values: y }, colorType: 'numerical',
        color: c.values.slice(), tableEntities: null, tableFilterMask: null };
    const config = { colorMin: c.colorMin ?? null, colorMax: c.colorMax ?? null, color: { log: !!c.log }, lockColorRange: !!c.locked,
        centeringActive: !!c.center, hideNaN: !!c.hideNaN, hideOutliers: !!c.hideOutliers, tableFilter: 'none', z: null };
    if (c.units) config.colorRangeUnits = c.units;
    if (c.lockedLimits) config.colorLockedLimits = c.lockedLimits.slice();
    const settings = restoreColorRange(config);
    const { indexMask } = createFilterMask(data, settings);
    const filtered = applyFilterMask(data, indexMask);
    updateColorSliderUI({}, filtered, settings, 'p', !!c.firstLoad);
    return fallbackOf(settings, filtered, arrayMin, arrayMax);
};
const DOMAIN_CASES = [
    { case: 'the data\'s min and max', values: [3, -1, 2, NAN, 5] },
    { case: 'infinities and NaN are not in the domain', values: [1, INF, -INF, 4, NAN] },
    { case: 'a constant column', values: [2, 2, 2] },
    { case: 'float32 values', values: f32([0.1, 0.7, -0.3, 2.2, 1e-7]) },
    { case: 'unlocked: typed bounds are the data\'s again', values: [0, 1, 2, 3], colorMin: 1, colorMax: 2 },
    { case: 'locked, both bounds', values: [0, 1, 2, 3], colorMin: 0.5, colorMax: 8, locked: true },
    { case: 'locked, only Min', values: [0, 1, 2, 3], colorMin: 0.5, locked: true },
    { case: 'locked, only Max', values: [0, 1, 2, 3], colorMax: 8, locked: true },
    { case: 'locked, no bound', values: [0, 1, 2, 3], locked: true },
    { case: 'first load keeps the bounds given and fills a missing one', values: [0, 1, 2, 3], colorMin: 1, firstLoad: true },
    { case: 'first load, both given', values: [0, 1, 2, 3], colorMin: -4, colorMax: 9, firstLoad: true },
    { case: 'centred: plus and minus the largest |v|', values: [-3, 1, 2, NAN], center: true },
    { case: 'centred, the largest is positive', values: [-1, 0.5, 6], center: true },
    { case: 'centred, all zero', values: [0, 0, 0], center: true },
    { case: 'centred with an infinity', values: [-1, 2, INF], center: true },
    { case: 'centred, float32', values: f32([-0.3, 0.1, 2.2]), center: true },
    { case: 'centred and locked: plus and minus the larger |limit|', values: [-3, 1, 2], colorMin: -1, colorMax: 5, locked: true, center: true },
    { case: 'centred and locked, only Max typed: Min is the data\'s low end', values: [-3, 1, 2], colorMax: 1, locked: true, center: true },
    { case: 'centred and locked, no bound: the larger |end| of the data', values: [-3, 1, 2], locked: true, center: true },
    { case: 'locked and centred with limits kept, Center off: the limits come back', values: [-3, 1, 2], colorMin: -5, colorMax: 5, locked: true, lockedLimits: [-1, 4] },
    { case: 'locked, Center off, a kept Min only', values: [-3, 1, 2], colorMin: -5, colorMax: 5, locked: true, lockedLimits: [null, 4] },
    { case: 'Log: the bounds in data units are read as log10', values: [0, 1, 2, 3], log: true, units: 'data', colorMin: 10, colorMax: 1000, locked: true },
    { case: 'Log, bounds in drawn units (a view saved before the marker)', values: [0, 1, 2, 3], log: true, colorMin: 1, colorMax: 3, locked: true },
    { case: 'Log, Min of 0 has no log: it is the data\'s low end', values: [0, 1, 2, 3], log: true, units: 'data', colorMin: 0, colorMax: 100, locked: true },
    { case: 'Log, Max at or below 0 is refused: it is the data\'s high end', values: [0, 1, 2, 3], log: true, units: 'data', colorMin: 1, colorMax: -3, locked: true },
    { case: 'Log, locked and centred: the larger |limit| of the log10 limits', values: [-1, 1, 2], log: true, units: 'data', colorMin: 0.1, colorMax: 100, locked: true, center: true },
    { case: 'Log with kept limits and Center off', values: [-1, 1, 2], log: true, colorMin: -2, colorMax: 2, locked: true, lockedLimits: [0.1, 1000] },
    { case: 'no finite value: the fallback is min and max of what is not NaN (empty: Infinity, -Infinity)', values: [NAN, NAN] },
    { case: 'only infinities: the fallback keeps them', values: [INF, INF, NAN] },
    { case: 'no finite value and one bound typed', values: [NAN, NAN], colorMin: 2 },
    { case: 'hide outliers, locked bounds: the bounds stay, the outliers are not drawn', values: [-5, 1, 2, 50], colorMin: 0, colorMax: 10, locked: true, hideOutliers: true },
    { case: 'hide outliers, unlocked with typed bounds: the domain is the drawn points\'', values: [-5, 1, 2, 50], colorMin: 0, colorMax: 10, hideOutliers: true },
    { case: 'hide outliers, no bound: nothing dropped', values: [-5, 1, 2, 50], hideOutliers: true },
    { case: 'hide outliers, centred and locked', values: [-5, 1, 2, 50], colorMin: -1, colorMax: 3, locked: true, center: true, hideOutliers: true },
    { case: 'a point with no x is not drawn, so its colour is not in the domain', values: [1, 100, 3], x: [0, NAN, 2] },
    { case: 'the fallback reads the drawn colours: a point with no x is not in it, NaN drawn and 5 not drawn: Infinity, -Infinity', values: [NAN, 5], x: [0, NAN] },
    { case: 'the fallback reads the drawn colours: an infinity drawn and 5 not drawn: Infinity, Infinity', values: [INF, 5], x: [0, NAN] },
    { case: 'hide NaN leaves the domain as it is (NaN is not in it)', values: [1, NAN, 3], hideNaN: true },
    { case: 'a drawn point with no y and the outlier rule: bounds from all colours', values: [1, 9, 3, -40], y: [0, 1, NAN, 3], colorMin: 0, colorMax: 8, locked: true, hideOutliers: true },
    // centred and locked domains on a first load, each alone and together
    { case: 'centred, first load, typed bounds wider than the data: the data\'s symmetric range, the bounds are not kept', values: [-3, 1, 2], colorMin: -5, colorMax: 5, center: true, firstLoad: true },
    { case: 'centred, first load, typed bounds narrower than the data', values: [-3, 1, 2], colorMin: -1, colorMax: 1, center: true, firstLoad: true },
    { case: 'centred, first load, no bound', values: [-3, 1, 2], center: true, firstLoad: true },
    { case: 'locked, first load, both bounds typed', values: [0, 1, 2, 3], colorMin: 0.5, colorMax: 8, locked: true, firstLoad: true },
    { case: 'locked, first load, only Max typed', values: [0, 1, 2, 3], colorMax: 8, locked: true, firstLoad: true },
    { case: 'locked, first load, no bound', values: [0, 1, 2, 3], locked: true, firstLoad: true },
    { case: 'locked, first load, kept limits and Center off', values: [-3, 1, 2], colorMin: -5, colorMax: 5, locked: true, firstLoad: true, lockedLimits: [-1, 4] },
    { case: 'centred and locked, first load, both bounds typed', values: [-3, 1, 2], colorMin: -1, colorMax: 5, locked: true, center: true, firstLoad: true },
    { case: 'centred and locked, first load, only Min typed', values: [-3, 1, 2], colorMin: -4, locked: true, center: true, firstLoad: true },
    { case: 'centred and locked, first load, no bound', values: [-3, 1, 2], locked: true, center: true, firstLoad: true },
    { case: 'centred and locked, first load, kept limits', values: [-3, 1, 2], colorMin: -2, colorMax: 2, locked: true, center: true, firstLoad: true, lockedLimits: [-1, 4] },
    { case: 'centred, locked, first load, hide outliers', values: [-5, 1, 2, 50], colorMin: -1, colorMax: 3, locked: true, center: true, firstLoad: true, hideOutliers: true },
    { case: 'first load, unlocked, hide outliers, typed bounds: bounds kept, outliers not drawn', values: [-5, 1, 2, 50], colorMin: 0, colorMax: 10, firstLoad: true, hideOutliers: true },
    // Log colour with hide outliers: the outlier rule reads the bounds as the plot draws them (log10 of data units)
    { case: 'Log, hide outliers, bounds in data units: the rule reads log10 of them, not the typed numbers', values: [0.2, 0.5, 1, 3, 3.5, 5], log: true, units: 'data', colorMin: 2, colorMax: 4000, hideOutliers: true },
    { case: 'Log, hide outliers, bounds in data units, locked', values: [0, 1, 2, 3, 4], log: true, units: 'data', colorMin: 10, colorMax: 1000, locked: true, hideOutliers: true },
    { case: 'Log, hide outliers, bounds in data units, first load', values: [0, 1, 2, 3, 4], log: true, units: 'data', colorMin: 10, colorMax: 1000, firstLoad: true, hideOutliers: true },
    { case: 'Log, hide outliers, bounds in drawn units', values: [0, 1, 2, 3, 4], log: true, colorMin: 1, colorMax: 3, hideOutliers: true },
    { case: 'Log, hide outliers, a Min of 0 has no log: the data\'s low end', values: [0, 1, 2, 3, 4], log: true, units: 'data', colorMin: 0, colorMax: 100, hideOutliers: true },
    { case: 'Log, hide outliers, a Max below 0 is refused: the data\'s high end', values: [0, 1, 2, 3, 4], log: true, units: 'data', colorMin: 10, colorMax: -3, hideOutliers: true },
    { case: 'Log, hide outliers, no bound', values: [0, 1, 2, 3, 4], log: true, units: 'data', hideOutliers: true },
    { case: 'Log, hide outliers, centred and locked, data units', values: [-1, 1, 2, 5], log: true, units: 'data', colorMin: 0.1, colorMax: 100, locked: true, center: true, hideOutliers: true },
    // a real infinity where the page and the reference might differ
    { case: 'hide outliers, typed bounds, an infinity is outside them', values: [-5, 1, INF, 50, -INF], colorMin: 0, colorMax: 10, hideOutliers: true },
    { case: 'hide outliers, no bound, an infinity: the bound is infinite, nothing is dropped, the domain skips it', values: [-5, 1, INF, 50], hideOutliers: true },
    { case: 'hide outliers, only Min typed, an infinite colour', values: [-5, 1, INF, 50], colorMin: 0, hideOutliers: true },
    { case: 'locked with infinities: bounds typed', values: [INF, -INF, 1, 2], colorMin: 0, colorMax: 5, locked: true },
    { case: 'locked with infinities: no bound', values: [INF, -INF, 1, 2], locked: true },
    { case: 'first load with an infinity, one bound typed', values: [INF, 1, 2], colorMin: 0, firstLoad: true },
    { case: 'centred, locked, an infinity among finite values', values: [-1, 2, INF], colorMin: -3, colorMax: 4, locked: true, center: true },
    { case: 'Log, locked, an infinity among finite values', values: [0, 1, INF], log: true, units: 'data', colorMin: 1, colorMax: 100, locked: true },
    { case: 'Log, centred, an infinity', values: [-1, 1, INF], log: true, center: true },
    { case: 'hide NaN with infinite colours: infinities stay, the domain skips them', values: [INF, NAN, -INF, 2, 3], hideNaN: true },
    { case: 'only infinities, locked and one bound typed', values: [INF, -INF], colorMin: 1, locked: true },
    { case: 'only infinities, hide outliers: the bounds are infinite', values: [INF, INF], hideOutliers: true },
    // a JSON null (the page\'s loaders never leave one): the sliders read it as NaN, the fallback compares it as 0
    { case: 'null among numbers: the sliders skip it', values: [null, 3, -2] },
    { case: 'null only: the fallback returns null', values: [null, null] },
    { case: 'null and NaN: the fallback keeps the null', values: [null, NAN] },
    { case: 'null and an infinity: min is the null (as 0), max is the infinity', values: [null, INF] },
    { case: 'null and -Infinity: -Infinity is below 0', values: [null, -INF] },
    { case: 'null only, Min typed', values: [null, null], colorMin: 2 },
    { case: 'null only, Max typed', values: [null], colorMax: -2 }
];
const domainVectors = () => DOMAIN_CASES.map((c) => ({ ...c, out: domainOf(c) }));

// ---- the draw order: colorSortKey, colorSortOrder ------------------------------------------------------------------------

const orderOf = (c) => {
    const settings = { colorMin: c.colorMin ?? null, colorMax: c.colorMax ?? null, centeringActive: !!c.centred, colorScale: c.scale ?? 'Viridis',
        sortByColor: c.byColor === false ? false : undefined, z: c.threeD ? 'z' : null };
    if (!colorSortApplies(settings)) return c.colors.map((_, i) => i);
    return colorSortOrder(c.colors, colorSortKey(c.colors, settings, { marker: { colorscale: c.traceScale ?? c.scale ?? 'Viridis' } }));
};
const ORDER_CASES = [
    { case: 'sequential, no bounds: ascending by value, missing first', colors: [3, 1, NAN, 2, INF, 0, -INF], scale: 'Viridis' },
    { case: 'ties keep index order (equal values, equal missing)', colors: [2, 1, 2, 1, NAN, 2, NAN, 1], scale: 'Viridis' },
    { case: 'Min and Max typed: values beyond them tie at the ends, in index order', colors: [9, -3, 5, 20, 0, 10, 4, -7], scale: 'Viridis', colorMin: 0, colorMax: 10 },
    { case: 'only Max typed', colors: [9, -3, 5, 20, 0, 10, 4, -7], scale: 'Viridis', colorMax: 5 },
    { case: 'only Min typed', colors: [9, -3, 5, 20, 0, 10, 4, -7], scale: 'Viridis', colorMin: 4 },
    { case: 'centred: by |v|, +2 and -2 tie in index order', colors: [-2, 2, 1, -3, 0, 3, NAN, -1], scale: 'Viridis', centred: true },
    { case: 'a diverging map (RdBu) sorts by |v| without centring', colors: [-2, 2, 1, -3, 0, 3, -1], scale: 'RdBu' },
    { case: 'Picnic is diverging', colors: [-2, 2, 1, -3, 0, 3, -1], scale: 'Picnic' },
    { case: 'Bluered is diverging', colors: [-2, 2, 1, -3, 0, 3, -1], scale: 'Bluered' },
    { case: 'a map that is not diverging with the same values', colors: [-2, 2, 1, -3, 0, 3, -1], scale: 'Plasma' },
    { case: 'the trace\'s own map decides, not the settings\'', colors: [-2, 2, 1, -3, 0, 3, -1], scale: 'Viridis', traceScale: 'RdBu' },
    { case: 'a constant column (max not above min): by |v|', colors: [2, 2, 2, NAN], scale: 'Viridis' },
    { case: 'Min equal to Max typed: by |v|', colors: [-1, 5, 3, 0], scale: 'Viridis', colorMin: 2, colorMax: 2 },
    { case: 'Min above Max typed: by |v|', colors: [-1, 5, 3, 0], scale: 'Viridis', colorMin: 6, colorMax: 2 },
    { case: 'negative values on a sequential map: the normalised value, not |v|', colors: [-5, -1, -3, 0, -2], scale: 'Viridis' },
    { case: 'float32 values', colors: f32([0.1, 0.3, 0.2, 0.3, 0.1, 0.7]), scale: 'Viridis', colorMin: 0.2 },
    { case: 'all missing', colors: [NAN, INF, NAN], scale: 'Viridis' },
    { case: 'a +Infinity among finite values: not in the range, so the range stays finite and it comes first', colors: [-5, 1, 2, INF], scale: 'Viridis' },
    { case: 'a -Infinity among finite values', colors: [-5, 1, 2, -INF], scale: 'Viridis' },
    { case: 'both infinities and NaN among finite values', colors: [INF, 4, -INF, NAN, 0, 2], scale: 'Viridis' },
    { case: 'an infinity with Min and Max typed', colors: [-5, 1, 2, INF], scale: 'Viridis', colorMin: 0, colorMax: 4 },
    { case: 'an infinity, centred', colors: [-5, 1, 2, INF, -2], scale: 'Viridis', centred: true },
    { case: 'Strong on top off: the order is the points\'', colors: [3, 1, 2], scale: 'Viridis', byColor: false },
    { case: 'in 3D the sort is skipped', colors: [3, 1, 2], scale: 'Viridis', threeD: true },
    { case: 'no point', colors: [], scale: 'Viridis' },
    { case: 'a long column with many ties and missing values (3000 points)', colors: lcg(3000, 12).map((v, i) => (v === 11 ? NAN : v - 3 + (i % 5 === 0 ? 0.5 : 0))), scale: 'Viridis', colorMin: 0, colorMax: 7 },
    { case: 'a long centred column with many ties (3000 points)', colors: lcg(3000, 9, 7).map((v) => v - 4), scale: 'Viridis', centred: true }
];
const orderVectors = () => ORDER_CASES.map((c) => ({ ...c, out: Array.from(orderOf(c)) }));

// ---- a colour bar's range: colourBars (colourRange) ----------------------------------------------------------------------------

const rangeOf = (c) => {
    const groups = c.groups, rows = c.matrix.length;
    const sections = c.matrix.map((_, r) => (c.own && c.own.includes(r)
        ? { title: `S${r}`, rows: [r], own: { id: 'other', label: 'other' } } : { title: '', rows: [r] }));
    const settings = { id: 'gene', scaling: 'none', min: c.min ?? undefined, max: c.max ?? undefined, center: c.center ?? undefined };
    const values = Float64Array.from(c.matrix.flat());
    return colourBars({ values, rows, groups }, sections, settings).map((b) => ({ main: b.key === '\u0000main' || !c.own || !b.key.startsWith('s'),
        key: b.key, rows: Array.from(b.rows), lo: b.lo, hi: b.hi }));
};
const RANGE_CASES = [
    { case: 'the data\'s range over the rows', groups: 3, matrix: [[1, 2, 3], [-4, 0, 5]] },
    { case: 'Min and Max set', groups: 3, matrix: [[1, 2, 3], [-4, 0, 5]], min: 0, max: 2 },
    { case: 'only Min set', groups: 3, matrix: [[1, 2, 3], [-4, 0, 5]], min: -1 },
    { case: 'only Max set', groups: 3, matrix: [[1, 2, 3], [-4, 0, 5]], max: 10 },
    { case: 'Min set to 0 is set (0 is not missing)', groups: 3, matrix: [[1, 2, 3]], min: 0 },
    { case: 'Center: symmetric about it by the farther end', groups: 3, matrix: [[1, 2, 3], [-4, 0, 5]], center: 1 },
    { case: 'Center 0', groups: 3, matrix: [[-1, 2, 3]], center: 0 },
    { case: 'Center with Min and Max set', groups: 3, matrix: [[1, 2, 3]], center: 5, min: 4, max: 6 },
    { case: 'a constant matrix is never empty: lo - 0.5 to lo + 0.5', groups: 2, matrix: [[2, 2], [2, 2]] },
    { case: 'Min above Max is empty: lo - 0.5 to lo + 0.5', groups: 2, matrix: [[1, 2]], min: 5, max: 3 },
    { case: 'NaN is skipped', groups: 3, matrix: [[NAN, 2, 3], [NAN, NAN, NAN]] },
    { case: 'all NaN: 0 to 1', groups: 2, matrix: [[NAN, NAN]] },
    { case: 'an infinite value makes the range 0 to 1 unless both bounds are set', groups: 2, matrix: [[1, INF]] },
    { case: 'an infinite value with both bounds set', groups: 2, matrix: [[1, INF]], min: 0, max: 2 },
    { case: 'all NaN with Center: 0 to 1 about the center', groups: 2, matrix: [[NAN, NAN]], center: 0.25 },
    { case: 'float32 values', groups: 3, matrix: [f32([0.1, 0.7, 2.2])], center: 0.3 },
    { case: 'a section with its own quantity has a bar of its own, without Min, Max or Center', groups: 2, matrix: [[1, 2], [100, 300], [3, 4]], own: [1], min: 0, max: 2, center: 1 }
];
const rangeVectors = () => RANGE_CASES.map((c) => ({ ...c, out: rangeOf(c) }));

// ---- categorical colours: processCategories ------------------------------------------------------------------------------------

const hex = (n) => Array.from({ length: n }, (_, i) => `#${(0x100000 + i * 4099).toString(16).slice(-6)}`);
const catOf = (c) => {
    const n = c.values.length;
    const data = { entities: 'cells', cells: Array.from({ length: n }, (_, i) => `c${i}`), x: { values: Array.from({ length: n }, (_, i) => i) },
        y: { values: Array.from({ length: n }, (_, i) => i) }, color: c.values.slice(), colorType: 'categorical', tableEntities: null };
    if (c.rankOf) data.colorRankOf = new Map(Object.entries(c.rankOf));
    const traces = processCategories({ categoryPalette: c.palette, pointSize: 4, pointOpacity: 1, z: null, tableFilter: 'none' }, data, c.categories ?? null, c.stored ?? null);
    const points = traces.filter((t) => !isLegendProxy(t) && t.x && t.x.length > 0 && !(t.marker && t.marker.color === 'rgba(200, 200, 200, 1.)'));
    const na = traces.filter((t) => !isLegendProxy(t) && t.marker && t.marker.color === 'rgba(200, 200, 200, 1.)');
    const levels = new Set(c.values.filter((v) => !(v === null || v === '' || (typeof v === 'string' && v.toLowerCase() === 'nan') || (typeof v === 'number' && Number.isNaN(v)))));
    const total = (c.categories ?? []).concat([...levels].filter((v) => !(c.categories ?? []).includes(v))).length;
    const many = total > GROUP_COLOURS;
    const named = c.palette && c.palette !== 'uns' && c.palette !== 'default' ? c.palette : undefined;
    const attempt = (fn) => { try { return fn(); } catch { return null; } };
    const resolved = categoricalColours({ palette: c.palette, n: total, stored: c.stored ?? null, many });
    return {
        n_levels: total, many,
        palette_colours: named ? attempt(() => (many ? groupColours(GROUP_COLOURS, named) : generateDiscreteColors(total, named))) : null,
        default_colours: many ? groupColours(GROUP_COLOURS) : generateDiscreteColors(total, 'default'),
        source: resolved.source,
        traces: points.map((t) => ({ name: t.name, colour: t.marker.color, cells: t.x.length, group: t.legendgroup ?? null })),
        missing: na.reduce((s, t) => s + t.x.length, 0)
    };
};
const many = (k) => Array.from({ length: k }, (_, i) => `L${String(i).padStart(3, '0')}`);
const manyValues = (k) => many(k).flatMap((l, i) => Array(1 + (i * 7) % 5).fill(l));
const CAT_CASES = [
    { case: 'stored colours of the right length win under uns', palette: 'uns', stored: ['#ff0000', '#00ff00', '#0000ff'], values: ['b', 'a', 'c', 'a', 'b'], categories: ['a', 'b', 'c'] },
    { case: 'more stored colours than levels are fine', palette: 'uns', stored: ['#ff0000', '#00ff00', '#0000ff', '#111111', '#222222'], values: ['b', 'a', 'c'], categories: ['a', 'b', 'c'] },
    { case: 'fewer stored colours than levels: the default palette, not a repeat', palette: 'uns', stored: ['#ff0000', '#00ff00'], values: ['b', 'a', 'c', 'c'], categories: ['a', 'b', 'c'] },
    { case: 'an invalid stored colour among the ones used: the default palette', palette: 'uns', stored: ['#ff0000', 'not a colour!', '#0000ff'], values: ['b', 'a', 'c'], categories: ['a', 'b', 'c'] },
    { case: 'an invalid colour past the levels is not looked at', palette: 'uns', stored: ['#ff0000', '#00ff00', '#0000ff', '!!'], values: ['b', 'a', 'c'], categories: ['a', 'b', 'c'] },
    { case: 'uns with nothing stored: the default palette', palette: 'uns', stored: null, values: ['b', 'a'], categories: ['a', 'b'] },
    { case: 'a named palette ignores the stored colours', palette: 'Set1', stored: ['#ff0000', '#00ff00', '#0000ff'], values: ['b', 'a', 'c'], categories: ['a', 'b', 'c'] },
    { case: 'a palette name nobody knows: the default palette', palette: 'NoSuchPalette', stored: null, values: ['b', 'a', 'c'], categories: ['a', 'b', 'c'] },
    { case: 'the default palette named', palette: 'default', stored: ['#ff0000', '#00ff00', '#0000ff'], values: ['b', 'a', 'c'], categories: ['a', 'b', 'c'] },
    { case: 'levels drawn in the order of the categories, a level with no cell is not drawn but keeps its colour', palette: 'uns', stored: hex(4), values: ['d', 'a', 'a', 'c'], categories: ['a', 'b', 'c', 'd'] },
    { case: 'a value outside the categories is a level after them; missing values are NA', palette: 'uns', stored: hex(6), values: ['x', 'a', null, 'nan', '', 'NaN', 'b', 'x'], categories: ['a', 'b'] },
    { case: 'no category list: levels in the order the values first appear', palette: 'default', stored: null, values: ['q', 'p', 'q', 'r'], categories: null },
    { case: '64 levels are not grouped', palette: 'uns', stored: hex(64), values: many(64), categories: many(64) },
    { case: '65 levels are grouped: stored colours are not used, rank r is colour r mod 64', palette: 'uns', stored: hex(65), values: manyValues(65), categories: many(65) },
    { case: '130 levels grouped in a named palette, ties in count by category order', palette: 'Set2', stored: hex(130), values: manyValues(130), categories: many(130) },
    { case: '70 levels, counts all equal (ranks are category order)', palette: 'default', stored: null, values: many(70), categories: many(70) },
    { case: '70 levels ranked over the whole column (server ranks), not the points drawn', palette: 'default', stored: null, values: many(70).slice(0, 66), categories: many(70),
        rankOf: Object.fromEntries(many(70).map((l, i) => [l, (i * 13) % 70])) },
    // the page's `unranked = categories.length` counts up from the number of levels on the plot, not from the number the ranking holds (the ranking
    // also holds two levels that are not drawn, and lacks the drawn X)
    { case: 'a drawn value the ranking lacks takes a rank after the levels of the plot, not after the ranked ones (the ranking holds two levels not drawn)', palette: 'default', stored: null,
        values: [...many(65), 'X'], categories: many(65), rankOf: { ...Object.fromEntries(many(65).map((l, i) => [l, i])), Z1: 65, Z2: 66 } }
];
const catVectors = () => CAT_CASES.map((c) => ({ ...c, out: catOf(c) }));

// ---- the file ------------------------------------------------------------------------------------------------------------------

const compute = () => enc({
    _comment: 'Written by annzarro/tests/js/reference-page-vectors.test.mjs from the page\'s own code; do not edit. NaN is "__nan__", infinities "__inf__" and "__-inf__".',
    diverging_scales: [...DIVERGING_SCALES], group_colours: GROUP_COLOURS,
    log: logVectors(), drawn: drawnVectors(), domain: domainVectors(), bounds: boundsVectors(),
    order: orderVectors(), range: rangeVectors(), categorical: catVectors()
});

test('the page vectors are what the page computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

test('the glue is still what plot-make.js does', () => {
    const squash = (t) => t.replace(/\s+/g, ' ');
    const raw = fs.readFileSync(SOURCE, 'utf8');
    // createPlot alone: from its signature to its closing brace (the first `}` in column 0 after it), not to the end of the file
    const start = raw.indexOf('export async function createPlot(');
    assert.ok(start >= 0, 'plot-make.js has no createPlot');
    const end = raw.indexOf('\n}', start);
    assert.ok(end > start, 'createPlot has no closing brace in column 0');
    const plot = squash(raw.slice(start, end + 2));
    const times = (needle, text = plot) => text.split(squash(needle)).length - 1;
    // each guarded block is ONE string and occurs exactly once in createPlot (the two forms differ in what follows them)
    for (const form of FALLBACK_FORMS) assert.equal(times(form), 1, `createPlot no longer has exactly one: ${form.slice(-60)}`);
    assert.equal(times(TABLE_BOUNDS), 1, 'createPlot no longer has exactly one table-branch outlier bound');
    // every call of updateColorSliderUI in createPlot is the start of a guarded fallback: no site is left unguarded
    assert.equal(times('updateColorSliderUI('), FALLBACK_FORMS.length, 'createPlot has a call of updateColorSliderUI that no guarded form covers');
    // the calls of createPlot, in the order domainOf runs them, and BOTH slider sites after them, in the order of the forms
    const at = ['createFilterMask(data, settings)', 'applyFilterMask(data, indexMask)', FALLBACK_FORMS[0], FALLBACK_FORMS[1]].map((t) => plot.indexOf(squash(t)));
    assert.ok(at.every((i) => i > 0) && at[0] < at[1] && at[1] < at[2] && at[2] < at[3],
        `createPlot no longer calls the mask, the filter and both slider sites in this order: ${at}`);
    // restoreColorRange is called by the panels before the plot; both panels still do
    for (const f of ['cell-plot.js', 'gene-plot.js']) {
        assert.ok(fs.readFileSync(new URL(`../../../static/js/panels/${f}`, import.meta.url), 'utf8').includes('config = restoreColorRange(config);'), f);
    }
});

test('the vectors reach the edges the rules are about', () => {
    const v = JSON.parse(JSON.stringify(compute()));
    const has = (rows, f) => rows.some(f);
    assert.ok(has(v.log, (c) => c.values.includes(0) && c.out.floor !== null), 'log colour with zeros');
    assert.ok(has(v.log, (c) => c.floor === 0.01), 'log colour with a floor');
    assert.ok(has(v.log, (c) => c.out.floor === null), 'log colour with no floor');
    assert.ok(has(v.domain, (c) => c.locked && c.colorMin != null && c.colorMax == null), 'one locked bound');
    assert.ok(has(v.domain, (c) => c.center && !c.locked), 'centred');
    assert.ok(has(v.domain, (c) => c.values.includes('__inf__') && c.values.includes('__nan__')), 'infinities and NaN');
    assert.ok(has(v.domain, (c) => c.hideOutliers && c.locked), 'hide outliers, locked');
    assert.ok(has(v.domain, (c) => c.out.lo === '__inf__' || c.out.hi === '__-inf__'), 'a domain from the fallback with nothing finite');
    assert.ok(has(v.order, (c) => c.colors.length > 1000), 'a long column of ties');
    assert.ok(has(v.order, (c) => c.out.some((o, i) => o !== i)), 'an order that moves points');
    assert.ok(has(v.drawn, (c) => c.hideNaN && c.out.no_color > 0), 'hide NaN drops');
    assert.ok(has(v.drawn, (c) => c.hideOutliers && c.out.outliers > 0), 'hide outliers drops');
    assert.ok(has(v.drawn, (c) => c.out.no_xyz > 0 && c.out.color_nan > c.out.no_color), 'a point with no x and no colour is counted once');
    assert.ok(has(v.categorical, (c) => c.out.source === 'stored') && has(v.categorical, (c) => c.out.source === 'default' && c.stored), 'stored colours that win and that are too short');
    assert.ok(has(v.categorical, (c) => c.out.many && c.out.traces.length === 64), '64 colour groups');
    assert.ok(has(v.range, (c) => c.out.some((b) => b.lo === 0 && b.hi === 1)), 'the 0 to 1 fallback');
    assert.ok(has(v.range, (c) => c.out.some((b) => b.hi - b.lo === 1 && b.lo !== 0)), 'a range that is never empty');
    assert.equal(new Set(v.order.map((c) => c.scale)).size >= 4, true, 'several maps');
});
