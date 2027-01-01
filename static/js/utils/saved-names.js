/**
 * What a table's saved condition means where its value is a name: an "Equals" or a "Not" against the names of its column, and "Empty".
 * Also a condition its column does not have in this dataset ("contains" on numbers): refused in the same way.
 * One judge (`judged`) for the table, the line under its bar, the plots that take its filter and the cell subset. No page here: Node
 * tests hold it.
 *
 * A release up to 0.9.12 kept a picked "T <new>" as "T ", "<low>" as "" (once opened anew: as "Empty") and "x &amp; y" as "x & y". Where one
 * name alone can be meant it is taken; where it cannot be told, the condition stays as it was saved and is refused: no rows, and why.
 */
import { VALUE_LIST_MAX } from './categories.js';
import { CHOOSE_AGAIN as UNTOLD, htmlToText } from './escape-html.js';
import { conditionsOf } from './score-column.js';
import { emptyEntryCondition, impossibleDayType, oneLine } from './search-builder.js';

/** Whether this stands for the value of a refused condition, so that any entry can be chosen; never saved (`asSaved`), and passed by no cell (`criteriaSearch`). */
export const isUntold = (value) => String(value).startsWith(UNTOLD);

/** The names as the list has them, and those of them that an older release kept otherwise; made once for the names a column gives. */
const lists = new WeakMap();
function listOf(names) {
    if (!lists.has(names)) {
        const all = names.map(oneLine);
        lists.set(names, { all, marked: all.filter((name) => /[&<]/.test(name)) });
    }
    return lists.get(names);
}

/**
 * The names of a condition's column: null for one that lists none (numbers, Yes/No) or is on its way. `known`: 'all' when they are the
 * whole column's, its cells without a value too; 'names' when only the names are; '' when some may be missing (a subset is shown).
 * @param {Object[]} columns - each with its `data` key, `searchBuilderTitle`, `names()`, `known()` and `kind()`
 * @param {boolean} building - for the filter a table is built with: a column on its way is of the kind it is held as (`heldKind`), and has no other conditions
 * @returns {Function} `kindOnly`: the column's kind alone, 'numbers', 'days' or 'words' (null: not known)
 */
export const namesIn = (columns, building = false) => {
    const columnOf = (node) => columns.find((c) => c.data === node.origData) || columns.find((c) => c.searchBuilderTitle === node.data);
    return Object.assign((node, kindOnly = false) => namesOfColumn(columnOf(node), kindOnly, building), {
        /** Whether the condition's column is none of the table's. A condition of no column yet is only unfinished. */
        lacks: (node) => (node.origData ?? undefined) !== undefined && node.origData !== ROW_NAME && !columnOf(node),
        /** The column to hold the rows by, for a condition that has none here: the names' own, which nobody removes. */
        stand: columns.find((c) => c.data === ROW_NAME) || { data: ROW_NAME }
    });
};
const ROW_NAME = '_index';      // the column every table has, of no entry in its settings
function namesOfColumn(column, kindOnly, building) {
    if (kindOnly) return column?.kind?.() ?? (building && column?.heldKind || null);
    const names = column && column.names ? column.names() : null;
    return names && { get names() { return listOf(names).all; }, get marked() { return listOf(names).marked; },
        known: column.known ? column.known() : 'all', typed: names.length > VALUE_LIST_MAX };
}

/** '=' for "Empty" and '!=' for "Not empty" on a column of the dataset, also as the entry picked in its list; else null. */
const emptyAsked = (node) => (/^(obs|var)_/.test(node?.origData || '')
    ? { null: '=', '!null': '!=' }[emptyEntryCondition(node) || node.condition] || null : null);

/** Whether `name` was kept as `value`: a column of the dataset lost the parts in <...>, a grouping's did not. */
const keptAs = (name, value) => [htmlToText(name), htmlToText(name.replace(/</g, '&lt;'))].includes(value);

