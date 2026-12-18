/**
 * "Split by another column" (cell-count/controls.js pickAnother): each option of the input's list whose levels are over the cap the refusal named
 * is greyed with its count ("sample: 46 levels, at most 8"). Moved out of the controls so that file stays within its length.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { getSource } from '../../utils/source-registry.js';
import { groupingEntry, decodeSet } from '../../utils/axis-aggregate.js';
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
export function markOverCap({ select, row, m, cap, onGrouping, onList }) {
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
