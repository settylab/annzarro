/**
 * The page's verdicts on loops among panels, as a vector file: for each of many generated panel sets, the panels, what `dependsOn` of
 * static/js/utils/panel-references.js says each depends on, and the ids for which `findCycle` of static/js/utils/table-resolver.js finds
 * a loop. The Python ordering core (annzarro/agent/plotspec/graph.py) is held to this file by annzarro/tests/agent/plotspec/test_graph.py:
 * a set of elements is acyclic exactly when the page finds nothing (design-0100-plot-spec.md sections 5 and 7, test 4).
 *
 * This test regenerates the vectors from the page's functions and compares them with annzarro/tests/data/reference_cycle_vectors.json.
 * Rewrite the file with `UPDATE_VECTORS=1 node --test annzarro/tests/js/reference-cycle-vectors.test.mjs` after a deliberate change.
 *
 * The generator is seeded (a PRNG written below; the seed is chosen), so the file is the same on every run. It asserts its own coverage:
 * every way of naming a panel (VIAS, read from the page's source), every source type that holds a panel's id, a column that is shown and a
 * column that is filtered on, at least a fifth of the sets with a loop, and the two chains of section 5 in both forms.
 *
 * What is real and what stands in. Real: `dependsOn`, `findCycle`, the four providers of source types (cell-table-source.js,
 * cell-group-source.js, group-stat-source.js, table-stat-source.js), and the declaring functions of the Cell Grouping, Cell Count and
 * Cell-Gene panels (`groupingReferences`, `countReferences`, `cellGeneReferences`). Stand-in: only the three `registerReferences` calls
 * below, which the panel modules (cell-grouping.js, cell-count.js, cell-gene.js) make and which need a page to load. The declarations
 * of tables, plots, signatures and Gene Set are registered by panel-references.js itself.
 *
 * Run:  node --test annzarro/tests/js/reference-cycle-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { registerReferences, setReferenceHost, dependsOn } from '../../../static/js/utils/panel-references.js';
import { findCycle } from '../../../static/js/utils/table-resolver.js';
import { getColumnKey } from '../../../static/js/utils/column-key.js';
import '../../../static/js/utils/cell-table-source.js';
import '../../../static/js/utils/cell-group-source.js';
import '../../../static/js/utils/group-stat-source.js';
import '../../../static/js/utils/table-stat-source.js';
import { groupingReferences } from '../../../static/js/panels/cell-grouping/factors.js';
import { countReferences } from '../../../static/js/panels/cell-count/controls-model.js';
import { cellGeneReferences } from '../../../static/js/panels/cell-gene/sections.js';

// the stand-ins: the declarations that the page's panel modules make
registerReferences('cell-grouping', groupingReferences);
registerReferences('cell-count', countReferences);
registerReferences('cell-gene', cellGeneReferences);

const FILE = new URL('../data/reference_cycle_vectors.json', import.meta.url);
const SEED = 20261215;     // chosen
const RANDOM_SETS = 240;   // chosen; the file holds these and the four fixed ones

// ---------------------------------------------------------------------------------------------------------- the generator

/** mulberry32: a small seeded PRNG, so that the file does not depend on the engine's Math.random */
function prng(seed) {
    let a = seed >>> 0;
    return () => {
        a = (a + 0x6D2B79F5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

const TYPES = ['cell-table', 'gene-table', 'cell-grouping', 'gene-signature', 'cell-plot', 'gene-plot', 'cell-count', 'cell-gene', 'gene-set'];
const SOURCE_TYPES = ['cell-group', 'table', 'gene-score', 'group-stat', 'table-stat'];

/** One generated set: `{panels, tags}`. A tag is a reference the generator wrote, with the way it names its panel. */
function generate(rand, index) {
    const pick = (list) => (list.length ? list[Math.floor(rand() * list.length)] : null);
    const chance = (p) => rand() < p;
    const count = 3 + Math.floor(rand() * 6);
    const letters = {};
    const panels = [];
    // every type once early, so that a set is rarely without a grouping or a table
    for (let i = 0; i < count; i++) {
        const type = i < 3 ? ['cell-table', 'cell-grouping', 'gene-table'][(index + i) % 3] : pick(TYPES);
        const n = letters[type] = (letters[type] || 0) + 1;
        panels.push({ id: `${type}-${String.fromCharCode(96 + n)}`, type, config: {} });
    }
    const ofType = (...types) => panels.filter((p) => types.includes(p.type)).map((p) => p.id);
    const tables = ofType('cell-table', 'gene-table');
    const groupings = ofType('cell-grouping');
    const scorers = ofType('gene-signature', 'gene-table');
    const tags = [];
    /** the id a source of that type names: a panel, and now and then one the set does not hold */
    const target = (type, from) => {
        if (chance(0.05)) return 'missing-panel';
        const pool = { 'cell-group': groupings, 'group-stat': groupings, table: tables, 'table-stat': tables, 'gene-score': scorers }[type];
        return chance(0.1) ? pick(pool) : pick(pool.filter((id) => id !== from));   // a panel names itself now and then (a hand-edited link)
    };
    const tag = (from, to, via, extra) => tags.push({ from, to, via, ...extra });
    /** a source `{type, key}` of one of `types`, or an obs one when no panel fits */
    const source = (from, types, via) => {
        const type = pick(types);
        const key = chance(0.6) ? target(type, from) : null;
        if (key === null) return { type: 'obs', key: 'celltype' };
        tag(from, key, via, { sourceType: type });
        return { type, key };
    };
    for (const panel of panels) {
        const { id, type, config } = panel;
        if (type === 'cell-table' || type === 'gene-table') {
            config.columns = [];
            const criteria = [];
            const used = new Set();
            for (let k = 0; k < 4; k++) {
                if (!chance(0.3)) continue;
                const columnType = pick(['cell-group', 'group-stat', 'gene-score', 'table-stat']);
                const key = target(columnType, id);
                if (!key) continue;
                const column = { type: columnType, key, ...(columnType === 'cell-group' ? {} : { column: 'mean' }) };
                const columnKey = getColumnKey(column);
                if (used.has(columnKey)) continue;
                used.add(columnKey);
                config.columns.push(column);
                const filtered = chance(0.45);
                if (filtered) criteria.push({ origData: columnKey, condition: '=', value: ['x'] });
                tag(id, key, filtered ? 'filter' : 'source', { sourceType: columnType, column: filtered ? 'filtered' : 'shown' });
            }
            config.columns.push({ type: 'obs', key: 'celltype' });
            if (criteria.length) config.searchBuilderConfig = { logic: 'AND', criteria };
            if (chance(0.12)) {
                const key = pick([...tables, ...scorers].filter((s) => s !== id || chance(0.1)));
                config.tableFilter = key;
                tag(id, key, 'filter', { field: 'tableFilter' });
            } else if (chance(0.3)) config.tableFilter = 'none';
        } else if (type === 'cell-grouping') {
            config.partitionings = [];
            for (let k = 0, n = 1 + Math.floor(rand() * 3); k < n; k++) {
                config.partitionings.push({ source: source(id, ['table', 'gene-score', 'cell-group'], 'partitioning') });
            }
        } else if (type === 'cell-plot' || type === 'gene-plot') {
            if (chance(0.4)) {
                const key = pick([...tables, ...scorers].filter((s) => s !== id || chance(0.1)));
                config.tableFilter = key;
                tag(id, key, 'filter', { field: 'tableFilter' });
            }
            for (const axis of ['x', 'y', 'z', 'color']) {
                if (chance(0.5)) config[axis] = source(id, SOURCE_TYPES, 'axis');
            }
            if (chance(0.4)) config.hoverInfo = [source(id, SOURCE_TYPES, 'axis'), source(id, SOURCE_TYPES, 'axis')];
            if (chance(0.3)) {
                // a remembered source: an axis keeps its earlier source (`history`) only to restore it; it follows a remap and is no edge
                const axis = pick(['x', 'y', 'z', 'color']);
                const type = pick(['cell-group', 'table', 'gene-score']);
                const key = target(type, id);
                if (key) {
                    config[axis] = { ...(config[axis] || { type: 'obs', key: 'celltype' }), history: { [type]: { type, key } } };
                    tag(id, key, 'axis', { sourceType: type, remembered: true });
                }
            }
        } else if (type === 'cell-count') {
            for (const field of ['x', 'y', 'split']) {
                if (chance(0.6)) config[field] = { source: source(id, ['table', 'gene-score', 'cell-group'], 'partitioning') };
            }
            if (chance(0.3)) config.value = { factor: { source: source(id, ['table', 'gene-score', 'cell-group'], 'partitioning') } };
            config.sets = [];
            for (let k = 0, n = Math.floor(rand() * 3); k < n; k++) config.sets.push({ source: source(id, ['table', 'gene-score', 'cell-group'], 'set') });
            if (chance(0.4)) config.measure = { source: source(id, ['table', 'gene-score', 'cell-group'], 'measure') };
        } else if (type === 'cell-gene') {
            if (chance(0.6)) {
                const key = target('cell-group', id);
                if (key) { config.cellAxis = { type: 'cell-group', key }; tag(id, key, 'axis', { sourceType: 'cell-group' }); }
            }
            config.sections = [];
            for (let k = 0, n = 1 + Math.floor(rand() * 3); k < n; k++) {
                const key = chance(0.05) ? 'missing-panel' : pick(scorers.filter((s) => s !== id));
                if (!key) continue;
                config.sections.push({ source: key });
                tag(id, key, 'section', {});
            }
        } else if (type === 'gene-set') {
            const key = pick([...tables, ...scorers].filter((s) => s !== id || chance(0.1)));
            if (key) { config.tableFilter = key; tag(id, key, 'filter', { field: 'tableFilter' }); }
        } else if (type === 'gene-signature') config.genes = ['G1', 'G2'];
    }
    return { name: `generated ${index}`, panels, tags };
}

// ---------------------------------------------------------------------------------------------------------- the two chains of section 5

const filteredOn = (column) => ({ logic: 'AND', criteria: [{ origData: getColumnKey(column), condition: '=', value: ['x'] }] });
const groupingOf = (source) => ({ type: 'cell-grouping', config: { partitionings: [{ source }] } });
const withIds = (byId) => Object.entries(byId).map(([id, p]) => ({ id, type: p.type, config: p.config }));

function fixed() {
    const d1 = { type: 'cell-group', key: 'cell-grouping-b' };
    const d2 = { type: 'group-stat', key: 'cell-grouping-b', column: 'mean' };
    const d1Panels = (config) => withIds({
        'cell-table-a': { type: 'cell-table', config: { columns: [d1], ...config } },
        'cell-grouping-b': groupingOf({ type: 'table', key: 'cell-table-a' })
    });
    const d2Panels = (config) => withIds({
        'gene-table-a': { type: 'gene-table', config: { columns: [d2], ...config } },
        'cell-grouping-b': groupingOf({ type: 'gene-score', key: 'gene-table-a' })
    });
    return [
        { name: 'D1: a table shows a grouping made from its rows', panels: d1Panels({}) },
        { name: 'D1 filtered on that column', panels: d1Panels({ searchBuilderConfig: filteredOn(d1) }) },
        { name: 'D2: a gene table shows the statistic of a grouping made from its score', panels: d2Panels({}) },
        { name: 'D2 filtered on that column', panels: d2Panels({ searchBuilderConfig: filteredOn(d2) }) }
    ];
}

// ---------------------------------------------------------------------------------------------------------- the page's verdicts

/** What the page says of a set of panels: what each depends on, and the ids in which `findCycle` finds a loop. */
function verdicts(panels) {
    const byId = Object.fromEntries(panels.map((p) => [p.id, p]));
    setReferenceHost({
        panel: (id) => (Object.prototype.hasOwnProperty.call(byId, id) ? byId[id] : null),
        ids: () => panels.map((p) => p.id)
    });
    const depends = {};
    for (const p of panels) depends[p.id] = dependsOn(p.id);
    const cyclic = panels.map((p) => p.id).filter((id) => findCycle(id, dependsOn) !== null).sort();
    return { depends, cyclic };
}

function build() {
    const rand = prng(SEED);
    const sets = [...fixed().map((s) => ({ ...s, tags: null })), ...Array.from({ length: RANDOM_SETS }, (_, i) => generate(rand, i))];
    return sets.map((s) => {
        const panels = JSON.parse(JSON.stringify(s.panels));
        return { name: s.name, panels, ...verdicts(panels), tags: s.tags };
    });
}

const now = build();
const vectors = now.map(({ name, panels, depends, cyclic }) => ({ name, panels, depends, cyclic }));   // the generator's tags stay out of the file

// ---------------------------------------------------------------------------------------------------------- tests

test('the cycle vectors are what the page computes', () => {
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(vectors, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(vectors)));
});

test('the generator covers every way a panel is named, every source type, a shown and a filtered column, and loops', () => {
    assert.ok(vectors.length >= 200, `${vectors.length} sets`);
    const source = fs.readFileSync(new URL('../../../static/js/utils/panel-references.js', import.meta.url), 'utf8');
    const vias = new Set([...source.match(/const VIAS = new Set\(\[([^\]]*)\]\)/)[1].matchAll(/'([^']+)'/g)].map((m) => m[1]));
    assert.ok(vias.size >= 7, [...vias].join());
    const tagged = now.filter((s) => s.tags).flatMap((s) => s.tags.filter((t) => s.panels.some((p) => p.id === t.to)));   // a panel the set holds
    assert.deepEqual([...new Set(tagged.map((t) => t.via))].sort(), [...vias].sort(), 'every via of VIAS, and none besides');
    assert.deepEqual([...new Set(tagged.map((t) => t.sourceType).filter(Boolean))].sort(), [...SOURCE_TYPES].sort());
    assert.ok(tagged.some((t) => t.column === 'shown'), 'a shown column');
    assert.ok(tagged.some((t) => t.column === 'filtered'), 'a filtered column');
    assert.ok(tagged.some((t) => t.remembered), 'a remembered source (an axis history), which is no edge');
    const looped = vectors.filter((s) => s.cyclic.length);
    assert.ok(looped.length * 5 >= vectors.length, `${looped.length} of ${vectors.length} sets have a loop`);
    assert.ok(vectors.some((s) => !s.cyclic.length && Object.values(s.depends).some((d) => d.length)), 'sets with edges and no loop');
});

test('D1 and D2 of section 5, shown and filtered, are what the page says of them (reference-chains.test.mjs, verbatim)', () => {
    const [d1, d1f, d2, d2f] = vectors;
    assert.deepEqual(d1.depends, { 'cell-table-a': [], 'cell-grouping-b': ['cell-table-a'] });
    assert.deepEqual(d1.cyclic, []);
    assert.deepEqual(d1f.cyclic, ['cell-grouping-b', 'cell-table-a']);
    assert.deepEqual(d2.depends, { 'gene-table-a': [], 'cell-grouping-b': ['gene-table-a'] });
    assert.deepEqual(d2.cyclic, []);
    assert.deepEqual(d2f.cyclic, ['cell-grouping-b', 'gene-table-a']);
});

test('what the generator wrote is what the page reads: each tagged reference is an edge unless it is a shown column or a remembered source', () => {
    const declared = { 'cell-grouping': groupingReferences, 'cell-count': countReferences, 'cell-gene': cellGeneReferences };
    for (const set of now.filter((s) => s.tags)) {
        const ids = new Set(set.panels.map((p) => p.id));
        for (const panel of set.panels) {
            const mine = set.tags.filter((t) => t.from === panel.id);
            const expected = [...new Set(mine.filter((t) => t.via !== 'source' && !t.remembered && ids.has(t.to)).map((t) => t.to))].sort();
            assert.deepEqual([...set.depends[panel.id]].sort(), expected, `${set.name}: ${panel.id}`);
            if (declared[panel.type]) {
                // the page's own declaring function says the same of the way each panel is named
                assert.deepEqual(declared[panel.type](panel.config).map((r) => [r.id, r.via]), mine.map((t) => [t.to, t.via]), `${set.name}: ${panel.id}`);
            }
        }
    }
});
