/**
 * The factors of a Cell Grouping (UX 2.2, GRP-3, GRP-4, GRP-8, SHR-2, SHR-6, SHR-10, SHR-13): what each entry of Add
 * factor makes, the operations of a card, the references a grouping's configuration holds, and the cards themselves.
 *
 * Pure (no DOM, no page): every operation takes a partitioning, or a list of them, and returns a new one, so an undo
 * step is the recipe before it and Node tests cover each. panels/cell-grouping.js draws the cards and the Add factor
 * row from these, and commits each change as one undoable step.
 *
 * Interface words come from utils/vocabulary.js (factor, level, group, grouping).
 *
 * SEAM (G9b): the binning control mounts through `BINNING_SLOT.mount(host, {partitioning, info, commit})` once it is
 * registered (panels/partition-options/binning-control.js): the count plot's row uses the slot. The Cell Grouping panel
 * mounts the control directly (`mountBinningControl`) in the body of a binned factor's Edit pop-over.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { withCopyColours } from '../../utils/grouping-colours.js';
import { GROUPING_LIMITS, sourceName } from '../../utils/cell-grouping.js';
import { parseLevelId, RESERVED } from '../../utils/level-id.js';
import { wouldLoop, loopReason } from '../../utils/panel-references.js';
import { SCORE_TYPE } from '../../utils/score-source.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { ruleOf } from '../../utils/order-schema.js';
import { factorLevelOrder, setOrder, rekeyOrder } from '../../utils/grouping-order.js';
import { MAX_NESTING } from '../../utils/cell-grouping.js';
import { levelState, change, swapTo, staleOf, withLevelState, keptOf } from '../../utils/plot-levels.js';
import { LEVEL_LIMIT_WORDS } from '../../utils/level-limit-words.js';

const W = VOCABULARY.word;
const fmt = (n) => Number(n).toLocaleString('en-US');

/**
 * The source types of plan 1.6 whose `key` is another panel's id: a factor's source is part of the grouping's frozen
 * schema. The score's type and the grouping's are their providers'. (The grouping's provider is on an import cycle with
 * this module, through utils/group-host.js: its type is read through a function declaration, defined before either runs.)
 */
export const SCORE_SOURCE = SCORE_TYPE;
export const GROUP_SOURCE = cellGroupType();
export const TABLE_SOURCE = 'table';
/** Source types whose `key` is another panel's id: a grouping's references. */
export const PANEL_SOURCES = Object.freeze([TABLE_SOURCE, SCORE_SOURCE, GROUP_SOURCE]);

const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

// ---------------------------------------------------------------------------------------------- references

/**
 * The references of a grouping's configuration (utils/panel-references.js): each factor whose source is a table, a
 * score or another grouping names that panel, and is computed from it. Never throws on a hand-edited link.
 * @param {Object} config - the panel's configuration: its title and its recipe's fields
 */
export function groupingReferences(config) {
    const list = config && Array.isArray(config.partitionings) ? config.partitionings : [];
    const out = [];
    for (const p of list) {
        const source = isObject(p) && isObject(p.source) ? p.source : null;
        if (!source || !PANEL_SOURCES.includes(source.type) || typeof source.key !== 'string' || !source.key) continue;
        out.push({ id: source.key, via: 'partitioning', field: 'partitionings',
            get: () => source.key, set: (v) => { source.key = v; } });
    }
    return out;
}

// ---------------------------------------------------------------------------------------------- making factors

const NUMERIC = /^(u?int|float)\d*$/;
const binned = (source) => ({ source, binning: { method: 'equal_count' } });

/** A factor's kind: what its card shows. */
export function factorKind(p) {
    const type = p && p.source && p.source.type;
    if (type === TABLE_SOURCE) return 'table';
    if (type === GROUP_SOURCE) return 'grouping';
    return p && p.binning ? 'binned' : 'categorical';
}

/** Whether an obs column is read as numbers (binned) rather than as categories. */
function isNumericColumn(structure, key) {
    const info = structure && structure.obs && structure.obs.columns_info && structure.obs.columns_info[key];
    return !!info && NUMERIC.test(String(info.type || ''));
}

