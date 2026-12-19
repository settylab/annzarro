// Review round 3 (norm): what the page's normalisers make of adversarial RAW stored configurations, written independently of the lane's vectors.
// Writes annzarro/tests/data/review3_norm_cases.json (the FULL output: normalizeGrouping(raw).recipe + ruleOf, normalizeCellGene(raw).config + barSettings).
// The raw configurations are read back from the same JSON text by Python (test_review3_norm.py), so both sides parse the same bytes.
// Run: node annzarro/tests/js/review3-norm-cases.test.mjs   (checks the file; WRITE=1 writes it)
import fs from 'node:fs';

const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
const { ruleOf } = await import('../../../static/js/utils/order-schema.js');
const { normalizeCellGene } = await import('../../../static/js/panels/cell-gene/sections.js');
const O = await import('../../../static/js/panels/cell-gene/options.js');

const FILE = new URL('../data/review3_norm_cases.json', import.meta.url);
const c = (n) => `c:${n}`;
const P = { partitionings: [{ source: { type: 'obs', key: 'p' } }] };
const G = (name, extra, base = P) => ({ name, kind: 'grouping', raw: { version: 1, ...base, ...extra } });
const CG = (name, extra) => ({ name, kind: 'cell-gene', raw: { version: 1, mode: 'dots', cellAxis: { type: 'cell-group', key: 'cell-grouping-g' }, ...extra } });
const part = (extra) => ({ partitionings: [{ source: { type: 'obs', key: 'p' }, ...extra }] });

// raw JSON text for the forms a JS object literal cannot write (big integers, -0, 1e309, a __proto__ own key)
const TEXT = [
    ['grouping', 'small threshold above 2^53', '{"version":1,"partitionings":[{"source":{"type":"obs","key":"p"}}],"small":{"threshold":9007199254740993}}'],
    ['grouping', 'detect_above -0 and clip 1e309', '{"version":1,"partitionings":[{"source":{"type":"obs","key":"p"}}],"detect_above":-0,"clip":1e309}'],
    ['grouping', 'detect_above 1e309', '{"version":1,"partitionings":[{"source":{"type":"obs","key":"p"}}],"detect_above":1e309}'],
    ['grouping', 'a __proto__ own field', '{"version":1,"partitionings":[{"source":{"type":"obs","key":"p"}}],"__proto__":{"x":1}}'],
    ['grouping', 'version 9007199254740993', '{"version":9007199254740993,"partitionings":[{"source":{"type":"obs","key":"p"}}]}'],
    ['grouping', 'manual thresholds with 1, 1.0, -0, 0', '{"version":1,"partitionings":[{"source":{"type":"obs","key":"p"},"binning":{"method":"manual","thresholds":[1,1.0,-0,0,2e0]}}]}'],
    ['cell-gene', 'colour detect_above 1e309', '{"version":1,"mode":"dots","color":{"stat":"mean","layer":"X","detect_above":1e309}}']
];

