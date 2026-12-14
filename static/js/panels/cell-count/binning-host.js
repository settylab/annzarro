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
import { pieMarks, slicesAreBins } from '../../utils/pie-slices.js';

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

/** The swatch of the colour a level is drawn in (an empty outlined one while the plot has not drawn it yet). */
export const swatch = (el, colour) => el('span', { class: `ccnt-swatch${colour ? '' : ' is-empty'}`, ...(colour ? { style: `background:${colour}` } : {}), aria: { hidden: 'true' } });

/**
 * The bins with their cells, read-only (a count plot's levels are its own: a name or a colour is the grouping's to give). On a pie each
 * row has a swatch of the colour the plot draws it in (what `drawn` says: the figure's, never computed here), a run of thin bins drawn
 * together is bracketed by a line that names the drawn range and its rows are tagged "merged", and a value that goes into other has the
 * grey of the other slice and "in other".
 * @param {Function} el
 * @param {?Object} info - this input's part of the grid reply: `levels` and `counts`
 * @param {Map<string, string>} labels - the default label of each level
 * @param {?{collect: {minShare: number, max: ?number}, bins: boolean, drawn: ?{colours: Object, names: Object}}} pie - given for a pie
 * @returns {?HTMLElement}
 */
function binList(el, info, labels, pie) {
    if (!info || !Array.isArray(info.levels) || !Array.isArray(info.counts)) return null;
    const marks = pie ? pieMarks(info.levels, info.counts, pie.collect, pie.bins) : { runs: [], other: new Set() };
    const colours = pie && pie.drawn && pie.drawn.colours.x ? pie.drawn.colours.x : new Map();
    const names = pie && pie.drawn && pie.drawn.names.x ? pie.drawn.names.x : new Map();
    const runOf = new Map(marks.runs.flatMap(([f, t]) => Array.from({ length: t - f + 1 }, (_, k) => [f + k, f])));
    const rows = info.levels.flatMap((id, i) => {
        const merged = runOf.has(i);
        const other = marks.other.has(i);
        const colour = other ? colours.get('@other') : colours.get(id);
        const li = el('li', { class: `cgrp-level${merged ? ' is-merged' : ''}${other ? ' is-collected' : ''}`, data: { id } },
            ...(pie ? [swatch(el, colour)] : []), el('span', { class: 'cgrp-level__label', text: labels.get(id) || id }),
            ...(merged || other ? [el('span', { class: 'ccnt-level__other', text: merged ? RING_WORDS.slices.merged : RING_WORDS.slices.inOther })] : []),
            el('span', { class: 'cgrp-level__n', text: fmt(info.counts[i]) }));
        const last = merged ? marks.runs.find(([f]) => f === runOf.get(i))[1] : -1;
        const head = merged && runOf.get(i) === i ? [el('li', { class: 'ccnt-bin-list__run', text: RING_WORDS.slices.run(names.get(id) || `${labels.get(id) || id} … ${labels.get(info.levels[last]) || info.levels[last]}`) })] : [];
        return [...head, li];
    });
    const head = marks.other.size ? [el('li', { class: 'ccnt-bin-list__head', text: RING_WORDS.slices.listHead(marks.other.size) })] : [];
    return rows.length ? el('ul', { class: 'cgrp-levels cgrp-bins ccnt-bin-list', role: 'list' }, ...head, rows) : null;
}

/**
 * What `mountBinningControl` is given for input `field` of the plot.
 * @param {Object} o
 * @param {Function} o.el - the DOM builder
 * @param {string} o.field - 'x', 'y', 'split', ...
 * @param {Object} o.config - the plot's config now
 * @param {?Object} o.info - this input's part of the grid reply
 * @param {?{colours: Object, names: Object}} [o.slices] - what the plot drew each level in (a pie's slices), for the list's swatches
 * @param {?Object} o.histogram - its distribution, once it has come (asked when the editor opens)
 * @param {Map<string, string>} [o.labels] - the default label of each level
 * @param {() => Object} o.model - the panel's current model (`config`, `titleOf`)
 * @param {(config: Object, label: string) => void} o.commit - one undoable step
 * @param {() => void} o.close
 */
export function bindingCtx({ el, field, config, info, histogram, labels = new Map(), slices = null, model, commit, close }) {
    const profile = countProfile(config.mode, field, config);
    const p = config[field];
    // a 2D histogram and a histogram only; a density is smoothed on a linear grid
    const drawn = ['hist2d', 'histogram'].includes(config.mode) && ['x', 'y'].includes(field);
    return {
        partitioning: p, info: histogram ? { ...info, histogram } : info, profile, titleOf: model().titleOf, levels: binList(el, info, labels, profile.collect && field === 'x' ? { collect: profile.collect, bins: !!info && slicesAreBins(p, info.levels), drawn: slices } : null),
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
