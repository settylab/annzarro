/**
 * What each aggregation means, wherever it is offered (aggregation-hover-082.md 3.1). The words are
 * `VOCABULARY.definitions` (one entry per family and id: `{short, formula, notes}`); this is their one reader. A family is
 * where a method is offered:
 *   group    a statistic over a group's cells (Cell-Gene Plot, Gene Plot, Gene Table, a Count Plot measure)
 *   score    a gene signature's or gene table's score method
 *   count    the Cell Count Plot's own values (a measure's `mean` and the other group statistics are `group`'s)
 *   scale    the Cell-Gene Plot's Scale
 *   rowStep  what a one-row section shows under each statistic
 *   binning  how a numeric factor is cut into bins
 * The same id can mean different things in different families (`mean`, `sum`), so every lookup names its family.
 *
 * Pure (no DOM, no page state): Node tests walk `FAMILIES` and every menu reads its entries through `methodList`.
 */
import { VOCABULARY } from './vocabulary.js';
import { STATISTIC_INFO, CELL_COUNT } from './group-statistics.js';
import { METHOD_INFO } from './signature-options.js';
import { SCALINGS, ROW_RULE } from './cell-gene-model.js';
import { BINNING_METHODS } from './binning.js';
import { SCORE_SYMBOLS, MEASURE_SYMBOLS } from './aggregation-symbols.js';

const D = VOCABULARY.definitions;
const NAME = VOCABULARY.cellGene;
const COUNT_NAME = VOCABULARY.countPlot.value;

/** The cells a statistic is over, by who asks. */
export const CELLS = Object.freeze({ group: "the group's cells", table: "the table's cells", bar: "the bar's cells" });

/** The ids of the Cell Count Plot's own values; a measure's other statistics are the `group` family's. */
const COUNT_IDS = Object.freeze(['none', 'count', 'stat', 'share:all', 'share:x', 'share:split', 'share:row', 'share:column', 'share:total',
    'top_level', 'fraction_of_total', 'zscore']);

/**
 * Where each family's ids come from: a function, so a method added to its table is found here at once and the registry test
 * fails until it has a definition.
 * @type {Object<string, () => string[]>}
 */
// export-unused-ok: the registry test (definitions-registry.test.mjs) walks every family
export const FAMILIES = Object.freeze({
    group: () => [...STATISTIC_INFO.map((m) => m.value), CELL_COUNT],
    score: () => METHOD_INFO.map((m) => m.value),
    count: () => [...COUNT_IDS],
    scale: () => [...SCALINGS],
    rowStep: () => [...Object.keys(ROW_RULE), 'downMean'],
    binning: () => [...BINNING_METHODS]
});

/**
 * How each family meets the rules and the server (design-0100-one-source.md 5.4): `prefix` is the first part of its rules' ids
 * (`bin.equal_width`, in static/js/panels/schema/rules.js); `python` is the server's constant for the same list
 * (`'<module>:<name>'`), or null with `why` where the server does not list it. The facts generator copies both into page-facts.json,
 * and a test holds each `python` list to the family's ids.
 * @type {Object<string, {prefix: string, python: (string|null), why?: string}>}
 */
export const FAMILY_LINKS = Object.freeze({
    group: Object.freeze({ prefix: 'stat', python: 'annzarro.core.group_statistics:STATISTIC_IDS' }),
    score: Object.freeze({ prefix: 'score', python: 'annzarro.core.gene_score:METHODS' }),
    count: Object.freeze({ prefix: 'count', python: null, why: 'the server counts cells over a grid; the plot\'s values and shares are made in the page' }),
    scale: Object.freeze({ prefix: 'scale', python: 'annzarro.core.group_statistics:SCALINGS' }),
    rowStep: Object.freeze({ prefix: 'row', python: null, why: 'the server\'s ROW_STEPS name how rows combine, not what a section shows under a statistic' }),
    binning: Object.freeze({ prefix: 'bin', python: 'annzarro.core.binning:METHODS' })
});

const DEFAULT_CTX = Object.freeze({ cells: CELLS.group, t: null, clip: null });

const resolve = (field, ctx) => (typeof field === 'function' ? field(ctx) : field);

