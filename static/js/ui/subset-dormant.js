/**
 * The dormant parts of the subset filter in the subset dialog: what the user's filter (the intent, utils/subset-carry.js) holds that this
 * dataset lacks, so it does not apply here but stays for a dataset that has it. The dialog shows them in the "Not in this dataset" block of
 * the level lists (ui/level-list.js), ticked: under a condition the values its column lacks, and apart the conditions on a column the dataset
 * lacks. Forgetting one is the only way it leaves the filter (an edit of the applied part never drops it); Every cell (the switch off) clears
 * them with the rest. The state is a `dormant` list of values on each editor condition, and a list of whole conditions (`whole`).
 */

import { levelAbsentBlock } from './level-list.js';
import { describeCondition } from '../utils/subset.js';

const WORDS = Object.freeze({ heading: 'Not in this dataset', ticked: 'kept for other datasets', unticked: 'unticked, not in this dataset' });
const isText = (c) => !c.any && !c.all && (c.op === 'in' || c.op === 'not_in');

/** The words that say Every cell clears the dormant parts. */
export const DORMANT_CLEARED_NOTE = 'Every cell: the filter kept for other datasets is cleared too.';

/**
 * Put `dormant` (from `dormantOf`) into the editor: the values of a text condition go on the condition of the same column and operator that
 * applied (`cond.dormant`); every other dormant condition is returned, to be listed whole. Clears the old marks first.
 * @param {Object[]} conditions - the editor rows (changed)
 * @param {Object[]} dormant
 * @returns {Object[]} the whole conditions
 */
export function placeDormant(conditions, dormant) {
    for (const c of conditions) delete c.dormant;
    const whole = [];
    for (const d of dormant || []) {
        const row = isText(d) ? conditions.find((c) => isText(c) && c.col === d.col && c.op === d.op) : null;
        if (row) row.dormant = [...new Set([...(row.dormant || []), ...d.values.map(String)])];
        else whole.push(d);
    }
    return whole;
}

/** The dormant parts standing now, as conditions: each row's remembered values and the whole conditions. */
export function standingDormant(conditions, whole) {
    const fromRows = conditions.filter((c) => c.dormant && c.dormant.length).map((c) => ({ col: c.col, op: c.op, values: [...c.dormant] }));
    return [...fromRows, ...whole];
}

/** The block "Not in this dataset" under a condition: its remembered values. Null when it has none. */
export function valuesBlock(el, cond, onChange) {
    if (!cond.dormant || !cond.dormant.length) return null;
    const mode = {
        absent: cond.dormant.map((v) => ({ id: v, ticked: true })),
        absentWords: WORDS,
        onForget: (id) => { cond.dormant = cond.dormant.filter((v) => v !== id); if (!cond.dormant.length) delete cond.dormant; onChange(); },
        onForgetAll: () => { delete cond.dormant; onChange(); }
    };
    return levelAbsentBlock({ el, prefix: 'subset', mode });
}

/** The block "Not in this dataset" of whole conditions (a column the dataset lacks). `whole` is changed by a Forget. Null when it is empty. */
export function wholeBlock(el, whole, onChange) {
    if (!whole.length) return null;
    const mode = {
        absent: whole.map((c, i) => ({ id: String(i), label: describeCondition(c), ticked: true })),
        absentWords: WORDS,
        onForget: (id) => { whole.splice(Number(id), 1); onChange(); },
        onForgetAll: () => { whole.length = 0; onChange(); }
    };
    return levelAbsentBlock({ el, prefix: 'subset', mode });
}
