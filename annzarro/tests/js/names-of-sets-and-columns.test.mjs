import test from 'node:test';
import assert from 'node:assert/strict';
import { namesFor, useNames, withKeptNamesOf, withoutKeptNames, datasetMark } from '../../../static/js/utils/names-of-dataset.js';
import { getColumnKey } from '../../../static/js/utils/column-key.js';

const A = '/data/a.zarr', B = '/data/b.zarr', C = '/data/c.zarr';
const leiden = { type: 'obs', key: 'leiden' };
const stat = { type: 'group-stat', key: 'cell-grouping-G', column: '["c:1"]', stat: 'mean', layer: 'X', groupWas: ['1'] };
const same = (settings, over = B) => assert.deepEqual(namesFor(namesFor(settings, A, over), over, A), settings);

test('a Cell Count: the names of its sets, and the names and colours of its inputs', () => {
    const factor = { source: leiden, labels: { 'c:1': 'B cells' }, colors: { palette: 'Dark', overrides: { 'c:1': '#f00' } } };
    const s = { x: factor, y: { source: leiden }, value: { kind: 'factor', factor },
        sets: [{ source: leiden, member: { levels: ['c:1'] }, name: 'B cells', color: '#00f' }, { source: leiden, member: { levels: ['c:2'] } }] };
    const b = namesFor(s, A, B);
    const bare = { source: leiden, colors: { palette: 'Dark' } };
    assert.deepEqual([b.x, b.value.factor], [bare, bare]);
    assert.deepEqual(b.sets, [{ source: leiden, member: { levels: ['c:1'] }, color: '#00f' }, s.sets[1]]);
    same(s);
    assert.equal(useNames(b, datasetMark(A)).sets[0].name, 'B cells');
    assert.equal(withoutKeptNames({ layout: { panelConfigs: { p: b } } }).layout.panelConfigs.p.namesOf, undefined);
});

test('a set moved or changed meanwhile: a name goes to the set it was given to', () => {
    const one = { source: leiden, member: { levels: ['c:1'] }, name: 'B cells' }, two = { source: leiden, member: { levels: ['c:2'] } };
    const b = namesFor({ sets: [one, two] }, A, B);
    assert.deepEqual(namesFor({ ...b, sets: [...b.sets].reverse() }, B, A).sets, [two, one]);
    assert.deepEqual(namesFor({ ...b, sets: [two] }, B, A).sets, [two]);
});

test('a column of one group loses its name; a column that names no group keeps it', () => {
    const age = { type: 'var', key: 'mean', column: '', name: 'My mean' };
    const s = { columns: [age, { ...stat, name: 'B cells' }] };
    const b = namesFor(s, A, B);
    assert.deepEqual(b.columns, [age, stat]);
    same(s);
    const plain = { columns: [age] };
    assert.equal(namesFor(plain, A, B), plain);
});

test('a formula and a drawn line are titled anew, through formulas that read formulas', () => {
    const named = { ...stat, name: 'B cells' };
    const f = { type: 'derived', key: 'f', column: '', formula: { f: '$0 * 2 + $1', of: [{ col: getColumnKey(stat) }, { type: 'var', key: 'mean', column: '' }], text: '[B cells] * 2 + mean' } };
    const g = { type: 'derived', key: 'g', column: '', formula: { f: '$0 / 3', of: [{ col: getColumnKey(f) }], text: '[[B cells]] * 2 + mean] / 3' } };
    const line = { type: 'derived', key: 'B cells \u2212 2\u00b7mean', column: '', expr: { y: stat, x: { type: 'var', key: 'mean', column: '' }, m: 2 } };
    const s = { columns: [named, f, g, line] };
    const b = namesFor(s, A, B);
    assert.equal(JSON.stringify(b.columns.map((c) => [c.name, c.formula && c.formula.text])).includes('B cells'), false);
    assert.equal(b.columns[1].formula.text, '[1: mean \u00b7 X] * 2 + mean');
    assert.equal(b.columns[3].name, '1: mean \u00b7 X \u2212 2\u00b7mean');
    assert.equal(b.columns[3].key, line.key);
    same(s);
    // over a third dataset the title written for the second is nobody's own name
    const c = namesFor(b, B, C);
    assert.deepEqual(Object.keys(c.namesOf.kept), [datasetMark(A)]);
    assert.deepEqual(namesFor(c, C, A), s);
});

test('a formula written anew over the second dataset keeps its text there and on the first', () => {
    const f = (text, form = '$0 * 2') => ({ type: 'derived', key: 'f', column: '', formula: { f: form, of: [{ col: getColumnKey(stat) }], text } });
    const b = namesFor({ columns: [stat, f('[B cells] * 2')] }, A, B);
    const edited = { ...b, columns: [stat, f('[1: mean \u00b7 X] * 3', '$0 * 3')] };
    assert.equal(namesFor(edited, B, A).columns[1].formula.text, '[1: mean \u00b7 X] * 3');
});

test('the threshold a statistic says is no name given by hand', () => {
    const f = { type: 'derived', key: 'f', column: '', formula: { f: '$0 * 2', of: [{ col: getColumnKey({ ...stat, stat: 'fraction' }) }], text: '[1: fraction (> 0.5) \u00b7 X] * 2' } };
    const s = { columns: [{ ...stat, stat: 'fraction' }, f] };
    const menu = namesFor({ columns: [{ ...stat, stat: 'fraction' }, { ...f, formula: { ...f.formula, text: '[Mine] * 2' } }] }, A, B).columns[1].formula.text;
    f.formula.text = menu.replace(' \u00b7 X', ' (> 0.5) \u00b7 X');
    assert.equal(namesFor(s, A, B), s);
});