/**
 * One definition.
 * @param {string} family - a key of FAMILIES
 * @param {string} id
 * @param {{cells?: string, t?: number, clip?: number}} [ctx] - the context words: `cells` "the group's cells", "the table's cells"
 *   or "the bar's cells" (CELLS)
 * @returns {{short: string, formula: string, notes: string, text: string}} `text` is the three joined, for a description
 * @throws {Error} for a family or an id with no entry
 */
export function definitionOf(family, id, ctx = {}) {
    const c = { ...DEFAULT_CTX, ...ctx };
    let table = D[family];
    let entry = table && !['sameAsColor'].includes(id) ? table[id] : undefined;
    // a Count Plot measure's mean, sum, SD, fraction of cells and mean of expressing cells are the group statistics' over the bar
    if (!entry && family === 'count' && D.group[id]) {
        table = D.group;
        entry = table[id];
        c.cells = ctx.cells || CELLS.bar;
    }
    if (!entry || typeof entry !== 'object') throw new Error(`No definition for ${family}.${id}`);
    const short = resolve(entry.short, c);
    const formula = resolve(entry.formula, c);
    const notes = resolve(entry.notes, c);
    return { short, formula, notes, text: `${short} ${formula}. ${notes}` };
}

/** The name and symbol of each id of a family, in menu order. A family without symbols has none. */
const NAMES = Object.freeze({
    group: () => Object.fromEntries([...STATISTIC_INFO.map((m) => [m.value, m.label]), [CELL_COUNT, NAME.statistic.count]]),
    score: () => Object.fromEntries(METHOD_INFO.map((m) => [m.value, m.label])),
    count: () => ({ none: COUNT_NAME.none, count: COUNT_NAME.count, stat: COUNT_NAME.statistic, 'share:all': COUNT_NAME.share.all, 'share:x': COUNT_NAME.share.x,
        'share:split': COUNT_NAME.share.split, 'share:row': COUNT_NAME.share.row, 'share:column': COUNT_NAME.share.column,
        'share:total': COUNT_NAME.share.total, top_level: COUNT_NAME.topLevel, fraction_of_total: COUNT_NAME.stat.fraction_of_total,
        zscore: COUNT_NAME.stat.zscore }),
    scale: () => ({ ...NAME.scaling }),
    rowStep: () => ({}),
    binning: () => ({ equal_count: 'Equal count', equal_width: 'Equal width', log: 'Log-spaced', manual: 'Manual thresholds', categories: 'Categories' })
});
const SYMBOLS = Object.freeze({
    group: () => MEASURE_SYMBOLS, score: () => SCORE_SYMBOLS,
    count: () => ({ zscore: { text: 'z', over: false }, fraction_of_total: { text: '%', over: false } })
});

/**
 * Every id of a family in menu order with its name, symbol (when the family has symbols) and definition. A caller supplies
 * only the grading, so it cannot leave a definition out or reorder a family.
 * @returns {Array<{value: string, name: string, symbol?: {text: string, over: boolean}, definition: Object}>}
 */
// export-unused-ok: menuOptions reads it; a menu that lists a family without grading may too
export function methodList(family, ctx = {}) {
    if (!FAMILIES[family]) throw new Error(`Unknown family ${family}`);
    const names = NAMES[family]();
    const symbols = SYMBOLS[family] ? SYMBOLS[family]() : {};
    return FAMILIES[family]().map((value) => ({
        value, name: names[value] || value, ...(symbols[value] ? { symbol: symbols[value] } : {}), definition: definitionOf(family, value, ctx)
    }));
}

/** The sentence of Height ▸ Same as Color. */
export const SAME_AS_COLOR_TEXT = D.sameAsColor;