/**
 * A column as a factor: categorical at once (a category, a string, a boolean), equal-count bins for a number; an obsm
 * column is always a number (GRP-3). The zero bin is the binning control's (G9b), decided from its preview.
 * @param {Object} structure - the dataset structure
 * @param {'obs'|'obsm'} type
 * @param {string} key
 * @param {string} [column] - an obsm dimension
 */
export function columnFactor(structure, type, key, column) {
    if (type === 'obsm') return binned({ type: 'obsm', key, column: String(column === undefined ? '0' : column) });
    const source = { type: 'obs', key };
    return isNumericColumn(structure, key) ? binned(source) : { source };
}

/** A gene of a layer in 4 equal-count bins; the gene is stored by name in `column` (SHR-1). */
export function geneFactor(layer, gene) {
    return binned({ type: 'layer', key: layer, column: gene });
}

/** A signature's or gene table's score, read with one method and layer, in 4 equal-count bins. */
export function scoreFactor(panelId, method, layer) {
    return binned({ type: SCORE_SOURCE, key: panelId, column: method, layer });
}

/** A cell table: in, not in (SHR-4). */
export function tableFactor(panelId) {
    return { source: { type: 'table', key: panelId } };
}

/** Another grouping: one level per group. */
export function groupingFactor(panelId) {
    return { source: { type: GROUP_SOURCE, key: panelId } };
}

/** A cell's row of an obsp matrix (its neighbors), in 4 equal-count bins; the cell is stored by name. */
export function neighborsFactor(key, cell) {
    return binned({ type: 'obsp', key, column: cell });
}

/** Why no factor can be added now, or null (SHR-13). */
export function addFactorRefusal(recipe) {
    const n = recipe && Array.isArray(recipe.partitionings) ? recipe.partitionings.length : 0;
    return n >= GROUPING_LIMITS.partitionings
        ? `A grouping holds up to ${GROUPING_LIMITS.partitionings} ${VOCABULARY.plural.factor}. Remove one first.` : null;
}

/** The card's sentence for a factor over the level limit (SHR-6, UX 2.6, Amendment 3d): the one sentence of utils/level-limit-words.js. */
export function tooManyLevelsText(name, count) {
    return LEVEL_LIMIT_WORDS.tooMany(name, count, GROUPING_LIMITS.levels);
}

/**
 * The panels a reference menu offers, with the ones that would close a loop unavailable (operator decision 15): one
 * walk of the panels computed from this grouping per option, done when the menu is built.
 * @param {string} panelId - the grouping whose menu it is
 * @param {Array<{id: string, title: string}>} candidates
 * @returns {Array<{id: string, title: string, disabled: boolean, reason: (string|null)}>} without the grouping itself
 */
export function referenceChoices(panelId, candidates) {
    return candidates.filter((c) => c.id !== panelId).map((c) => {
        const loops = wouldLoop(panelId, c.id);
        return { id: c.id, title: c.title, disabled: loops, reason: loops ? loopReason(c.title, W.grouping) : null };
    });
}

// ---------------------------------------------------------------------------------------------- the list

/** The list with the factor at `from` moved to `to`; out of range, the same order. */
export function moveFactor(list, from, to) {
    const out = [...list];
    if (from < 0 || from >= out.length || to < 0 || to >= out.length || from === to) return out;
    const [item] = out.splice(from, 1);
    out.splice(to, 0, item);
    return out;
}

/**
 * The list with an independent copy of the factor at `i` after it. The copy is a factor added: it gets its own default colours (the start
 * of the default palette, or the next sequential map) and not its twin's; a palette or overrides the original has are copied as set.
 * @param {Object} [structure] - the dataset's structure, for the size of a column
 */
export function duplicateFactor(list, i, structure) {
    const out = [...list];
    if (i < 0 || i >= out.length) return out;
    out.splice(i + 1, 0, JSON.parse(JSON.stringify(out[i])));
    return withCopyColours(out, i + 1, structure);
}

export function removeFactor(list, i) {
    return list.filter((_, k) => k !== i);
}

