/**
 * The names given by hand to a table's columns that show ONE GROUP's numbers (a group's statistic, and a formula or a drawn line that
 * reads one): over another dataset they are kept aside with the names of groups (names-of-dataset.js). A name given to any other column
 * (an age, a gene, an embedding) names no cells and stays. A formula's text and a line's title are written with the names their columns
 * had, so they are written anew with the generated ones.
 *
 * Pure, so Node tests cover it.
 */
import { getColumnKey } from './column-key.js';
import { toSlots, fromSlots } from './formula.js';
import { derivedName, isDerived, isFormula } from './line-select.js';
import { STATISTIC_INFO } from './group-statistics.js';
import { groupKeyOf, layerOf, statOf } from './group-stat-model.js';

/** A copy of `object` without `keys`. */
export const without = (object, ...keys) => { const copy = { ...object }; for (const key of keys) delete copy[key]; return copy; };

/** One group's numbers: the column names the group by its key, beside a statistic or the group's name as it was chosen. */
const isStatistic = (column) => !!column && ('stat' in column || 'groupWas' in column) && !!groupKeyOf(column);
/** The columns a formula or a line reads. */
const operandsOf = (column) => (isFormula(column) ? column.formula.of : isDerived(column) ? [column.expr.y, column.expr.x] : []);
const MAX_DEPTH = 16;             // formulas that read each other end here

/** Reads the columns of one table. */
function readerOf(columns) {
    const byKey = new Map(columns.map((c) => [getColumnKey(c), c]));
    const columnOf = (ref) => (ref && ref.col ? byKey.get(ref.col) : ref) || null;
    const readsGroup = (column, depth = 0) => isStatistic(column)
        || (depth < MAX_DEPTH && operandsOf(column).some((ref) => readsGroup(columnOf(ref), depth + 1)));

    /** The name a statistic has by itself; `now` when that is the same but for the threshold it says. */
    function statisticTitle(column, now) {
        const group = `${(Array.isArray(column.groupWas) ? column.groupWas : groupKeyOf(column)).join(' | ')}: ${STATISTIC_INFO.find((m) => m.value === statOf(column)).menu}`;
        const layer = ` \u00b7 ${layerOf(column)}`;
        const same = typeof now === 'string' && now.startsWith(group) && now.endsWith(layer)
            && /^(?: \(> [^)]*\))?$/.test(now.slice(group.length, now.length - layer.length));
        return same ? now : group + layer;
    }

    /** What a column is called where no group has a name given by hand; `now`: what it is called in the text that is written anew. */
    function plain(ref, now, depth = 0) {
        const column = columnOf(ref);
        if (isStatistic(column)) return statisticTitle(column, now);
        if (column && depth < MAX_DEPTH && readsGroup(column)) return titleOf(column, depth + 1);
        if (now !== undefined) return now;
        const own = column && !ref.col ? columns.find((c) => c.name && getColumnKey(c) === getColumnKey(column)) : column;
        if (own && own.name) return own.name;
        return column ? (isFormula(column) ? column.formula.text : `${column.key}${column.column ? `:${column.column}` : ''}`) : ref.col;
    }

    /** The title of a formula or a line that reads a group, with the generated names. */
    function titleOf(column, depth = 0) {
        if (!isFormula(column)) return derivedName(plain(column.expr.y, undefined, depth), plain(column.expr.x, undefined, depth), column.expr.m);
        const { formula } = column;
        let names = [];
        try {
            const written = toSlots(formula.text, (name) => name);
            if (written.f === formula.f && written.of.length === formula.of.length) names = written.of;      // which name stands for which column
        } catch { /* a text that cannot be read is written from the columns */ }
        return fromSlots(formula, (ref) => plain(ref, names[formula.of.indexOf(ref)], depth));
    }

    return { readsGroup, titleOf, plain };
}

/** Whether a table has a column whose name is of a group. */
export const readsGroups = (columns) => { const { readsGroup } = readerOf(columns); return columns.some((c) => readsGroup(c)); };

/** What each column of a group is called by itself: `Map column key -> text`. */
export function generatedNames(columns) {
    const { readsGroup, titleOf, plain } = readerOf(columns);
    return new Map(columns.filter((c) => readsGroup(c)).map((c) => [getColumnKey(c), isStatistic(c) ? plain(c) : titleOf(c)]));
}

const reads = ({ formula }) => JSON.stringify([formula.f, formula.of]);
/** What a line is titled by: a name of its own, else its key (written when it was drawn). */
const lineTitle = (column) => column.name || column.key;
const titleNow = (column) => column.name || (isFormula(column) ? column.formula.text : column.key);

/** A filter with the conditions that find a column by its title (the keys of older releases) tied to the column itself. */
function tied(filter, columns, retitled) {
    const keys = new Set(columns.map(getColumnKey));
    const walk = (node) => {
        if (!node || typeof node !== 'object') return node;
        if (Array.isArray(node.criteria)) return { ...node, criteria: node.criteria.map(walk) };
        const key = keys.has(node.origData) ? null : retitled.get(node.data);
        return key ? { ...node, origData: key } : node;
    };
    return walk(filter);
}

/** `{rest, columns}`: the table's settings without the names of its columns that are of a group, and those names (`columns` empty: none). */
export function takeColumnNames(settings) {
    const { readsGroup, titleOf } = readerOf(settings.columns);
    const taken = [];
    const retitled = new Map();
    const columns = settings.columns.map((column) => {
        if (!readsGroup(column)) return column;
        const { name, ...bare } = column;
        const names = {};
        let next = bare;
        if (isFormula(column)) {
            const text = titleOf(column);
            if (name) names.name = name;
            if (text !== column.formula.text) {
                Object.assign(names, { text: column.formula.text, reads: reads(column) });
                next = { ...bare, formula: { ...column.formula, text } };
            }
        } else if (isDerived(column)) {
            const text = titleOf(column);
            if (text === lineTitle(column)) return column;
            names.line = lineTitle(column);
            if (text !== column.key) next = { ...bare, name: text };             // its key is what the filter finds it by: it stays
        } else if (name) names.name = name;
        if (!Object.keys(names).length) return column;
        taken.push({ of: getColumnKey(column), ...names });
        retitled.set(titleNow(column), getColumnKey(column));
        return next;
    });
    if (!taken.length) return { rest: settings, columns: [] };
    const filter = settings.searchBuilderConfig;
    return { rest: { ...settings, columns, ...(filter ? { searchBuilderConfig: tied(filter, settings.columns, retitled) } : {}) }, columns: taken };
}

/** The columns with these names; one named here since keeps its name, and a formula written anew its text. */
export function putColumnNames(columns, names) {
    const { titleOf, readsGroup } = readerOf(columns);
    return columns.map((column) => {
        const found = names.find((n) => n.of === getColumnKey(column));
        if (!found || !readsGroup(column)) return column;
        if (found.line && isDerived(column)) {
            if (column.name && column.name !== titleOf(column)) return column;
            const bare = without(column, 'name');
            return found.line === column.key ? bare : { ...bare, name: found.line };
        }
        const next = found.name && !column.name ? { ...column, name: found.name } : column;
        return found.text && isFormula(column) && found.reads === reads(column) ? { ...next, formula: { ...column.formula, text: found.text } } : next;
    });
}