test('a name given here is this dataset\'s own, and a table whose column is gone still knows whose names it holds', () => {
    const b = namesFor({ columns: [{ ...stat, name: 'on a' }] }, A, B);
    const both = namesFor({ ...b, columns: [{ ...stat, name: 'on b' }] }, B, A);
    assert.equal(both.columns[0].name, 'on a');
    assert.equal(namesFor(both, A, B).columns[0].name, 'on b');
    const gone = namesFor({ ...b, columns: [] }, B, C);
    assert.equal(gone.namesOf.here, datasetMark(C));
});

test('a condition that finds its column by the title alone is tied to the column', () => {
    const cond = (origData) => ({ criteria: [{ data: 'B cells', origData, condition: '>', value: ['5'] }] });
    const b = namesFor({ columns: [{ ...stat, name: 'B cells' }], searchBuilderConfig: cond('old_key') }, A, B);
    assert.equal(b.searchBuilderConfig.criteria[0].origData, getColumnKey(stat));
    const other = { ...cond(getColumnKey(stat)) };
    assert.deepEqual(namesFor({ columns: [{ ...stat, name: 'B cells' }], searchBuilderConfig: other }, A, B).searchBuilderConfig, other);
});

test('a view an agent sends back does not lose the names kept for sets and columns', () => {
    const shown = { layout: { panelConfigs: { count: namesFor({ sets: [{ source: leiden, member: { levels: ['c:1'] }, name: 'on a' }] }, A, B),
        table: namesFor({ columns: [{ ...stat, name: 'on a' }] }, A, B) } } };
    const sent = { layout: { panelConfigs: { count: { sets: [] }, table: { columns: [] } } } };
    const back = withKeptNamesOf(sent, shown).layout.panelConfigs;
    assert.deepEqual([back.count.namesOf, back.table.namesOf], [shown.layout.panelConfigs.count.namesOf, shown.layout.panelConfigs.table.namesOf]);
});

/** Every object in `value`, itself too, closed to writing. */
const frozen = (value) => { if (value && typeof value === 'object' && !Object.isFrozen(value)) { Object.freeze(value); Object.values(value).forEach(frozen); } return value; };
const given = (name) => ({
    groups: { partitionings: [{ source: leiden }], ...(name ? { groupOverrides: [{ name: '1', label: name, color: '#f00' }] } : {}) },
    'quantile groups': { partitionings: [{ source: { type: 'obs', key: 'score' }, binning: { n: 4 }, ...(name ? { labels: { '@0': name } } : {}) }] },
    'colors and places': { partitionings: [{ source: leiden, ...(name ? { colors: { overrides: { 'c:1': name } } } : {}) }], ...(name ? { order: { anchors: [{ key: ['c:1'], at: 0, name }], mode: 'hand' } } : {}) },
    sets: { sets: [{ source: leiden, member: { levels: ['c:1'] }, ...(name ? { name } : {}) }] },
    bars: { x: { source: leiden, ...(name ? { labels: { 'c:1': name } } : {}) } },
    columns: { columns: [{ ...stat, ...(name ? { name } : {}) }] },
    'a formula': { columns: [stat, { type: 'derived', key: 'f', column: '', formula: { f: '$0 + 1', of: [{ col: getColumnKey(stat) }], text: '[1: mean \u00b7 X] + 1' }, ...(name ? { name } : {}) }] },
    'a drawn line': { columns: [stat, { type: 'derived', key: '1: mean \u00b7 X \u2212 2\u00b7mean', column: '', expr: { y: stat, x: { type: 'var', key: 'mean', column: '' }, m: 2 }, ...(name ? { name } : {}) }] },
});

/** The same numbers in every run (mulberry32), from 0 up to `n`. */
const drawn = (seed) => (n) => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) % n; };
const WALKS = 200, STEPS = 12;       // chosen: enough for every order of the four, in under a second

for (const kind of Object.keys(given())) {
    test(`${kind}: walks over four datasets, a name given, changed or taken off now and then: each dataset shows its own, and what is given is never written into`, () => {
        const datasets = [A, B, C, '/data/d.zarr'], pick = drawn(20261226);
        const shown = (config) => { const rest = { ...config }; delete rest.namesOf; return rest; };
        for (let walk = 0; walk < WALKS; walk += 1) {
            const own = new Map(), path = [];
            let at = datasets[pick(4)], settings = given()[kind];
            for (let step = 0; step < STEPS; step += 1) {
                if (pick(3) === 0) {
                    const name = pick(4) ? `name ${walk}.${step}` : undefined;
                    own.set(at, name);
                    settings = { ...given(name)[kind], ...(settings.namesOf ? { namesOf: settings.namesOf } : {}) };
                    path.push(`${name || 'no name'} on ${at}`);
                }
                const to = datasets[pick(4)];
                settings = namesFor(frozen(settings), at, to);
                at = to;
                path.push(to);
                assert.deepEqual(shown(settings), given(own.get(at))[kind], path.join(', '));
            }
        }
    });
}

test('a table that keeps names and has none in use: another object with the mark of the dataset that opens', () => {
    const b = frozen(namesFor({ columns: [{ ...stat, name: 'on a' }] }, A, B));
    const c = namesFor(b, B, C);
    assert.notEqual(c, b, 'the page hands on only what is another object');
    assert.equal(b.namesOf.here, datasetMark(B));
    assert.equal(c.namesOf.here, datasetMark(C));
    const last = frozen(namesFor(namesFor({ columns: [stat], namesOf: { here: datasetMark(B), kept: {} } }, B, C), C, A));
    assert.deepEqual(last, { columns: [stat] });
});
