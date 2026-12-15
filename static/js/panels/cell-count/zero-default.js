/**
 * The zero bin of a new numeric input (design "one binning editor" A1): choosing a column or a gene as an input of a
 * count plot with at least a quarter of its values exactly 0 (and none below) turns **Zero as its own bin** on, once, as one
 * undoable step, as a new grouping factor does (SHR-15).
 *
 * "New" is what this session did: a mark is set when the user chooses the source for an input and nowhere else, so a link, a
 * session, a panel set, a reload, an undo, a duplicated panel, a mode switch, a swap of X and Y and Save as grouping never
 * decide anything. The mark is taken off on the first grid reply that carries the input's scan, whatever the answer, and the
 * zero bin is then an ordinary stored key: unticking it keeps it off.
 */
import { stableStringify } from '../../utils/url-history.js';
import { sourceName } from '../../utils/cell-grouping.js';
import { EDITOR_WORDS as W } from '../../utils/vocabulary-binning.js';
import { rowsOf } from './controls-model.js';

const keyOf = (field, source) => `${field}\u0001${stableStringify(source)}`;
/** The reply of a data-derived binning carries the scan the zero bin decides from. */
const scanned = (info) => !!info && typeof info.zero_bin_default === 'boolean';

/**
 * The inputs whose zero bin is switched on now, and the marks left.
 * @param {Set<string>} marks - the marks, taken off for every input decided (an input that is not binned is decided too: no)
 * @param {Object} drawn - the config the grid was made for
 * @param {Object} now - the config now
 * @param {Object<string, Object>} infos - each input's axis of the reply, with `drawnSource`, the source it was made for
 * @returns {string[]} the fields to switch on
 */
// export-unused-ok: the decision is read by its Node tests
export function zeroBinFields(marks, drawn, now, infos) {
    const binned = rowsOf(drawn.mode).binned;
    const out = [];
    for (const [field, info] of Object.entries(infos || {})) {
        const p = drawn[field];
        if (!p || !info || !scanned(info) || stableStringify(info.drawnSource) !== stableStringify(p.source)) continue;
        if (!marks.delete(keyOf(field, p.source))) continue;
        const cur = now[field];
        if (binned.includes(field) && p.binning === undefined && cur && cur.binning === undefined
            && stableStringify(cur.source) === stableStringify(p.source) && info.zero_bin_default === true) out.push(field);
    }
    return out;
}

/** The marks of one panel. */
export function createZeroDefault() {
    const marks = new Set();
    return {
        /** The user chose `source` for input `field`. */
        mark: (field, source) => { marks.add(keyOf(field, source)); },
        /**
         * Decide for the grid just drawn: the zero bin of every marked input that wants it, as one step (made after this paint).
         * @param {{config: Object, infos: Object, titleOf: Function}} m - the controls' model
         * @param {(next: Object, label: string) => void} commit
         * @param {() => Object} current - the config when the step is made
         */
        settle(m, commit, current) {
            if (!marks.size) return;
            const drawn = m.drawn || m.config;
            const fields = zeroBinFields(marks, drawn, m.config, m.infos);
            if (!fields.length) return;
            const label = W.undo.zeroNew(fields.map((f) => sourceName(m.config[f].source, m.titleOf)).join(' and '));
            setTimeout(() => {
                const next = { ...current() };
                for (const f of fields) if (next[f]) next[f] = { ...next[f], binning: { method: 'equal_width', zero_bin: true } };
                commit(next, label);
            }, 0);
        }
    };
}