/**
 * The factors whose source this dataset lacks (GRP-14): an obs column, an obsm matrix or dimension, a layer or its
 * gene, an obsp matrix, or a panel that is gone.
 * @param {Object} recipe
 * @param {Object} structure
 * @param {{hasGene: (name: string) => boolean, hasPanel: (id: string) => boolean}} has
 * @returns {number[]} their indexes
 */
export function missingFactors(recipe, structure, { hasGene, hasPanel }) {
    if (!structure) return [];
    const obs = new Set((structure.obs && structure.obs.columns) || []);
    const obsm = obsmKeys(structure);
    const layers = new Set(['X', ...layerList(structure)]);
    const obsp = obspKeys(structure);
    const out = [];
    recipe.partitionings.forEach((p, i) => {
        const s = p.source;
        let ok;
        switch (s.type) {
            case 'obs': ok = obs.has(s.key) || s.key === '_index' || s.key === (structure.obs && structure.obs.index); break;
            case 'obsm': ok = obsm.has(s.key) && (s.column === undefined || dimensionIn(structure, s.key, s.column)); break;
            case 'layer': ok = layers.has(s.key) && (!s.column || hasGene(s.column)); break;
            case 'obsp': ok = obsp.has(s.key); break;
            default: ok = PANEL_SOURCES.includes(s.type) ? hasPanel(s.key) : true;
        }
        if (!ok) out.push(i);
    });
    return out;
}

/** The layers of a structure, X not included (it is always there). */
export function layerList(structure) {
    const l = structure && structure.layers;
    const keys = l && !Array.isArray(l) ? ((l.details && l.details.keys) || l.keys) : l;
    return asList(keys).filter((n) => n !== 'X');
}

/** A structure's key list, given as a list or as an object by key. */
function asList(keys) {
    if (!keys) return [];
    return Array.isArray(keys) ? keys : typeof keys === 'object' ? Object.keys(keys) : [];
}

/** The obsm keys of a structure. */
export function obsmKeys(structure) {
    const o = structure && structure.obsm;
    if (!o) return new Set();
    if (Array.isArray(o)) return new Set(o);
    return new Set([...asList(o.keys), ...Object.keys(o.dataframes || {}), ...Object.keys(o.info || {})]);
}

/** The obsp keys of a structure. */
export function obspKeys(structure) {
    return new Set(asList(structure && structure.obsp && structure.obsp.keys));
}

/** The width of an obsm matrix (its columns), or null when the structure does not say. */
export function obsmWidth(structure, key) {
    const o = structure && structure.obsm;
    const info = (o && o.info && o.info[key]) || (structure && structure.obsm_info && structure.obsm_info[key]) || null;
    const shape = info && Array.isArray(info.shape) ? info.shape : null;
    if (shape && shape.length > 1) return Number(shape[1]);
    const frame = o && o.dataframes && o.dataframes[key];
    return frame && Array.isArray(frame.columns) ? frame.columns.length : null;
}

function dimensionIn(structure, key, column) {
    const width = obsmWidth(structure, key);
    const frame = structure.obsm && structure.obsm.dataframes && structure.obsm.dataframes[key];
    if (frame && Array.isArray(frame.columns) && frame.columns.includes(column)) return true;
    return width === null || (/^\d+$/.test(String(column)) && Number(column) < width);
}

// ---------------------------------------------------------------------------------------------- a card

/**
 * A card's title: the source's short name, a table as `in Table 1`, and "(not in this dataset)" when it is missing.
 * @param {Object} p
 * @param {(source: Object) => (string|undefined)} titleOf - the title of the panel behind a source
 * @param {boolean} [missing]
 */
export function factorTitle(p, titleOf, missing = false) {
    const name = sourceName(p.source, titleOf);
    const text = p.source.type === 'table' ? VOCABULARY.phrase.inTable(name) : name;
    return missing ? `${text} (not in this dataset)` : text;
}

const METHOD_LABEL = Object.freeze({
    equal_count: 'Equal count', equal_width: 'Equal width', log: 'Log-spaced', manual: 'Manual thresholds', categories: 'Categories'
});

/**
 * The kind and the levels: "categorical · 14 levels", "binned · Equal count · 4 levels", "table · 2 levels". Without a
 * reply, the kind alone (and the method).
 */
