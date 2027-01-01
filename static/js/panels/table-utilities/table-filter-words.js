/**
 * A table's filter said in words, for the line under its bar (table-filter-bar.js). No DOM.
 */
import { isDerived } from '../../utils/line-select.js';
import { getColumnKey } from '../../utils/column-key.js';
import { emptyEntryCondition, typedDay } from '../../utils/search-builder.js';
import { judged } from '../../utils/saved-names.js';

const SIGNS = { '<=': '\u2264', '>=': '\u2265', '!=': '\u2260' };
const WORDS = { null: 'is empty', '!null': 'is not empty', '!between': 'not between', '!contains': 'does not contain',
    starts: 'starts with', '!starts': 'does not start with', ends: 'ends with', '!ends': 'does not end with' };

/** Whether a typed value counts: a date only once it is a whole, real day, as the table asks (plainDateConditions). */
const given = (node) => (v) => (node.type === 'date' ? typedDay(v) !== null : v !== '' && v !== null && v !== undefined);
const valuesOf = (node) => (Array.isArray(node.value) ? node.value : []);
/** "Between" filters nothing until both its ends are typed. */
const bothEnds = (node) => !node.condition.includes('between') || (valuesOf(node).length > 1 && valuesOf(node).every(given(node)));

const written = (node) => !!(node.data && node.condition)
    && (node.condition === 'null' || node.condition === '!null' || emptyEntryCondition(node) || bothEnds(node) && valuesOf(node).some(given(node)));

/**
 * The conditions in words, "pct_mito ≤ 5 and (cluster = A or cluster = B)", and how many are written.
 *
 * A condition on the column a drawn line made (an unedited one: a formula the user wrote or edited is said like any column) is
 * not spelled out. Those that every row must pass, the conditions of an outermost AND, are counted at the end ("2 drawn
 * lines"); one inside a group or beside an "or" is said where it stands ("cluster = A or a drawn line").
 * @param {Object} details - SearchBuilder's
 * @param {Array<Object>} [columns] - the table's
 * @param {(condition: Object) => (?string[])} [namesOf] - the names of a condition's column (utils/saved-names.js namesIn): a value that is none, or cannot be told, is said
 * @returns {{text: string, count: number, drawn: number}} `drawn`: how many of the conditions are lines
 */
export function filterSummary(details, columns = [], namesOf = () => null) {
    const lines = new Set((columns || []).filter(isDerived).map(getColumnKey));
    const out = { text: '', count: 0, drawn: 0 };
    let atEnd = 0;
    const say = (group, outermost) => {
        if (!group || !Array.isArray(group.criteria)) return '';
        return group.criteria.map((node) => {
            if (Array.isArray(node?.criteria)) {
                const inner = say(node, false);
                return inner && `(${inner})`;
            }
            const is = judged(node, namesOf);
            const why = is?.refused && (is.of ? `cannot be used on a column of ${is.of}` : is.unread ? 'cannot be read' : is.gone ? 'the table has no such column' : 'cannot be told');
            if (!is?.unread && !is?.gone && !written(node)) return '';
            out.count++;
            if (is?.unread || is?.gone) return `${node?.data || 'a condition'} (${why}: choose the condition again)`;
            if (lines.has(node.origData)) {
                out.drawn++;
                if (!outermost || group.logic === 'OR') return 'a drawn line';
                atEnd++;
                return '';
            }
            const condition = emptyEntryCondition(node) || node.condition;      // "no value" picked in a list
            const value = valuesOf(node).join(node.condition.includes('between') ? ' and ' : ', ');
            return [node.data, SIGNS[condition] || WORDS[condition] || condition, value,
                is?.none !== undefined && `(no row has "${is.none}")`, why && `(${why}: choose the condition again)`].filter(Boolean).join(' ');
        }).filter(Boolean).join(group.logic === 'OR' ? ' or ' : ' and ');
    };
    const text = say(details, true);
    out.text = [text, atEnd ? `${atEnd} drawn line${atEnd > 1 ? 's' : ''}` : ''].filter(Boolean).join(' \u00b7 ');
    return out;
}

/** How many conditions of a filter have no column: begun and not finished, or lost by a release before (0.9.13 and later lose none). They filter nothing. */
export const withoutColumn = (group) => (Array.isArray(group?.criteria) ? group.criteria : []).reduce((n, it) => n + (Array.isArray(it?.criteria) ? withoutColumn(it)
    : Number(!!it && typeof it === 'object' && !('logic' in it) && !it.data && !it.origData && !it.condition)), 0);

/** Why a condition is refused (utils/saved-names.js refusedIn), the same words for the table, a plot and the cell subset. */
export function refusal(node) {
    const of = node.data ? `The condition on "${node.data}"` : 'A condition of the filter';
    if (node.unread) return `${of} cannot be read: choose the condition again.`;
    if (node.gone) return `${of} cannot be applied, the table has no such column: choose the condition again.`;
    const text = filterSummary({ criteria: [node] }).text;
    return node.of ? `"${text}" cannot be used on a column of ${node.of}: choose the condition again.` : `It cannot be told which cells "${text}" means: choose the condition again.`;
}