const CASES = [
    // 0.8.2 groupOverrides off
    G('off with a key but no name', { groupOverrides: [{ key: [c('a')], off: true }] }),
    G('off with a key and an empty name', { groupOverrides: [{ name: '', key: [c('a')], off: true }] }),
    G('off with a key and a numeric name', { groupOverrides: [{ name: 3, key: [c('a')], off: true }] }),
    G('off with a name and no key, a colour', { groupOverrides: [{ name: 'a', off: true, color: 'red' }] }),
    G('off beside an only list with no keys', { visible: { mode: 'only' }, groupOverrides: [{ name: 'a', key: [c('a')], off: true }] }),
    G('off removes the only key it names: every group off', { visible: { mode: 'only', keys: [[c('a')]] }, groupOverrides: [{ name: 'a', key: [c('a')], off: true }] }),
    G('off then the same key on (the later entry wins the map, the switch stays)', { groupOverrides: [{ name: 'a', key: [c('a')], off: true }, { name: 'a2', key: [c('a')], off: false, label: 'A' }] }),
    G('off 1 and off "true"', { groupOverrides: [{ name: 'a', key: [c('a')], off: 1 }, { name: 'b', key: [c('b')], off: 'true' }] }),
    G('off with a key holding a number', { groupOverrides: [{ name: 'a', key: [c('a'), 3], off: true, label: 'A' }] }),
    G('off with a two-factor key and keep', { groupOverrides: [{ name: 'a | x', key: [c('a'), c('x')], off: true, keep: true }] }),
    G('off with a small key beside other levels', { groupOverrides: [{ name: 's', key: ['@small', c('a')], off: true }] }),
    G('off with the key duplicated across entries, except list naming another', { visible: { mode: 'except', keys: [[c('z')]] }, groupOverrides: [{ name: 'a', key: [c('a')], off: true }, { name: 'b', key: [c('a')], off: true }] }),
    G('off with visible not an object', { visible: 'none', groupOverrides: [{ name: 'a', key: [c('a')], off: true }] }),
    G('off with an unknown visible mode', { visible: { mode: 'ONLY', keys: [[c('b')]] }, groupOverrides: [{ name: 'a', key: [c('a')], off: true }] }),
    G('off null', { groupOverrides: [{ name: 'a', key: [c('a')], off: null, label: 'L' }] }),
    G('label null and colour with spaces', { groupOverrides: [{ name: 'a', label: null, color: ' #ABC ' }, { name: 'b', label: 'B', color: ' red﻿' }, { name: 'c', color: '\u0085red' }, { name: 'd', color: '᠎red' }, { name: 'e', color: 'réd' }, { name: 'f', color: 'rgb(1,\n2,3)' }] }),
    // visible
    G('only with keys null', { visible: { mode: 'only', keys: null } }),
    G('except with duplicates and an extra field', { visible: { mode: 'except', keys: [[c('a')], [c('a')], [c('b')]], extra: { k: 1 } } }),
    G('only with a key holding @small beside a level', { visible: { mode: 'only', keys: [['@small', c('a')], ['@small']] } }),
    G('only with an object as a key', { visible: { mode: 'only', keys: [{ 0: c('a') }, c('a'), [[c('a')]]] } }),
    // order
    G('order keys not a list beside by and reverse', { order: { keys: 'x', by: 'size', reverse: true } }),
    G('unknown by, reverse and a manual anchor', { order: { by: 'count', reverse: true, mode: 'manual', anchors: [{ key: [c('a')], after: null }] } }),
    G('by a number', { order: { by: 3, reverse: true } }),
    G('by name with reverse 1', { order: { by: 'name', reverse: 1 } }),
    G('keys beside an unknown by', { order: { keys: [[c('a')]], by: 'count', reverse: true } }),
    G('anchors pin null and last false', { order: { mode: 'manual', anchors: [{ key: [c('a')], after: null, pin: null }, { key: [c('b')], last: true, pin: false }] } }),
    G('anchors null with mode manual', { order: { mode: 'manual', anchors: null, by: 'size' } }),
    G('order with by null and reverse null', { order: { by: null, reverse: null } }),
    G('factor order unknown by with reverse', part({ order: { by: 'count', reverse: true } })),
    G('factor order mode manual only', part({ order: { mode: 'manual' } })),
    G('factor order keys and a by', part({ order: { keys: [[c('a')]], by: 'size', reverse: true } })),
    G('factor order on a binning of null', part({ binning: null, order: { by: 'size' } })),
    // the version, the recipe's own fields
    G('version 1.0', { version: 1.0 }),
    G('version "2"', { version: '2' }),
    G('version true', { version: true }),
    G('version 2', { version: 2, partitionings: 'x', visible: { mode: 'only' } }),
    G('version -3', { version: -3 }),
    G('offered constructor, toString, __proto__ and aliases', { offered: ['constructor', 'toString', '__proto__', 'pct_expressing', 'fraction_of_cells', 'mean'] }),
    G('layers null, X twice', { layers: [null, 'X', 'X', ''] }),
    G('detect_above -1 and clip -5', { detect_above: -1, clip: -5 }),
    G('detect_above true and clip 10.0', { detect_above: true, clip: 10.0 }),
    G('colors by 1.5, -1, "0"', { colors: { by: 1.5 } }),
    G('small threshold 10.0 keep, and 1', { small: { threshold: 10.0, mode: 'keep' } }),
    G('small threshold 1 hide', { small: { threshold: 1, mode: 'hide' } }),
    // the factors
    G('source column null and layer ""', { partitionings: [{ source: { type: 'layer', key: 'g', column: null, layer: '' } }] }, {}),
    G('source with a label field', { partitionings: [{ source: { type: 'obs', key: 'p', label: 'P' } }] }, {}),
    G('labels null values', part({ labels: { [c('a')]: null, [c('b')]: 'B' } })),
    G('levels [] and ticked []', part({ levels: [], ticked: [] })),
    G('levels beside ticked null', part({ levels: [c('a')], ticked: null })),
    G('levels [] alone', part({ levels: [] })),
    G('levels of mixed with "" alone', part({ levels: ['', c('a')] })),
    G('ticked of "" and unticked of "" with fixed', part({ ticked: [''], unticked: [''], fixed: true })),
    G('unticked of all ticked', part({ ticked: [c('a'), c('b')], unticked: [c('b'), c('a')] })),
    // binning
    G('binning log range tiny low', part({ binning: { method: 'log', range: [1e-300, null] } })),
    G('binning bins 2.5', part({ binning: { method: 'equal_width', bins: 2.5 } })),
    G('binning bins true', part({ binning: { method: 'equal_width', bins: true } })),
    G('binning bins 1000 and 1000.0', part({ binning: { method: 'equal_count', bins: 1000.0 } })),
    G('binning thresholds with true', part({ binning: { method: 'manual', thresholds: [true, 1, null] } })),
    G('binning range with true', part({ binning: { method: 'equal_width', range: [true, 5] } })),
    G('binning outside exclude on log in a grouping', part({ binning: { method: 'log', outside: 'exclude', range: [1, 10] } })),
    G('binning edges_from shown on categories', part({ binning: { method: 'categories', edges_from: 'shown', zero_bin: false } })),
    G('binning method a list', part({ binning: { method: ['manual'], thresholds: [1] } })),
    G('binning a string', part({ binning: 'equal_width' })),
    G('binning zero_bin true on log', part({ binning: { method: 'log', zero_bin: true } })),
    G('binning edges_within kept on manual and population on count', { partitionings: [{ source: { type: 'obs', key: 'p' }, binning: { method: 'manual', thresholds: [1], edges_within: 'kept' } }, { source: { type: 'obs', key: 'q' }, binning: { method: 'equal_count', edges_within: 'population' } }] }, {}),

    // ------------------------------------------------------------------------------------------------ cell-gene
    CG('colour stat constructor', { color: { stat: 'constructor', layer: 'counts' } }),
    CG('colour stat __proto__', { color: { stat: '__proto__' } }),
    CG('colour stat a list', { color: { stat: ['mean'], layer: 'X' } }),
    CG('colour pct_expressing with layer "" and limits, center', { color: { stat: 'pct_expressing', layer: '' }, limits: [0, 50], center: 25, colorScale: 'RdBu' }),
    CG('size pct_expressing, colour mean: limits kept', { size: { stat: 'pct_expressing' }, color: { stat: 'mean' }, limits: [0, 3], dotMin: 0.1, dotMax: 0.9 }),
    CG('height PCT_EXPRESSING is no alias', { view: '3d', height: { stat: 'PCT_EXPRESSING' }, heightLimits: [0, 4] }),
    CG('colour pct with a height object: heightLimits kept', { view: '3d', color: { stat: 'pct_expressing' }, height: { stat: 'mean' }, heightLimits: [0, 4], limits: [0, 1] }),
    CG('colour pct with height null: heightLimits dropped', { color: { stat: 'pct_expressing' }, height: null, heightLimits: [0, 4] }),
    CG('size zscore_mean, colour zscore_mean, z_groups', { color: { stat: 'zscore_mean' }, size: { stat: 'zscore_mean' }, scale: 'z_groups' }),
    CG('size pct_expressing to fraction, colour pct + z_pooled', { color: { stat: 'pct_expressing' }, size: { stat: 'pct_expressing', layer: 'counts' }, scale: 'z_pooled', center: 1 }),
    CG('count colour with a bad detect_above', { color: { stat: 'count', layer: 'counts', detect_above: 'x' } }),
    CG('detect_above null', { color: { stat: 'mean', detect_above: null }, size: { stat: 'fraction_of_cells', detect_above: -1 } }),
    CG('cell axis levels with an empty id', { cellAxis: { type: 'cell-group', key: 'g', levels: [c('a'), ''] } }),
    CG('cell axis ticked, unticked and levels all one id', { cellAxis: { type: 'obs', key: 'g', ticked: [c('a')], unticked: [c('a')], levels: [c('b')] } }),
    CG('cell axis fixed "true"', { cellAxis: { type: 'cell-group', key: 'g', fixed: 'true', ticked: [c('a')] } }),
    CG('cell axis key a number', { cellAxis: { type: 'cell-group', key: 5 } }),
    CG('cell axis type cell-grouping', { cellAxis: { type: 'cell-grouping', key: 'g' } }),
    CG('sections with titles null, gene and source ""', { sections: [{ source: 's', rows: 'both', gene: 'X', genes: ['Y'], title: null }, { gene: 'A', source: '' }, { gene: 'B', extra: 1 }, { source: 't', rows: 'SET', title: 'T' }] }),
    CG('mode violin boxes group_cells cells groups', { mode: 'violin', boxes: 'group_cells', cells: 'groups' }),
    CG('mode swarm scale z_pooled colour mean', { mode: 'swarm', scale: 'z_pooled', color: { stat: 'mean' } }),
    CG('scale none and swap false', { scale: 'none', swap: false, color: { stat: 'zscore_mean' } }),
    CG('legacy dot sizes', { dotSizes: [2, 10] }),
    CG('value reference off with no value', { valueRefOff: true }),
    CG('cell score alias', { cellScore: 'zscore' }),
    CG('box whiskers range with a bad width, and a string box', { mode: 'box', box: { whiskers: 'range', width: 5 } }),
    CG('box a string', { mode: 'box', box: 'range' }),
    CG('camera without eye and labels3d junk', { view: '3d', camera: { up: { x: 1, y: 0, z: 0 } }, labels3d: 'x' }),
    CG('version 7 and an extra colour field', { version: 7, color: { stat: 'mean', layer: 'X', extra: 5 } }),
    CG('limits strings and center string on RdBu, mean_vs_rest', { color: { stat: 'mean_vs_rest' }, colorScale: 'RdBu', limits: ['a', 3], center: '1' }),
    CG('colour pct_expressing on Bluered with center', { color: { stat: 'pct_expressing' }, colorScale: 'Bluered', center: 0.5 }),
    CG('empty configuration', {}),
];

