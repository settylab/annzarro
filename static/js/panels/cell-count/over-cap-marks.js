/**
 * An input's own list opened in place (a way out of the Count Plot's notices, cell-count/controls.js `reveal`): "Choose X" opens the
 * input that is not set; "Split by another column" opens the list with each option whose levels are over the cap the refusal named
 * greyed with its count ("sample: 46 levels, at most 8").
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { getSource } from '../../utils/source-registry.js';
import { groupingEntry, decodeSet, isAggregate, isGroupingSetting } from '../../utils/axis-aggregate.js';
import { sourceFromSetting } from './controls-model.js';

const C = VOCABULARY.countPlot;

/**
 * @param {Object} o
 * @param {HTMLSelectElement} o.select - the list the user picks in
 * @param {Object} o.row - the input's row (its `setting` and `key`)
 * @param {{levelCountOf: Function}} o.m - the model now
 * @param {number} o.cap - the most levels the input takes
 * @param {boolean} o.onGrouping - the options are Cell groupings
 * @param {boolean} o.onList - the options are a layer's items
 */
function markOverCap({ select, row, m, cap, onGrouping, onList }) {
    for (const opt of select.options) {
        if (opt.dataset.plain === undefined) opt.dataset.plain = opt.textContent;
        if (!opt.value) continue;
        let n = null;
        if (onGrouping) {
            // the groups of a grouping once it has been read, a table's two
            const picked = groupingEntry().parse(opt.value);
            n = picked && !picked.make ? groupingEntry().levelCount(picked) : null;
        } else if (onList) {
            // a grouping's groups are known once it has been read (its provider says); a gene or a signature has none to count
            const set = decodeSet(opt.value);
            const levelCount = set && getSource(set.type).aggregate.levelCount;
            if (levelCount) n = levelCount(set.entry);
        } else {
            const s = { ...row.setting, [select === row.key ? 'key' : 'column']: opt.value };
            n = m.levelCountOf(sourceFromSetting(s));
        }
        const over = Number.isFinite(n) && n > cap;
        opt.disabled = over;
        opt.textContent = over ? C.wayOut.overCap(opt.dataset.plain, n, cap) : opt.dataset.plain;
    }
}

/**
 * Focus and open the list an input is chosen in: its type list while it is not set, else its key list, its columns or its
 * layer's items, with the ones over the cap marked. Choosing one is the input's ordinary change.
 * @param {Object} row - the input's row (cell-count/controls.js selectsRow)
 * @param {Object} m - the model now
 * @param {string} field - 'x', 'y', 'split' or 'factor'
 */
export function pickAnother(row, m, field) {
    const cap = m.levelCap ? m.levelCap(field) : null;
    // a row on a layer picks in its item list (a grouping under Cell groupings); any other row, in its key list or its columns
    const onGrouping = !!(row.setting && row.column.__aggregate && !row.numeric && isGroupingSetting(row.setting));
    const onList = onGrouping || !!(row.setting && row.column.__aggregate && (row.setting.type === 'layer' || isAggregate(row.setting)));
    const select = !m.config[field] ? row.type : onList ? row.column : (row.setting && row.setting.type === 'obs' ? row.key : row.column);
    if (cap !== null && m.levelCountOf && row.setting) markOverCap({ select, row, m, cap, onGrouping, onList });
    setTimeout(() => {
        if (!select.isConnected) return;
        select.focus();
        try { select.showPicker(); } catch { /* a select that cannot open itself is focused */ }
    }, 0);
}