export function factorSummary(p, info) {
    const kind = factorKind(p);
    const parts = [kind];
    if (kind === 'binned') parts.push(METHOD_LABEL[p.binning.method] || p.binning.method);
    if (info && Array.isArray(info.levels)) parts.push(VOCABULARY.count(info.levels.length, 'level'));
    const rule = orderSummary(p);
    if (rule) parts.push(rule);
    if (kind === 'categorical' && levelState(p).fixed) parts.push(FIXED_LIST);
    const gone = info ? absentCounts(p, info) : null;
    if (gone && gone.unticked) parts.push(`${fmt(gone.unticked)} unticked not in this dataset`);
    if (gone && gone.ticked) parts.push(`${fmt(gone.ticked)} ticked not in this dataset`);
    return parts.join(' · ');
}

// ---------------------------------------------------------------------------------------------- a factor's order rule (UX 3.1)

const FO = VOCABULARY.factorOrder;

/** A factor's rule as the editor shows it: `{by: 'size'|'name'|null, reverse}`. A binned factor has none. */
export function factorRule(p) {
    if (!p || p.binning) return { by: null, reverse: false };
    const { rule, reverse } = ruleOf(p.order);
    return { by: rule, reverse };
}

/** The card's words for the rule ("by cells", "by name, reversed", "reversed"), or '' at the default. */
export function orderSummary(p) {
    const { by, reverse } = factorRule(p);
    if (by) return reverse ? FO.summary[`${by}Reversed`] : FO.summary[by];
    return reverse ? FO.summary.reverse : '';
}

/**
 * The help line under the Order field.
 * @param {Object} p
 * @param {{groupingTitle?: string}} [ctx] - the title of the grouping when the factor is one
 */
export function orderHelp(p, { groupingTitle = '' } = {}) {
    const { by, reverse } = factorRule(p);
    if (by === 'size') return reverse ? FO.help.sizeReversed : FO.help.size;
    if (by === 'name') return reverse ? FO.help.nameReversed : FO.help.name;
    if (reverse) return FO.help.defaultReversed;
    if (groupingTitle) return FO.help.defaultGrouping(groupingTitle);
    return levelState(p).fixed ? FO.help.defaultKept : FO.help.default;
}

/**
 * The factor `i` with its rule changed to `{by, reverse}` (`by` null: the default order): the new partitionings and the
 * undo label, or null when nothing changes. Written through the model's `setOrder`: a rule is a field of the factor, so
 * no group is recomputed and no request is sent.
 * @returns {?{partitionings: Object[], label: string}}
 */
export function withFactorRule(recipe, i, { by, reverse }, { toggled = false } = {}) {
    const rule = {};
    if (by) rule.by = by;
    if (reverse) rule.reverse = true;
    const made = setOrder(recipe, i, Object.keys(rule).length ? rule : null);
    if (!made) return null;
    const label = toggled ? FO.undo.reverse : by === 'size' ? FO.undo.size : by === 'name' ? FO.undo.name : FO.undo.default;
    return { partitionings: made.patch.partitionings, label };
}

// ---------------------------------------------------------------------------------------------- a factor as its own grouping (UX 3.2)

/** Whether Edit names and order… is offered: a categorical column factor of a grouping of two or more factors. */
export function canSwitchToGrouping(recipe, i) {
    const p = recipe && recipe.partitionings[i];
    return !!p && recipe.partitionings.length >= 2 && factorKind(p) === 'categorical';
}

/**
 * The recipe of the grouping a factor becomes: that one factor as it is (`source`, kept levels, `rest`, renames and colors,
 * the existing colors included) and its rule as the grouping's order.
 */
export function groupingOfFactor(p) {
    const { order, ...factor } = p;
    const out = { partitionings: [JSON.parse(JSON.stringify(factor))] };
    if (order) out.order = JSON.parse(JSON.stringify(order));
    return out;
}

/**
 * The outer grouping after the switch: factor `i` is the grouping `id`, with no kept levels, renames, colors or rule of its
 * own, and its saved order and group settings are rekeyed to the groups it has now.
 * @returns {Object} the whole next recipe
 */
