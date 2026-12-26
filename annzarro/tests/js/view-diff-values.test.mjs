/**
 * No line without a value: every setting of the schema, at any depth, at two values that open differently (lists of the same length), is told with a value of
 * one side at least. A key by its bare name is no value. A setting whose two values open the same is a fault of this test, unless it is listed with its reason.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import '../../../static/js/panels/registrations.js';
import { diffViews } from '../../../static/js/utils/view-diff.js';
import { TOLD_TOGETHER } from '../../../static/js/utils/panel-summary.js';
import { DESCRIPTORS, switchedBy } from '../../../static/js/panels/schema/index.js';
import { openedForm, classOf } from '../../../static/js/panels/schema/opened-form.js';

/** Two values of a setting that has no parts. */
function pair(spec, name) {
    switch (spec.kind) {
    case 'boolean': return [true, false];
    case 'enum': return [spec.values[0], spec.values[1]];       // one value alone: given, and not given
    case 'number': {
        const { min = 0, max = min + 10, integer } = spec;
        return integer ? [min + 1, Math.min(min + 2, max)] : [min + (max - min) / 4, min + (max - min) / 2];
    }
    case 'panelRef': return [`${spec.panelTypes[0]}-1`, `${spec.panelTypes[0]}-2`];
    case 'factor':
    case 'dataRef': return ['one', 'two'].map((key) => ({ type: 'obs', key: `${name}_${key}`, column: '' }));
    // an open object: any name in it
    case 'object': return ['one', 'two'].map((v) => ({ 'c:a': `${name}-${v}` }));
    default: return [`${name}-one`, `${name}-two`];
    }
}

const K = { type: 'obs', key: 'k', column: '' }, two = (make, a, b) => [make(a), make(b)];
const factor = (part) => (v) => [{ source: K, ...part(v) }], bar = (part) => (v) => ({ source: K, ...part(v) });
const levels = (v) => ({ levels: ['c:a', v] }), manual = (v) => ({ binning: { method: 'manual', thresholds: [1, v] } });
const ranged = (range) => ({ binning: { method: 'equal_width', bins: 4, range } }), colors = (v) => ({ colors: { overrides: { 'c:a': v } } });
const anchors = (part) => (v) => ({ mode: 'manual', anchors: [{ key: ['c:a'], ...part(v) }] });
/** The whole setting at two values, where a part is read only in a form of its own: beside another part, or in place of one. */
const WHOLE = {
    'cell-grouping.partitionings[].levels[]': two(factor(levels), 'c:Bcell', 'c:Dcell'),
    'cell-grouping.partitionings[].binning.thresholds[]': two(factor(manual), 5, 6),
    'cell-grouping.partitionings[].binning.range[]': two(factor(ranged), [1, 5], [1, 6]),
    'cell-grouping.partitionings[].colors.overrides': two(factor(colors), '#ff0000', '#00ff00'),
    'cell-grouping.partitionings[].order.by': two(factor((by) => ({ order: { by } })), 'size', 'name'),
    'cell-grouping.partitionings[].order.reverse': two(factor((reverse) => ({ order: { by: 'size', reverse } })), true, false),
    'cell-grouping.groupOverrides[].color': two((color) => [{ name: 'a', key: ['c:a'], color }], '#ff0000', '#00ff00'),
    'cell-grouping.order.mode': [{ by: 'name', mode: 'manual', anchors: [{ key: ['c:a'], after: null }] }, { by: 'name' }],
    'cell-grouping.order.anchors[].key[]': two((v) => ({ mode: 'manual', anchors: [{ key: [v], after: null }] }), 'c:Acell', 'c:Bcell'),
    'cell-grouping.order.anchors[].after[]': two(anchors((v) => ({ after: [v] })), 'c:Bcell', 'c:Dcell'),
    'cell-grouping.order.anchors[].last': two(anchors((last) => (last ? { last } : { after: null })), true, false),
    'cell-grouping.order.anchors[].pin': two(anchors((pin) => ({ after: null, ...(pin ? { pin } : {}) })), true, false),
    'cell-gene.sections[].gene': two((gene) => [{ gene }], 'CD3E', 'CD19'),
    ...Object.fromEntries(['x', 'y', 'split'].flatMap((k) => [[`cell-count.${k}.levels[]`, two(bar(levels), 'c:Bcell', 'c:Dcell')], [`cell-count.${k}.binning.thresholds[]`, two(bar(manual), 5, 6)],
        [`cell-count.${k}.binning.range[]`, two(bar(ranged), [1, 5], [1, 6])], [`cell-count.${k}.colors.overrides`, two(bar(colors), '#ff0000', '#00ff00')]])),
    'cell-count.sets[].color': two((color) => [{ source: K, member: { levels: ['c:a'] }, color }], '#ff0000', '#00ff00'),
    'cell-count.height': ['count', 'share:all'],
};
/** What cannot open at two values. */
const ONE_VALUE = {
    'gene-signature.version': 'the page writes the version it knows', 'cell-gene.version': 'the page writes the version it knows',
    'cell-plot.colorRangeUnits': 'the page turns the older units into the limits themselves', 'gene-plot.colorRangeUnits': 'the same',
    'cell-grouping.partitionings[].binning.outside': 'one value, which is the default', 'gene-set.sectionOrder[]': 'its sections come from the server: only Links is there without it',
};
/** What a setting is read beside. */
const BESIDE = {
    autoPointSize: { pointSize: 9 }, autoPointOpacity: { pointOpacity: 0.4 }, colorRangeUnits: { colorMin: 1, colorMax: 2, color: { type: 'obs', key: 'n', column: '', log: true } }, valueRefOff: { valueRef: 1 },
};
/** A whole value of `spec`, and one for each part of it that differs from it there alone: `{base, others: [{at, value}]}`. */
function walk(spec, name, at) {
    if (spec.keys && Object.keys(spec.keys).length) {
        const base = {}, others = [];
        for (const [k, s] of Object.entries(spec.keys)) {
            const part = walk(s, k, `${at}.${k}`);
            base[k] = part.base;
            others.push(...part.others.map((o) => ({ at: o.at, put: (v) => ({ ...v, [k]: o.value }) })));
        }
        return { base, others: others.map(({ at: where, put }) => ({ at: where, value: put(base) })) };
    }
    if (spec.kind === 'list' && spec.maxItems === 2 && spec.items?.kind === 'number') return { base: [1, 5], others: [{ at: `${at}[]`, value: [1, 6] }] };       // a range
    if (spec.kind === 'list') {
        const item = walk(spec.items || { kind: 'string' }, name, `${at}[]`);
        return { base: [item.base], others: item.others.map((o) => ({ at: o.at, value: [o.value] })) };
    }
    const [one, two] = pair(spec, name);
    return { base: one, others: [{ at, value: two }] };
}