/**
 * The entries of a menu, as ui/method-menu.js draws them: the family's list (or the `ids` of it, in that order) with each
 * entry's grading from the caller. The caller supplies only `grade(id)` (`{disabled?, reason?, lapsed?}`), the chosen id and
 * the context, so it cannot leave a definition out or reorder a family.
 * @param {string} family
 * @param {Object} [opts]
 * @param {Object} [opts.context] - `{cells, t, clip}` of definitionOf
 * @param {string[]} [opts.ids] - the ids this menu offers, in order (default: the whole family)
 * @param {(id: string) => ({disabled?: boolean, reason?: string, title?: string, lapsed?: boolean, heading?: string}|null|undefined)} [opts.grade]
 * @param {string} opts.chosen
 * @param {Array<Object>} [opts.extras] - entries that are no method of the family (Height's "Same as Color"): `{value, name, symbol, definition?}`, listed first
 * @param {(id: string, name: string) => string} [opts.nameOf] - a caller's name for an entry (a menu in running words)
 * @returns {{options: Object[], chosen: string}}
 */
export function menuOptions(family, { context = {}, ids = null, grade = () => null, chosen, extras = [], nameOf = null } = {}) {
    // a Count Plot measure lists the group statistics over the bar's cells beside the plot's own
    const list = family === 'count' ? [...methodList('group', { cells: CELLS.bar, ...context }), ...methodList('count', context)] : methodList(family, context);
    const byId = new Map(list.map((m) => [m.value, m]));
    const wanted = ids ? ids.filter((id) => byId.has(id)).map((id) => byId.get(id)) : list;
    const options = [...extras.map((e) => ({ disabled: false, title: '', ...e })), ...wanted.map((m) => {
        const g = grade(m.value) || {};
        return { value: m.value, name: nameOf ? nameOf(m.value, m.name) : m.name, ...(m.symbol ? { symbol: m.symbol } : {}),
            disabled: !!g.disabled, title: g.reason || g.title || '', ...(g.lapsed ? { lapsed: true } : {}), ...(g.heading ? { heading: g.heading } : {}),
            definition: m.definition };
    })];
    return { options, chosen };
}

/**
 * `menuOptions` for a provider that already grades its menu as a list of `{value, text, disabled?, title?}` (the pair menus of
 * a signature, a grouping or a table): the ids and their grading come from that list, the names, symbols and definitions from
 * the family.
 * @param {string} family
 * @param {Array<{value: string, disabled?: boolean, title?: string}>} graded
 * @param {string} chosen
 * @param {Object} [context]
 * @param {(id: string) => ({disabled?: boolean, reason?: string}|null)} [override] - a provider's own reason for one entry
 */
export function gradedOptions(family, graded, chosen, context = {}, override = null) {
    const byId = new Map(graded.map((o) => [o.value, o]));
    return menuOptions(family, {
        ids: graded.map((o) => o.value), chosen, context,
        grade: (id) => (override && override(id)) || { disabled: !!byId.get(id).disabled, reason: byId.get(id).title || '' }
    });
}

/**
 * The three lines of a definition for a pop-over that exists to explain a method (the Methods pop-overs): the short line, the
 * formula on its own line, the notes. `el(tag, {class, text})` is the caller's element maker.
 * @returns {HTMLElement[]}
 */
export function definitionNodes(family, id, ctx, el, className) {
    const d = definitionOf(family, id, ctx);
    return [el('small', { class: `${className} az-pop-help`, text: d.short }),
        el('code', { class: `${className}-formula az-pop-help`, text: d.formula }),
        el('small', { class: `${className}-notes az-pop-help`, text: d.notes })];
}

/**
 * The entries of a menu whose values are a control's own choices (the Cell Count Plot's Height and Color: `share:x`, `stat`,
 * `stat:mean`), each defined by the id it stands for: `{value, name, id?, heading?, disabled?, title?, definition?}`, `id`
 * defaulting to the value. A `stat:<id>` is the statistic `<id>` over the bar's cells. An entry may bring a definition of its
 * own (Same as Color).
 * @returns {{options: Object[], chosen: string}}
 */
export function entryOptions(family, entries, chosen, context = {}) {
    const options = entries.map((e) => {
        const id = e.id || (e.value.startsWith('stat:') ? e.value.slice('stat:'.length) : e.value);
        return { value: e.value, name: e.name, disabled: !!e.disabled, title: e.title || '', ...(e.heading ? { heading: e.heading } : {}),
            definition: e.definition || definitionOf(family, id, context) };
    });
    return { options, chosen };
}