export function useGroupingFor(recipe, i, id) {
    const partitionings = recipe.partitionings.map((p, k) => (k === i ? groupingFactor(id) : p));
    const next = { ...recipe, partitionings };
    const rekeyed = rekeyOrder(recipe, i);
    if (rekeyed) for (const [field, value] of Object.entries(rekeyed.patch)) next[field] = value;
    return next;
}

/**
 * Why the switch is refused, or null: the grouping would sit in a chain deeper than the nesting limit. `above` counts the
 * groupings that use this one in the longest chain, `below` the groupings in the chain under it, itself included.
 */
export function switchRefusal(above, below) {
    return above + Math.max(below, 2) > MAX_NESTING + 1 ? FO.linkRefused : null;
}

/**
 * The first levels with their cells: "B cell 1,204 · T cell 980 · +12".
 * @param {{levels: string[], counts: Array<?number>}} info - a partitioning of the reply, as the group store reads it
 * @param {Map<string, string>} labels - level id -> its shown label
 * @param {number} [n]
 */
export function levelPreview(info, labels, n = 2) {
    if (!info || !Array.isArray(info.levels)) return '';
    const shown = info.levels.slice(0, n).map((id, i) => {
        const count = info.counts && typeof info.counts[i] === 'number' ? ` ${fmt(info.counts[i])}` : '';
        return `${labels.get(id) || id}${count}`;
    });
    const more = info.levels.length - n;
    return more > 0 ? `${shown.join(' · ')} · +${more}` : shown.join(' · ');
}

const isCategory = (id) => { const l = parseLevelId(id); return !!l && l.kind === 'category'; };
/** The categories of a reply's partitioning, kept or not, in the column's order: what can be ticked. */
const categoriesOf = (info) => {
    if (info && Array.isArray(info.categories)) return info.categories;
    return info && Array.isArray(info.levels) ? info.levels.filter(isCategory) : [];
};
/**
 * The ids ticked now, present in this dataset: in a fixed list in the list's own order (a kept list keeps its order), else in the column's order.
 * A remembered level the dataset lacks is not here (it is a row of "Not in this dataset").
 */
const tickedOf = (p, info) => {
    const state = levelState(p);
    const kept = new Set(keptOf(categoriesOf(info), state));
    return state.fixed ? state.ticked.filter((id) => kept.has(id)) : categoriesOf(info).filter((id) => kept.has(id));
};

const withField = (p, field, value) => {
    const out = { ...p };
    if (value === undefined) delete out[field]; else out[field] = value;
    return out;
};

/** A kept list written as the older single key (the retired sorting helpers below): the remembered sets and the mode go, `levels` is the choice. */
const asKeptList = (p, list) => {
    const out = withField(withField(withField(withField(p, 'ticked', undefined), 'unticked', undefined), 'fixed', undefined), 'levels', list);
    return out;
};

/** The word for a factor whose new levels start unticked (the card, the editor's pinned line). */
const FIXED_LIST = 'fixed list';

/**
 * Tick or untick one category (Amendment 3c, H4): the level goes into `ticked` or `unticked` and out of the other, so every manual choice is
 * remembered. In a fixed list the ticked ones keep their own order and a re-ticked level goes last.
 */
export function tickLevel(p, info, id, on) {
    const state = levelState(p);
    const next = change(state, categoriesOf(info), on ? { on: [id] } : { off: [id] });
    if (state.fixed) next.ticked = on ? [...state.ticked.filter((x) => x !== id), id] : state.ticked.filter((x) => x !== id);
    return withLevelState(p, next);
}

/** Every category present ticked (remembered as ticked); levels the dataset lacks are left as they are. */
export function tickAll(p, info) {
    return withLevelState(p, change(levelState(p), categoriesOf(info), { on: categoriesOf(info) }));
}

/** Every category present unticked (remembered as unticked). */
export function tickNone(p, info) {
    return withLevelState(p, change(levelState(p), categoriesOf(info), { off: categoriesOf(info) }));
}

