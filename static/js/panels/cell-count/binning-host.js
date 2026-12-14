/**
 * The Cell Count Plot as a host of the shared binning editor (panels/partition-options/binning-control.js): what the
 * editor is given for one numeric input, and how what it gives back is stored. The editor is the Cell Grouping's own;
 * this is the count plot's profile (utils/binning-profile.js), its "Bins drawn" row, and its stored form.
 */
import { countProfile } from '../../utils/binning-profile.js';
import { normalizeBinning } from '../../utils/binning.js';
import { binSpacingOf } from '../../utils/count-plot-model.js';
import { EDITOR_WORDS as W } from '../../utils/vocabulary-binning.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { collectedLevels } from '../../utils/pie-slices.js';

const C = VOCABULARY.countPlot;
let _group = 0;
const fmt = (n) => Number(n).toLocaleString('en-US');

/**
 * The input a binning editor's commit stores: the binning under the count profile (the mode's own limit: an input's
 * smaller one is the editor's to enforce on typing), and a binning that is the profile's
 * default (equal width, nothing else) not written at all.
 * @param {Object} next - the input with the binning the editor made
 * @param {import('../../utils/binning.js').BinningProfile} profile
 */
// export-unused-ok: the count plot's stored form is read by its Node tests
export function storeInput(next, profile) {
    const binning = normalizeBinning(next.binning, profile).binning;
    const out = { ...next, binning };
    if (binning.method === profile.method && Object.keys(binning).length === 1) delete out.binning;
    return out;
}

/** The "Bins drawn" row of a histogram's or a 2D histogram's axis (WP-9): evenly, or each bin as wide as its values. */
function spacingRow(el, value, set) {
    const group = `pbc-spacing-${++_group}`;
    const drawn = (choice, text, tip) => {
        const input = el('input', { type: 'radio', name: group, value: choice, class: `pbc-spacing-${choice}`, checked: value === choice,
            on: { change: () => { if (input.checked && value !== choice) set(choice); } } });
        return el('label', { class: 'pbc-radio az-pop-check', title: tip }, input, ` ${text}`);
    };
    return el('div', { class: 'pbc-row pbc-spacing az-pop-field' },
        el('div', { class: 'pbc-edges', role: 'radiogroup', aria: { label: W.fields.binsDrawn } }, el('span', { class: 'pbc-field__name az-pop-field__label', text: W.fields.binsDrawn }),
            drawn('even', W.even, W.tips.even), drawn('value', W.value, W.tips.value)));
}

/**
 * The bins with their cells, read-only (a count plot's levels are its own: a name or a color is the grouping's to give).
 * @param {Function} el
 * @param {?Object} info - this input's part of the grid reply: `levels` and `counts`
 * @param {Map<string, string>} labels - the default label of each level
 * @param {?{max: number}} collect - a pie's limit, for a number read by its values: the smallest values beyond it are in other
 * @returns {?HTMLElement}
 */
function binList(el, info, labels, collect) {
    if (!info || !Array.isArray(info.levels) || !Array.isArray(info.counts)) return null;
    const real = info.levels.map((id, i) => i).filter((i) => !info.levels[i].startsWith('@'));
    const gone = collect ? collectedLevels(real.map((i) => info.counts[i]), collect.max) : new Set();
    const goneAt = new Set([...gone].map((k) => real[k]));
    const rows = info.levels.map((id, i) => el('li', { class: `cgrp-level${goneAt.has(i) ? ' is-collected' : ''}`, data: { id } },
        el('span', { class: 'cgrp-level__label', text: labels.get(id) || id }), ...(goneAt.has(i) ? [el('span', { class: 'ccnt-level__other', text: RING_WORDS.slices.inOther })] : []),
        el('span', { class: 'cgrp-level__n', text: fmt(info.counts[i]) })));
    return rows.length ? el('ul', { class: 'cgrp-levels cgrp-bins ccnt-bin-list', role: 'list' }, ...(gone.size ? [el('li', { class: 'ccnt-bin-list__head', text: RING_WORDS.slices.listHead(gone.size) })] : []), rows) : null;
}

/**
 * What `mountBinningControl` is given for input `field` of the plot.
 * @param {Object} o
 * @param {Function} o.el - the DOM builder
 * @param {string} o.field - 'x', 'y', 'split', ...
 * @param {Object} o.config - the plot's config now
 * @param {?Object} o.info - this input's part of the grid reply
 * @param {?Object} o.histogram - its distribution, once it has come (asked when the editor opens)
 * @param {Map<string, string>} [o.labels] - the default label of each level
 * @param {() => Object} o.model - the panel's current model (`config`, `titleOf`)
 * @param {(config: Object, label: string) => void} o.commit - one undoable step
 * @param {() => void} o.close
 */
export function bindingCtx({ el, field, config, info, histogram, labels = new Map(), model, commit, close }) {
    const profile = countProfile(config.mode, field, config);
    const p = config[field];
    // a 2D histogram and a histogram only; a density is smoothed on a linear grid
    const drawn = ['hist2d', 'histogram'].includes(config.mode) && ['x', 'y'].includes(field);
    return {
        partitioning: p, info: histogram ? { ...info, histogram } : info, profile, titleOf: model().titleOf, levels: binList(el, info, labels, p.binning && p.binning.method === 'categories' ? profile.collect : null),
        commit: (next, label) => {
            const c = model().config;
            commit({ ...c, [field]: storeInput(next, countProfile(c.mode)) }, label);
        },
        rows: drawn ? [spacingRow(el, binSpacingOf(config, field), (value) => {
            const c = model().config;
            commit({ ...c, binSpacing: { ...c.binSpacing, [field]: value } }, `${value === 'even' ? 'even' : 'value-placed'} bins of ${C.rows[field] || field}`);
        })] : [],
        close
    };
}