/** The kind DataTables gives a column with these texts, by its own rules; null for none, and for days no calendar has (typed by the filter). */
function typedKind(texts) {
    const rules = globalThis.jQuery?.fn?.dataTable?.ext.type.detect;
    const day = rules && impossibleDayType(texts);
    if (day === 'string') return 'words';
    if (!rules || !texts.length || day) return null;
    const settings = { oLanguage: { sDecimal: '' } };
    const guess = rules.find((is) => texts.every((text) => is(text, settings)));
    const type = guess ? guess(texts[0], settings) : '';
    return /num/.test(type) ? 'numbers' : type === 'date' ? 'days' : 'words';
}

/** `typedKind` of the texts that a column's cells have; made once for the cells a column gives. */
const kinds = new WeakMap();
export function kindOfCodes(codes, textOf) {
    if (!kinds.has(codes)) kinds.set(codes, typedKind([...new Set(codes)].map(textOf).filter((text) => text !== undefined && text !== '')));
    return kinds.get(codes);
}

const OF_WORDS = /^!?(contains|starts|ends)$/, OF_ORDER = /^([<>]=?|!?between)$/;
/** Whether a column of a kind lacks a condition: the table would leave it out and show every row. */
const LACKS = { numbers: (c) => OF_WORDS.test(c), days: (c) => OF_WORDS.test(c) || c === '<=' || c === '>=', words: (c) => OF_ORDER.test(c) };

const KNOWN = /^(!?=|[<>]=?|!?(null|contains|starts|ends|between)|without)$/;
const NO_CONDITION = { logic: '' };          // for an entry of a filter that is none
/** Whether a condition cannot be read (a link written by hand, a later release's): none at all, a group without its list, a comparison no column has, or a value that is no list of values.
 *  One without any value, or a "Between" with one end, is only unfinished. */
const unreadable = (node) => !node || typeof node !== 'object' || 'criteria' in node || 'logic' in node || badly(node);
const badly = ({ condition, value }) => !!condition && (!KNOWN.test(condition)
    || (value !== undefined && !/null$/.test(condition) && (!Array.isArray(value) || (!/^!?=$/.test(condition) && value.length > 0 && value.every((v) => v === null)))));

/** Whether a comparison still waits for a value: it filters nothing, also in a column that lacks it. */
const begun = ({ condition, value }) => !(value?.length >= (/between$/.test(condition) ? 2 : 1)) || value.some((v) => v === '' || v === null);

/**
 * What is to be said of a condition: null (nothing), `{name}` (the one name meant), `{none}` (its value, which no row has) or
 * `{refused: true}` (it cannot be told; its column of the kind `of` has no such condition; it is `unread`: it cannot be read at all; or its column is `gone`: none of the table's).
 * @param {Object} node - a condition as saved; `chosen`: an "Empty" chosen in the page (`asSaved`)
 * @param {(condition: Object) => ?{names: string[], marked: string[], known: string, typed: boolean}} namesOf - see `namesIn`
 */
export function judged(node, namesOf) {
    if (unreadable(node)) return { refused: true, unread: true };
    if (namesOf.lacks?.(node)) return { refused: true, gone: true };
    if (OF_WORDS.test(node?.condition) || OF_ORDER.test(node?.condition)) {
        const of = begun(node) ? null : namesOf(node, true);
        return LACKS[of]?.(node.condition) ? { refused: true, of } : null;
    }
    const empty = emptyAsked(node);
    const value = empty ? '' : (node?.condition === '=' || node?.condition === '!=') && Array.isArray(node.value) ? node.value[0] : null;
    if (typeof value !== 'string' || (empty ? node.chosen : value === '')) return null;
    const read = namesOf(node);
    if (!read || (!empty && (read.typed || read.names.includes(value)))) return null;
    const fits = [...new Set(read.marked.filter((name) => keptAs(name, value)))];
    if (!fits.length) return empty ? null : { none: value };
    const sure = fits.length === 1 && !read.typed && (read.known === 'all' || (!empty && read.known === 'names'));
    return sure && !(empty && read.names.includes('')) ? { name: fits[0] } : { refused: true };
}