/** The ticked levels by their cells, most first. */
// export-unused-ok: no longer in the editor (the factor's rule, By cells, replaced it); the old pure helper stays with its Node test
export function sortByCells(p, info) {
    const counts = new Map((info.levels || []).map((id, i) => [id, info.counts && typeof info.counts[i] === 'number' ? info.counts[i] : 0]));
    const ticked = [...tickedOf(p, info)];
    ticked.sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0));
    return asKeptList(p, ticked);
}

/** A ticked level one place up (-1) or down (+1) in the order (SHR-10). */
// export-unused-ok: no longer in the editor (a custom order is a grouping of its own); the old pure helper stays with its Node test
export function moveLevel(p, info, id, by) {
    const ticked = [...tickedOf(p, info)];
    const i = ticked.indexOf(id);
    const j = i + by;
    if (i < 0 || j < 0 || j >= ticked.length) return p;
    [ticked[i], ticked[j]] = [ticked[j], ticked[i]];
    return asKeptList(p, ticked);
}

/**
 * A level renamed (GRP-8): an empty name or the default one removes the rename. Never changes a key.
 * @param {string} [defaultLabel]
 */
export function renameLevel(p, id, text, defaultLabel) {
    const labels = { ...(p.labels || {}) };
    const name = String(text || '').trim();
    if (!name || name === defaultLabel) delete labels[id];
    else labels[id] = name;
    return withField(p, 'labels', Object.keys(labels).length ? labels : undefined);
}

/** Where the unticked levels go: one `<name> other` level ('other', the default) or no group ('exclude'). */
export function setRest(p, rest) {
    return withField(p, 'rest', rest === 'exclude' ? 'exclude' : undefined);
}

/**
 * The rows of a categorical card: ticked levels in their order, then the unticked, then the reserved levels (other,
 * no value) that cannot be ticked.
 * @param {Object} p
 * @param {{levels: string[], counts: Array<?number>}} info
 * @param {Map<string, string>} defaults - level id -> its default label
 * @returns {Array<{id: string, label: string, was: (string|null), ticked: (boolean|null), n: (number|null), tickable: boolean}>}
 */
export function levelRows(p, info, defaults) {
    const counts = new Map((info.levels || []).map((id, i) => [id, info.counts ? info.counts[i] : null]));
    const ticked = tickedOf(p, info);
    const tickedSet = new Set(ticked);
    const rows = [];
    const row = (id, on, tickable) => {
        const def = defaults.get(id) || id;
        const renamed = p.labels && p.labels[id];
        rows.push({ id, label: renamed || (id === RESERVED.na ? W.noValue : def), was: renamed ? def : null,
            ticked: tickable ? on : null, n: counts.has(id) && typeof counts.get(id) === 'number' ? counts.get(id) : null, tickable });
    };
    for (const id of ticked) row(id, true, true);
    for (const id of categoriesOf(info)) if (!tickedSet.has(id)) row(id, false, true);
    for (const id of info.levels || []) if (!isCategory(id)) row(id, null, false);
    return ruleOrdered(p, info, rows);
}

// ---------------------------------------------------------------------------------------------- levels the dataset lacks (Amendment 3, F4, H6)

/** The remembered levels this dataset lacks, each with its state: `[{id, ticked}]`, in the order they are stored (the unticked first). Reserved levels are no choice of this list. */
function absentOf(p, info) {
    return staleOf(levelState(p), categoriesOf(info)).filter((r) => isCategory(r.id)).sort((a, b) => Number(a.ticked) - Number(b.ticked));
}

/** How many remembered levels the dataset lacks, by state: `{unticked, ticked}`; null when there are none. */
// export-unused-ok: the Node test (factor-levels.test.mjs) drives it; the card summary reads it
export function absentCounts(p, info) {
    const gone = absentOf(p, info);
    if (!gone.length) return null;
    return { unticked: gone.filter((r) => !r.ticked).length, ticked: gone.filter((r) => r.ticked).length };
}

/**
 * The rows of "Not in this dataset": each remembered level the dataset lacks, greyed, with the name it was given (`was` the default), the state it
 * keeps and no count. The same in both modes: a level in a set has that state either way (H1).
 * @param {Map<string, string>} defaults - level id -> its default label
 * @returns {Array<{id: string, label: string, was: (string|null), ticked: boolean, absent: true}>}
 */