/** The scalars two values differ in, each as a line may write it. */
function differing(a, b, out = new Set()) {
    if (JSON.stringify(a) === JSON.stringify(b)) return out;
    if (a && b && typeof a === 'object' && typeof b === 'object') { for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) differing(a[k], b[k], out); return out; }
    for (const v of [a, b]) if (v !== undefined && v !== null && typeof v !== 'object') out.add(typeof v === 'boolean' ? (v ? 'on' : 'off') : String(v).replace(/^c:/, ''));       // a level is told by its text
    return out;
}

const seen = { same: [], bare: [], several: new Set() };
for (const [type, { keys }] of Object.entries(DESCRIPTORS)) {
    for (const [key, spec] of Object.entries(keys)) {
        if (['K10', 'K11'].includes(classOf(type, key)) || key === 'title') continue;
        const { base: whole, others } = walk(spec, key, `${type}.${key}`);
        for (const { at, value: other } of others) {
            if (ONE_VALUE[at]) continue;
            const [base, value] = WHOLE[at] || [whole, other];
            const id = `${type}-1`, side = (v) => ({ dataset: 'a.zarr', panels: [{ id, type, title: 'P', config: { title: 'P', ...BESIDE[key], [key]: v } }] });
            const form = (v) => JSON.stringify(openedForm(type, { ...BESIDE[key], [key]: v }, {})[key]);
            if (form(base) === form(value)) { seen.same.push(at); continue; }
            const { panels: [panel] } = diffViews(side(base), { ...side(value), origin: 'proposal' });
            for (const c of panel.changes) if (c.of?.length > 1 && !['name', 'colour'].includes(c.key)) seen.several.add(c.of.join());
            const lines = panel.changes.map((c) => (['name', 'colour'].includes(c.key) ? c.label : `${c.old ?? ''} → ${c.new ?? ''}`));
            const wanted = [...differing(base, value), ...Object.values(switchedBy(type)).filter(({ by }) => by === key).map(({ word }) => word)];       // a switch is told by what it does to its setting
            if (!lines.some((line) => wanted.some((w) => line.includes(w)))) seen.bare.push(`${at}: ${panel.changes.map((c) => `${c.label}: ${c.old} → ${c.new}`).join(' | ') || 'no line'} (${wanted.join(' / ')})`);
        }
    }
}

test('every setting, at any depth, is told with a value of one side at least', () => {
    assert.deepEqual(seen.bare, []);
});
test('the two values of every setting open differently, or the setting is listed with its reason', () => {
    assert.deepEqual(seen.same, []);
});
test('a line that tells several settings as one is in the list the comparison of several agents reads', () => {
    const listed = Object.values(TOLD_TOGETHER.config).map((keys) => keys.join());
    assert.ok(seen.several.size > 0);
    assert.deepEqual([...seen.several].filter((keys) => !listed.includes(keys)), []);
});
