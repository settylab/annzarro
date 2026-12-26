/**
 * What the page's normalisers make of a RAW stored configuration, as vectors for the Python port the plot specification's numbers read through
 * (annzarro/agent/plotspec/evaluators/_normalize.py, held to these by annzarro/tests/agent/plotspec/test_normalize.py).
 *
 * Both sides are fed the same raw configuration (a JSON round trip of it, as a stored document is). `grouping` vectors hold `normalizeGrouping(raw).recipe` and
 * `ruleOf` of its order; `cell-gene` vectors hold `normalizeCellGene(raw).config` and the scale and the Center `barSettings` hands the colour bar.
 *
 * Rewrite with `UPDATE_VECTORS=1 node --test annzarro/tests/js/normalize-vectors.test.mjs` after a deliberate change.
 * Run:  node --test annzarro/tests/js/normalize-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const { normalizeGrouping, STATISTIC_IDS } = await import('../../../static/js/utils/cell-grouping.js');
const { ruleOf } = await import('../../../static/js/utils/order-schema.js');
const { normalizeCellGene } = await import('../../../static/js/panels/cell-gene/sections.js');
const O = await import('../../../static/js/panels/cell-gene/options.js');

const FILE = new URL('../data/normalize_vectors.json', import.meta.url);
const json = (v) => JSON.parse(JSON.stringify(v));
const c = (n) => `c:${n}`;
const P = { partitionings: [{ source: { type: 'obs', key: 'p' } }] };
const grouping = (name, extra, base = P) => ({ name, kind: 'grouping', raw: { version: 1, ...base, ...extra } });

// ------------------------------------------------------------------------------------------------ groupings
const OFF_A = { name: 't1', key: [c('t1')], off: true };
const G = [
    // an 0.8.2 entry's switch moves into visible
    grouping('off with a key, none stored', { groupOverrides: [OFF_A] }),
    grouping('off with a key, beside an except list', { visible: { mode: 'except', keys: [[c('t3')]] }, groupOverrides: [OFF_A] }),
    grouping('off with a key already in the except list', { visible: { mode: 'except', keys: [[c('t1')]] }, groupOverrides: [OFF_A] }),
    grouping('off with a key, beside an only list that names it', { visible: { mode: 'only', keys: [[c('t1')], [c('t2')]] }, groupOverrides: [OFF_A] }),
    grouping('off with a key, beside an only list that does not', { visible: { mode: 'only', keys: [[c('t2')]] }, groupOverrides: [OFF_A] }),
    grouping('off without a key', { groupOverrides: [{ name: 't1', off: true, label: 'one' }] }),
    grouping('off without a key or a label', { groupOverrides: [{ name: 't1', off: true }] }),
    grouping('off on the small key', { groupOverrides: [{ name: 's', key: ['@small'], off: true }] }),
    grouping('off as the numbers 1 and 0', { groupOverrides: [{ name: 'a', key: [c('a')], off: 1 }, { name: 'b', key: [c('b')], off: 0 }] }),
    grouping('off false and off not a boolean', { groupOverrides: [{ name: 'a', key: [c('a')], off: false }, { name: 'b', key: [c('b')], off: 'yes' }] }),
    grouping('two entries off, one a duplicate key', { groupOverrides: [OFF_A, { name: 't1 again', key: [c('t1')], off: true, label: 'x' }, { name: 't2', key: [c('t2')], off: true }] }),
    grouping('entry with a label only, no key', { groupOverrides: [{ name: 'x', label: 'X' }] }),
    grouping('entries invalid, with a bad colour and a bad key', { groupOverrides: [{ name: 'x', color: 'notacolour!' }, { name: 'y', key: [3], label: 'Y' }, { name: '' }, 5, { name: 'z', key: [c('z')], color: '#abc' }] }),
    grouping('keep field and unknown field on an entry', { groupOverrides: [{ name: 'k', key: [c('k')], keep: true, extra: 1 }] }),
    grouping('keep on an entry that is off', { groupOverrides: [{ name: 'k', key: [c('k')], keep: true, off: true }, { name: 'm', keep: false }, { name: 'n', keep: 1, label: 'N' }] }),
    grouping('groupOverrides not a list', { groupOverrides: 'x' }),
    // visible
    grouping('only with no keys field', { visible: { mode: 'only' } }),
    grouping('only with keys not a list', { visible: { mode: 'only', keys: 'x' } }),
    grouping('only with an empty list', { visible: { mode: 'only', keys: [] } }),
    grouping('only with good, numeric, duplicate and small keys', { visible: { mode: 'only', keys: [[1], [c('t2')], [c('t2')], ['@small'], [], [''], [c('t1'), 'x']] } }),
    grouping('except with no keys', { visible: { mode: 'except', keys: [] } }),
    grouping('except with invalid keys only', { visible: { mode: 'except', keys: [[3], ['']] } }),
    grouping('except with one key and an extra field', { visible: { mode: 'except', keys: [[c('t1')]], note: 'n' } }),
    grouping('visible mode unknown', { visible: { mode: 'weird', keys: [[c('t1')]] } }),
    grouping('visible no mode', { visible: { keys: [[c('t1')]] } }),
    grouping('visible not an object', { visible: 'all' }),
    grouping('visible null', { visible: null }),
    // order
    grouping('order by size', { order: { by: 'size' } }),
    grouping('order by size reversed', { order: { by: 'size', reverse: true } }),
    grouping('order by name', { order: { by: 'name', reverse: true } }),
    grouping('order reversed only', { order: { reverse: true } }),
    grouping('unknown by count with reverse', { order: { by: 'count', reverse: true } }),
    grouping('unknown by Size with reverse', { order: { by: 'Size', reverse: true } }),
    grouping('unknown by alone', { order: { by: 'count' } }),
    grouping('unknown by with an anchor', { order: { by: 'count', mode: 'manual', anchors: [{ key: [c('a')], after: null }] } }),
    grouping('empty by', { order: { by: '', reverse: true } }),
    grouping('reverse as a string and as false', { order: { by: 'size', reverse: 'true' } }),
    grouping('reverse as the numbers 1 and 0', { order: { by: 'size', reverse: 1 } }),
    grouping('reverse 0', { order: { by: 'size', reverse: 0 } }),
    grouping('reverse false', { order: { by: 'size', reverse: false } }),
    grouping('order not an object', { order: 'size' }),
    grouping('order empty object', { order: {} }),
    grouping('order with a legacy key list', { order: { keys: [[c('b')], [c('a')], [c('a')], ['@small'], [4]], by: 'size', reverse: true } }),
    grouping('order with an empty legacy key list', { order: { keys: [], by: 'size', reverse: true } }),
    grouping('order with a key list beside manual anchors', { order: { keys: [[c('b')]], mode: 'manual', by: 'name', anchors: [{ key: [c('a')], last: true }] } }),
    grouping('order with a key list and an unknown rule', { order: { keys: [[c('b')]], by: 'count', reverse: true } }),
    grouping('order with only a key list', { order: { keys: [[c('b')], [c('a')]] } }),
    grouping('order with keys that are no list', { order: { keys: { a: 1 }, reverse: true } }),
    grouping('order with an unknown field', { order: { by: 'size', future: 1 } }),
    grouping('manual order with anchors', { order: { mode: 'manual', by: 'size', anchors: [{ key: [c('a')], after: null }, { key: [c('b')], after: [c('a')], pin: true }, { key: [c('c')], last: true }] } }),
    grouping('manual order with only invalid anchors', { order: { mode: 'manual', by: 'size', anchors: [{ key: [c('a')] }, { key: [c('a')], after: [c('a')] }, { key: ['@small'], after: null }, { key: [c('a')], last: false }, { key: [c('a')], last: true, after: null }, { key: [c('a')], after: null, pin: 'x' }] } }),
    grouping('anchors repeated for a key (the last wins)', { order: { mode: 'manual', anchors: [{ key: [c('a')], after: null }, { key: [c('b')], last: true }, { key: [c('a')], last: true }] } }),
    grouping('anchors without manual', { order: { by: 'size', anchors: [{ key: [c('a')], after: null }] } }),
    grouping('mode manual without anchors and mode unknown', { order: { by: 'size', mode: 'manual' } }),
    grouping('mode other', { order: { by: 'size', mode: 'auto', anchors: [{ key: [c('a')], after: null }] } }),
    // a factor's order
    grouping('factor order with only a key list', { partitionings: [{ source: { type: 'obs', key: 'p' }, order: { keys: [[c('a')]] } }] }),
    grouping('factor order with a key list on a binned factor', { partitionings: [{ source: { type: 'obs', key: 'p' }, binning: { method: 'log' }, order: { keys: [[c('a')]], by: 'size' } }] }),
    grouping('factor order by size', { partitionings: [{ source: { type: 'obs', key: 'p' }, order: { by: 'size', reverse: true } }] }),
    grouping('factor order unknown rule', { partitionings: [{ source: { type: 'obs', key: 'p' }, order: { by: 'count', reverse: true } }] }),
    grouping('factor order with keys and anchors', { partitionings: [{ source: { type: 'obs', key: 'p' }, order: { keys: [[c('a')]], by: 'name', anchors: [], mode: 'manual' } }] }),
    grouping('factor order on a binned factor', { partitionings: [{ source: { type: 'obs', key: 'p' }, binning: { method: 'equal_width' }, order: { by: 'size' } }] }),
    // statistic aliases and the recipe's own fields
    grouping('offered with the old id', { offered: ['pct_expressing', 'mean', 'bogus', 'fraction_of_cells', 7] }),
    ...STATISTIC_IDS.map((id) => grouping(`offered ${id}`, { offered: [id] })),
    grouping('offered and layers that are no lists', { offered: 'mean', layers: { X: true } }),
    grouping('offered nothing valid', { offered: ['bogus'] }),
    grouping('layers', { layers: ['counts', '', 3, 'counts', 'X'] }),
    grouping('detect_above values', { detect_above: 0.5 }),
    grouping('detect_above zero', { detect_above: 0 }),
    grouping('detect_above a string', { detect_above: '1' }),
    grouping('clip default, null, number, zero, string, bool', { clip: 10 }),
    grouping('clip null', { clip: null }),
    grouping('clip 5', { clip: 5 }),
    grouping('clip 0', { clip: 0 }),
    grouping('clip a string', { clip: '5' }),
    grouping('clip true', { clip: true }),
    grouping('separator default', { separator: ' | ' }),
    grouping('separator other', { separator: ' / ' }),
    grouping('separator a number', { separator: 3 }),
    grouping('small default', { small: { threshold: 10, mode: 'keep' } }),
    grouping('small collect', { small: { threshold: 25, mode: 'collect' } }),
    grouping('small invalid', { small: { threshold: 0, mode: 'drop' } }),
    grouping('small a float threshold and extra', { small: { threshold: 2.5, mode: 'hide', more: 1 } }),
    grouping('small not an object', { small: 4 }),
    grouping('colors of a grouping', { colors: { by: 1, palette: 'tab10', extra: 1, overrides: { x: 'red' } } }),
    grouping('colors by own and a bad palette', { colors: { by: 'own', palette: 3 } }),
    grouping('colors not an object', { colors: [] }),
    grouping('unknown fields kept', { future: { a: 1 }, id: 'cell-grouping-x', title: 'T' }),
    grouping('version a float one', { version: 1.0 }),
    grouping('version 0 and a string', { version: 0 }),
    grouping('no partitionings', {}, {}),
    grouping('partitionings not a list', { partitionings: 'p' }, {}),
    grouping('partitionings with a bad item and a no-key source', { partitionings: [5, { source: { type: 'obs' } }, { source: { type: 'obs', key: 'q' } }] }, {}),
    // the factors
    grouping('two factors, a nested grouping inside', { partitionings: [{ source: { type: 'obs', key: 'p' } }, { source: { type: 'cell-group', key: 'cell-grouping-inner' } }] }),
    grouping('a nested grouping with a layer source and a column', { partitionings: [{ source: { type: 'layer', key: 'CD3E', layer: 'counts', column: '', extra: 'e' } }, { source: { type: 'obsm', key: 'X_pca', column: '3' } }] }),
    grouping('source layer not a string', { partitionings: [{ source: { type: 'layer', key: 'g', layer: 3, column: null } }] }),
    grouping('more factors than the limit', { partitionings: Array.from({ length: 10 }, (_, i) => ({ source: { type: 'obs', key: `p${i}` } })) }, {}),
    grouping('levels of an older link', { partitionings: [{ source: { type: 'obs', key: 'p' }, levels: [c('a'), '', 3, c('a')] }] }),
    grouping('levels beside an empty ticked', { partitionings: [{ source: { type: 'obs', key: 'p' }, levels: [c('a')], ticked: [] }] }),
    grouping('levels beside a ticked of empty strings', { partitionings: [{ source: { type: 'obs', key: 'p' }, levels: [c('a')], ticked: [''] }] }),
    grouping('levels beside a ticked of numbers', { partitionings: [{ source: { type: 'obs', key: 'p' }, levels: [c('a')], ticked: [3] }] }),
    grouping('levels beside ticked', { partitionings: [{ source: { type: 'obs', key: 'p' }, levels: [c('a')], ticked: [c('b')] }] }),
    grouping('levels not a list', { partitionings: [{ source: { type: 'obs', key: 'p' }, levels: 'x' }] }),
    grouping('ticked and unticked overlapping', { partitionings: [{ source: { type: 'obs', key: 'p' }, ticked: [c('a'), c('b')], unticked: [c('a')] }] }),
    grouping('ticked all unticked', { partitionings: [{ source: { type: 'obs', key: 'p' }, ticked: [c('a')], unticked: [c('a')], fixed: true }] }),
    grouping('unticked with invalid ids', { partitionings: [{ source: { type: 'obs', key: 'p' }, unticked: [c('a'), '', 5, c('a')] }] }),
    grouping('unticked not a list', { partitionings: [{ source: { type: 'obs', key: 'p' }, unticked: 'a' }] }),
    ...[true, false, 'yes', 1, null].map((fixed) => grouping(`fixed ${JSON.stringify(fixed)}`, { partitionings: [{ source: { type: 'obs', key: 'p' }, ticked: [c('a')], fixed }] })),
    grouping('rest exclude, other and bad', { partitionings: [{ source: { type: 'obs', key: 'p' }, rest: 'exclude' }, { source: { type: 'obs', key: 'q' }, rest: 'other' }, { source: { type: 'obs', key: 'r' }, rest: 'bad' }] }),
    grouping('labels with a non-string', { partitionings: [{ source: { type: 'obs', key: 'p' }, labels: { [c('a')]: 'A', [c('b')]: 3 } }] }),
    grouping('labels all invalid and not an object', { partitionings: [{ source: { type: 'obs', key: 'p' }, labels: { [c('a')]: 3 } }, { source: { type: 'obs', key: 'q' }, labels: 'x' }] }),
    grouping('factor colors', { partitionings: [{ source: { type: 'obs', key: 'p' }, colors: { palette: 'tab20', start: 3, overrides: { [c('a')]: '#ff0000', [c('b')]: 'nope!', [c('c')]: ' rgb(1,2,3) ' }, by: 2 } }] }),
    grouping('factor colors start out of range and an empty map', { partitionings: [{ source: { type: 'obs', key: 'p' }, colors: { start: 64, overrides: { x: 'bad!' } } }, { source: { type: 'obs', key: 'q' }, colors: { start: 0, palette: '' } }] }),
    grouping('colour strings', { groupOverrides: ['red', '#abc', '#abcd', '#abcde', '#abcdef12', 'rgba(1,2,3,.5)', 'hsl(1 2% 3%)', 'Red', 'ré', 'K', '', '#12', ' red\n', 'red\n x'].map((color, i) => ({ name: `n${i}`, color })) }),
    // the binning
    ...[
        { method: 'equal_width' }, { method: 'equal_width', bins: 10 }, { method: 'equal_width', bins: 12 }, { method: 'equal_width', bins: 1 }, { method: 'equal_width', bins: 1001 },
        { method: 'equal_width', bins: 5.0 }, { method: 'equal_width', bins: '5' }, { method: 'equal_count', bins: 4 }, { method: 'equal_count', bins: 3 }, { method: 'log', bins: 10 },
        { method: 'log', bins: 7 }, {}, { method: 'nonsense' }, { method: null }, { bins: 3 },
        { method: 'manual', thresholds: [3, 1, 2, 2] }, { method: 'manual', thresholds: [] }, { method: 'manual', thresholds: [1, 'x', 2] }, { method: 'manual' }, { method: 'manual', thresholds: 'x' },
        { method: 'manual', thresholds: [1, 2], bins: 4, range: [0, 1], outside: 'exclude', edges_from: 'shown', zero_bin: true },
        { method: 'categories', zero_bin: true, edges_from: 'all' }, { method: 'categories', edges_from: 'shown', outside: 'exclude' },
        { method: 'equal_width', range: [0, 5] }, { method: 'equal_width', range: [null, 5] }, { method: 'equal_width', range: [null, null] }, { method: 'equal_width', range: [5, 0] },
        { method: 'equal_width', range: [1] }, { method: 'equal_width', range: ['a', 1] }, { method: 'equal_width', range: null }, { method: 'log', range: [0, 5] }, { method: 'log', range: [1, 100] },
        { method: 'log', range: [null, 100] }, { method: 'equal_count', range: [0, 5] },
        { method: 'equal_width', zero_bin: true }, { method: 'equal_width', zero_bin: false }, { method: 'equal_width', zero_bin: 'yes' },
        { method: 'equal_width', outside: 'exclude' }, { method: 'equal_width', outside: 'clamp' }, { method: 'equal_width', outside: 'bad' },
        { method: 'equal_width', edges_from: 'all' }, { method: 'equal_width', edges_from: 'shown' }, { method: 'equal_width', edges_from: 'bad' },
        { method: 'equal_count', edges_within: 'kept' }, { method: 'equal_count', edges_within: 'population' }, { method: 'equal_count', edges_within: 'x' }, { method: 'manual', thresholds: [1], edges_within: 'kept' },
        { method: 'equal_width', future: 1 }
    ].map((binning, i) => grouping(`binning ${i} ${JSON.stringify(binning)}`, { partitionings: [{ source: { type: 'obs', key: 'p' }, binning }] })),
    grouping('binning null and a list', { partitionings: [{ source: { type: 'obs', key: 'p' }, binning: null }, { source: { type: 'obs', key: 'q' }, binning: [] }] }),
    grouping('a newer version', { version: 2, future: 1 })
];

// ------------------------------------------------------------------------------------------------ cell-gene
const AXIS = { type: 'cell-group', key: 'cell-grouping-g' };
const STYLE = { limits: [0, 5], center: 1.5, dotMin: 0.2, dotMax: 0.9, heightLimits: [0, 3], colorScale: 'RdBu' };
const gene = (name, raw) => ({ name, kind: 'cell-gene', raw: { version: 1, mode: 'dots', cellAxis: AXIS, ...raw } });
const STATS = [...STATISTIC_IDS, 'pct_expressing', 'bogus', '', null, 3];
const CG = [];
for (const channel of ['color', 'size', 'height']) {
    for (const stat of STATS) {
        const spec = { stat, layer: 'counts', detect_above: 0.5 };
        for (const withHeight of [true, false]) {
            if (channel === 'height' && !withHeight) continue;
            const others = channel === 'height' ? { color: { stat: 'mean', layer: 'X' } } : channel === 'color' ? { size: { stat: 'fraction_of_cells', layer: 'X' } } : { color: { stat: 'mean', layer: 'X' } };
            CG.push(gene(`${channel} ${JSON.stringify(stat)} with style fields${withHeight ? ' and a height' : ''}`, { view: '3d', ...STYLE, ...others, ...(withHeight && channel !== 'height' ? { height: { stat: 'mean', layer: 'X' } } : {}), [channel]: spec }));
        }
    }
}
CG.push(
    gene('old colour id and an old height id', { ...STYLE, color: { stat: 'pct_expressing' }, height: { stat: 'pct_expressing' }, view: '3d' }),
    gene('old colour id and a height that is not an object', { ...STYLE, color: { stat: 'pct_expressing' }, height: 'x' }),
    gene('old size id only', { ...STYLE, size: { stat: 'pct_expressing' } }),
    gene('old size and old colour', { ...STYLE, size: { stat: 'pct_expressing' }, color: { stat: 'pct_expressing' } }),
    gene('old height only', { ...STYLE, height: { stat: 'pct_expressing' } }),
    gene('old ids on every channel under a z Scale', { ...STYLE, color: { stat: 'pct_expressing', layer: 'counts' }, size: { stat: 'pct_expressing', layer: 'counts' }, height: { stat: 'pct_expressing', layer: 'counts' }, view: '3d', scale: 'z_groups' }),
    gene('dot sizes beside the dot range, an offer that is no list', { dotSizes: [2, 9], dotMin: 0.1, dotMax: 0.8, offer: 'mean' }),
    gene('colour a string', { color: 'mean' }),
    gene('colour with no layer, an empty layer, a number layer', { color: { stat: 'mean' }, size: { stat: 'mean', layer: '' }, height: { stat: 'mean', layer: 4 } }),
    gene('count colour keeps no layer', { color: { stat: 'count', layer: 'counts' } }),
    gene('detect_above a string and a number', { color: { stat: 'mean', detect_above: '1' }, size: { stat: 'fraction_of_cells', detect_above: 2 } }),
    gene('unknown stat with a layer keeps the layer', { color: { stat: 'bogus', layer: 'counts', detect_above: 3 } }),
    gene('size z-score mean', { size: { stat: 'zscore_mean', layer: 'counts' } }),
    gene('no size, no color', {}),
    gene('height not an object (null)', { height: null }),
    gene('height a string', { height: 'x', view: '3d' })
);
// the colour map names and the Center, the scale, under each colour statistic
for (const colorScale of ['Bluered', 'RdBu', 'Picnic', 'Reds', 'Viridis', 'Greys', 'Portland', '', 0, null, 'bluered', 'RdBu_r', 'NoSuchMap', undefined]) {
    for (const stat of ['zscore_mean', 'mean', 'mean_vs_rest', 'pct_expressing', 'fraction_of_cells', 'count']) {
        for (const scale of [undefined, 'z_pooled']) {
            for (const center of [undefined, 1.5, -0, '2']) {
                CG.push(gene(`map ${JSON.stringify(colorScale)} ${stat} scale ${scale} center ${JSON.stringify(center)}`,
                    { color: { stat, layer: 'X' }, ...(colorScale !== undefined ? { colorScale } : {}), ...(scale ? { scale } : {}), ...(center !== undefined ? { center } : {}), limits: [0, 2] }));
            }
        }
    }
}
for (const scale of [undefined, 'none', 'var', 'group', 'z_groups', 'z_pooled', 'Z_GROUPS', '', 3, null]) {
    CG.push(gene(`scale ${JSON.stringify(scale)} under z-score mean`, { color: { stat: 'zscore_mean' }, ...(scale !== undefined ? { scale } : {}) }));
    CG.push(gene(`scale ${JSON.stringify(scale)} under mean`, { color: { stat: 'mean' }, ...(scale !== undefined ? { scale } : {}) }));
}
// the cell axis
const AXES = [
    {}, { levels: ['c:a'] }, { levels: [] }, { levels: [''] }, { levels: [3] }, { levels: 'c:a' }, { levels: null }, { ticked: [], levels: ['c:a'] }, { ticked: [''], levels: ['c:a'] }, { ticked: [3], levels: ['c:a'] },
    { ticked: null, levels: ['c:a'] }, { ticked: 'c:a', levels: ['c:a'] }, { ticked: ['c:a'] }, { ticked: ['c:a'], levels: ['c:b'] }, { ticked: ['c:a', 'c:a', 'c:b'] }, { ticked: ['c:a', ''] },
    { unticked: ['c:a'] }, { unticked: ['c:a', 'c:a'] }, { unticked: [''] }, { unticked: 'c:a' }, { unticked: [] }, { unticked: ['c:a'], ticked: ['c:a', 'c:b'] }, { unticked: ['c:a'], ticked: ['c:a'] },
    { unticked: ['c:a'], ticked: ['c:a'], levels: ['c:z'] }, { unticked: ['c:a'], levels: ['c:a', 'c:b'] },
    { fixed: true }, { fixed: false }, { fixed: 'yes' }, { fixed: 1 }, { fixed: null }, { fixed: true, ticked: ['c:a'] }, { fixed: true, ticked: [] }, { fixed: 'yes', levels: ['c:a'] }, { fixed: false, levels: ['c:a'] },
    { fixed: true, unticked: ['c:a'], ticked: ['c:b'], levels: ['c:c'], extra: 1 }
];
for (const axis of AXES) CG.push(gene(`cell axis ${JSON.stringify(axis)}`, { cellAxis: { ...AXIS, ...axis } }));
CG.push(
    gene('cell axis an obs column with levels', { cellAxis: { type: 'obs', key: 'population', ticked: [], levels: ['c:a'] } }),
    gene('cell axis of another type', { cellAxis: { type: 'table', key: 'cell-table-a' } }),
    gene('cell axis with no key', { cellAxis: { type: 'cell-group' } }),
    gene('cell axis with an empty key', { cellAxis: { type: 'cell-group', key: '' } }),
    gene('cell axis not an object', { cellAxis: 'x' }),
    gene('no cell axis', { cellAxis: undefined })
);
// mode, view, swap, sections, the display fields the evaluator reads
for (const mode of ['dots', 'heatmap', 'box', 'violin', 'swarm', 'Dots', '', null, 3, undefined]) CG.push(gene(`mode ${JSON.stringify(mode)}`, { mode }));
for (const view of ['3d', '2d', '3D', null]) CG.push(gene(`view ${JSON.stringify(view)} with a height`, { view, height: { stat: 'sum', layer: 'X' } }));
for (const swap of [true, false, 'yes', 1]) CG.push(gene(`swap ${JSON.stringify(swap)}`, { swap }));
for (const boxes of ['gene_groups', 'group_genes', 'gene_cells', 'group_cells', 'bogus', '', null]) CG.push(gene(`boxes ${JSON.stringify(boxes)}`, { mode: 'box', boxes }));
for (const cells of ['groups', 'all', 'x', null]) CG.push(gene(`cells ${JSON.stringify(cells)}`, { mode: 'box', cells }));
CG.push(
    gene('sections of every shape', { sections: [{ source: 'cell-signature-a' }, { source: 'cell-signature-b', rows: 'set', title: 'T' }, { source: 'cell-signature-c', rows: 'both', title: '' },
        { source: 'cell-signature-d', rows: 'bad', color: 1, size: 2, genes: ['A'], gene: 'B' }, { gene: 'CD3E' }, { gene: 'CD3E', source: 'cell-signature-e' }, { gene: '' }, { source: '' }, 5, null, { source: 'cell-signature-f', title: 7 }] }),
    gene('sections not a list', { sections: 'x' }),
    gene('offer is dropped', { offer: ['mean'] }),
    gene('unknown fields and display fields kept', { future: 1, camera: { eye: { x: 1, y: 1, z: 1 } }, box: { whiskers: 'range' }, dotSizes: [2, 5], title: 'T' })
);

// ------------------------------------------------------------------------------------------------
function compute() {
    const out = [];
    for (const v of [...G, ...CG]) {
        const raw = json(v.raw);
        if (v.kind === 'grouping') {
            const { recipe } = normalizeGrouping(raw);
            const entry = { name: v.name, kind: v.kind, raw };
            if (raw.version > 1) entry.refused = 'newer_version';
            else {
                entry.expected = json(recipe);
                entry.rule = json(ruleOf(recipe.order));
            }
            out.push(entry);
        } else {
            const { config } = normalizeCellGene(raw);
            const bar = O.barSettings(config);
            out.push({ name: v.name, kind: v.kind, raw, expected: json(config), scale: config.scale === undefined ? 'none' : config.scale, center: bar.center === undefined ? null : json(bar.center) });
        }
    }
    return { _comment: 'Written by annzarro/tests/js/normalize-vectors.test.mjs from the page\'s own code; do not edit.', vectors: out };
}

test('the normaliser vectors are what the page computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
    const names = now.vectors.map((v) => v.name);
    assert.equal(new Set(names).size, names.length, 'vector names are unique');
    assert.ok(now.vectors.length > 600);
});