export function absentRows(p, info, defaults) {
    return absentOf(p, info).map(({ id, ticked }) => {
        const def = defaults.get(id) || (parseLevelId(id) || {}).text || id;
        const renamed = p.labels && p.labels[id];
        return { id, label: renamed || def, was: renamed ? def : null, ticked, absent: true };
    });
}

/**
 * Forget levels (F4): each id leaves both sets and loses its stored rename and color, so the factor no longer knows it (it is a new level if it
 * returns). The grouping's order, group settings and the other levels are not touched.
 * @param {string[]} ids
 */
export function forgetLevels(p, ids) {
    const gone = new Set(ids);
    const state = levelState(p);
    let out = withLevelState(p, { fixed: state.fixed, ticked: state.ticked.filter((id) => !gone.has(id)), unticked: state.unticked.filter((id) => !gone.has(id)) });
    if (out.labels) {
        const labels = Object.fromEntries(Object.entries(out.labels).filter(([id]) => !gone.has(id)));
        out = withField(out, 'labels', Object.keys(labels).length ? labels : undefined);
    }
    if (out.colors && out.colors.overrides) {
        const overrides = Object.fromEntries(Object.entries(out.colors.overrides).filter(([id]) => !gone.has(id)));
        const { overrides: _was, ...rest } = out.colors;
        const colors = Object.keys(overrides).length ? { ...rest, overrides } : rest;
        out = withField(out, 'colors', Object.keys(colors).length ? colors : undefined);
    }
    return out;
}

/**
 * The factor's mode swapped (G2, H5): the picture is kept. The levels in neither set are recorded with the state they show now, every level in a
 * set stays where it is (absent ones too). Going back to a default factor whose kept list was out of the column's order needs the groups' present
 * order written as the grouping's manual order, or a group would move: `order` says so (the panel writes it in the same step).
 * @returns {{p: Object, order: boolean}}
 */
export function swapFactorMode(p, info, fixed) {
    const state = levelState(p);
    if (state.fixed === fixed) return { p, order: false };
    const tickable = categoriesOf(info);
    const next = swapTo(state, tickable, fixed);
    if (fixed) {
        const added = next.ticked.filter((id) => !state.ticked.includes(id));
        next.ticked = [...state.ticked, ...added];              // a fixed list keeps its own order: what was ticked before, then the levels recorded now
    }
    const { by, reverse } = factorRule(p);
    const inColumn = tickable.filter((id) => tickedOf(p, info).includes(id));
    const out = !fixed && !by && !reverse && JSON.stringify(inColumn) !== JSON.stringify(tickedOf(p, info));
    return { p: withLevelState(p, next), order: out };
}

/**
 * The rows in the factor's rule (UX 3.1): the ticked first, the unticked after, the reserved last, each block in the rule's
 * order. Without a rule, as given (a kept list keeps its own order). Orders a factor's levels with the model's.
 */
function ruleOrdered(p, info, rows) {
    const { by, reverse } = factorRule(p);
    if (!by && !reverse) return rows;
    const ids = rows.map((r) => r.id);
    const known = new Set(info.levels || []);
    const reading = { partitionings: [{ levels: ids, counts: rows.map((r) => (known.has(r.id) && typeof r.n === 'number' ? r.n : 0)),
        order: info.order }], groups: [] };
    const shown = new Map(rows.map((r) => [r.id, r.label]));
    const rank = new Map(factorLevelOrder({ partitionings: [p] }, reading, 0, (_, id) => shown.get(id)).map((id, k) => [id, k]));
    const block = (r) => (r.ticked === null ? 2 : r.ticked ? 0 : 1);
    return [...rows].sort((a, b) => block(a) - block(b) || rank.get(a.id) - rank.get(b.id));
}


// ---------------------------------------------------------------------------------------------- the view

/**
 * Where G9b's binning control mounts in a binned card. `mount` is set by panels/partition-options/binning-control.js;
 * null until then.
 * @type {{mount: (null|((host: HTMLElement, ctx: {partitioning: Object, info: Object, commit: Function}) => {destroy: Function}))}}
 */
// export-unused-ok: the binning control registers itself here, and the count plot reads it
export const BINNING_SLOT = { mount: null };