/** Every condition of a filter, in order, an entry that is none too. */
const entriesOf = (node) => (Array.isArray(node?.criteria) ? node.criteria.flatMap((n) => (Array.isArray(n?.criteria) ? entriesOf(n) : [n])) : []);

/** The filters a table could not be built with, whatever the reason: refused as one that cannot be read. */
export const FAILED = new WeakSet();

/** The first condition of a filter that is refused, with the kind `of` its column where that is why; or null. */
export const refusedIn = (config, namesOf) => (FAILED.has(config) ? { refused: true, unread: true } : null) || entriesOf(config).map((node) => ({ ...node, ...judged(node, namesOf) })).find((node) => node.refused) || null;

/**
 * A saved filter as the table is built from it: with the names that are meant.
 * @param {Object} node - a condition, or a group of them; it is not changed
 * @param {boolean} [keepRefused] - a refused one as it is saved (for the cell subset, which says why it does not take it)
 * @returns {Object}
 */
export function savedAsWritten(node, namesOf, keepRefused = false, made = []) {
    if (!node) return node;          // no filter was saved
    if (Array.isArray(node.criteria)) return { ...node, criteria: node.criteria.map((n) => savedAsWritten(n || NO_CONDITION, namesOf, keepRefused, made)) };
    const is = judged(node, namesOf);
    const empty = emptyAsked(node);
    if (!is && OF_ORDER.test(node.condition) && node.value?.includes(null)) return { ...node, value: node.value.map((v) => v ?? '') };      // the end not typed
    if (!is || is.none !== undefined || (is.refused && keepRefused)) return node;
    if (is.unread || is.gone) {
        const at = !node?.origData || is.gone || namesOf.lacks?.(node) ? namesOf.stand : null;       // on a column the table has: a condition on another would be left out, and every row shown
        node = { condition: '=', ...node, ...(at && { data: at.searchBuilderTitle ?? at.title, origData: at.data, type: 'string' }) };
        delete node.logic; delete node.criteria;
    }
    const nth = is.refused && made.push(node.origData) && made.filter((key) => key === node.origData).length;       // several on one column: each its own
    // "is" or "is not" as it was asked, so that a value chosen again counts so
    return { ...node, condition: is.refused ? ((empty || node.condition).startsWith('!') ? '!=' : '=') : empty || node.condition, value: [is.refused ? UNTOLD + (nth > 1 ? ` (${nth})` : '') : is.name] };
}

/** Whether a table stands with the filter that would be built from `saved` now: with other cells a condition can be refused, or no longer. */
export function standsAsWritten(standing, saved, namesOf) {
    // as texts, and "Empty" in either form: a column on its way has it in another one than it is saved in
    const texts = (config) => JSON.stringify(conditionsOf(config).map((c) => [c.origData, emptyEntryCondition(c) || c.condition, String(c.value?.[0] ?? '')]));
    return texts(standing) === texts(savedAsWritten(saved, namesOf));
}

/**
 * The table's filter as it is saved: a refused condition as it came, and an "Empty" chosen in the page marked (`chosen`), which tells it from an
 * older release's. One the table was built with unmarked stays so: its column's names may still be on their way.
 * @param {Object} details - SearchBuilder's
 * @param {Object} saved - the filter as it came
 * @param {Object} built - the same as the table was built from it (`savedAsWritten`)
 */
export function asSaved(details, saved, built) {
    const unmarked = (config, key, empty) => conditionsOf(config).find((c) => c.origData === key && emptyAsked(c) === empty && !c.chosen);
    const indexOf = ({ origData, value }) => entriesOf(built).findIndex((c) => c?.origData === origData && c.value?.[0] === value?.[0]);
    const walk = (node) => {
        if (Array.isArray(node?.criteria)) return { ...node, criteria: node.criteria.map(walk) };
        if (isUntold(node?.value?.[0])) {
            const at = indexOf(node);
            return at >= 0 ? entriesOf(saved)[at] : { ...node, value: [] };           // of no condition it was made for: not a value
        }
        const empty = emptyAsked(node);
        return empty && !unmarked(built, node.origData, empty) ? { ...node, chosen: true } : node;
    };
    return walk(details);
}
