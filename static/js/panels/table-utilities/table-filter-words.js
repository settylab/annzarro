/**
 * A table's filter said in words, for the line under its bar (table-filter-bar.js). No DOM.
 */
import { isDerived } from '../../utils/line-select.js';
import { getColumnKey } from '../../utils/column-key.js';
import { emptyEntryCondition, typedDay } from '../../utils/search-builder.js';

const SIGNS = { '<=': '\u2264', '>=': '\u2265', '!=': '\u2260' };
const WORDS = { null: 'is empty', '!null': 'is not empty', '!between': 'not between', '!contains': 'does not contain',
    starts: 'starts with', '!starts': 'does not start with', ends: 'ends with', '!ends': 'does not end with' };

/** Whether a typed value counts: a date only once it is a whole, real day, as the table asks (plainDateConditions). */
const given = (node) => (v) => (node.type === 'date' ? typedDay(v) !== null : v !== '' && v !== null && v !== undefined);
/** "Between" filters nothing until both its ends are typed. */
const bothEnds = (node) => !node.condition.includes('between') || ((node.value || []).length > 1 && node.value.every(given(node)));

const written = (node) => !!(node.data && node.condition)
    && (node.condition === 'null' || node.condition === '!null' || emptyEntryCondition(node) || bothEnds(node) && (node.value || []).some(given(node)));

/**
 * The conditions in words, "pct_mito ≤ 5 and (cluster = A or cluster = B)", and how many are written.
 *
 * A condition on the column a drawn line made (an unedited one: a formula the user wrote or edited is said like any column) is
 * not spelled out. Those that every row must pass, the conditions of an outermost AND, are counted at the end ("2 drawn
 * lines"); one inside a group or beside an "or" is said where it stands ("cluster = A or a drawn line").
 * @param {Object} details - SearchBuilder's
 * @param {Array<Object>} [columns] - the table's
 * @returns {{text: string, count: number, drawn: number}} `drawn`: how many of the conditions are lines
 */
export function filterSummary(details, columns = []) {
    const lines = new Set((columns || []).filter(isDerived).map(getColumnKey));
    const out = { text: '', count: 0, drawn: 0 };
    let atEnd = 0;
    const say = (group, outermost) => {
        if (!group || !Array.isArray(group.criteria)) return '';
        return group.criteria.map((node) => {
            if (node.criteria) {
                const inner = say(node, false);
                return inner && `(${inner})`;
            }
            if (!written(node)) return '';
            out.count++;
            if (lines.has(node.origData)) {
                out.drawn++;
                if (!outermost || group.logic === 'OR') return 'a drawn line';
                atEnd++;
                return '';
            }
            const condition = emptyEntryCondition(node) || node.condition;      // "no value" picked in a list
            const value = (node.value || []).join(node.condition.includes('between') ? ' and ' : ', ');
            return [node.data, SIGNS[condition] || WORDS[condition] || condition, value].filter(Boolean).join(' ');
        }).filter(Boolean).join(group.logic === 'OR' ? ' or ' : ' and ');
    };
    const text = say(details, true);
    out.text = [text, atEnd ? `${atEnd} drawn line${atEnd > 1 ? 's' : ''}` : ''].filter(Boolean).join(' \u00b7 ');
    return out;
}