function compute() {
    const parsed = [...CASES.map((v) => ({ ...v, text: JSON.stringify(v.raw) })), ...TEXT.map(([kind, name, text]) => ({ kind, name, text }))];
    return parsed.map(({ kind, name, text }) => {
        const raw = JSON.parse(text);
        if (kind === 'grouping') {
            const { recipe, problems } = normalizeGrouping(raw);
            return { name, kind, text, recipe: JSON.parse(JSON.stringify(recipe)), rule: ruleOf(recipe.order), newer: problems.some((p) => p.reason === 'newer_version') };
        }
        const { config } = normalizeCellGene(raw);
        const bar = O.barSettings(config);
        return { name, kind, text, config: JSON.parse(JSON.stringify(config)), scale: config.scale === undefined ? 'none' : config.scale,
            center: bar.center === undefined ? null : bar.center, bar: JSON.parse(JSON.stringify(bar)) };
    });
}

const now = compute();
const names = now.map((v) => v.name);
if (new Set(names).size !== names.length) throw new Error('duplicate case names');
const text = JSON.stringify({ _comment: 'Written by annzarro/tests/js/review3-norm-cases.test.mjs from the page\'s own code.', cases: now }, null, 1) + '\n';
if (!process.env.WRITE) {
    if (fs.readFileSync(FILE, 'utf8') !== text) { console.error('review3_norm_cases.json is not what the page computes'); process.exit(1); }
    console.log(`ok ${now.length} cases`);
} else {
    fs.writeFileSync(FILE, text);
    console.log(`wrote ${now.length} cases`);
}
