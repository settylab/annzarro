/**
 * "Nothing is typed twice": a panel descriptor takes every constant that a module of the page owns from that module.
 * These tests hold the descriptors to the modules' values, and the one copy that is kept on purpose (a grouping's
 * `binning.outside` is the subset of binning.js OUTSIDE that a grouping accepts) to its module.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { quiet, descriptors } from './panel-schema-lib.mjs';

/** Every enum spec of a descriptor, with its dotted path. */
function enums(descriptor) {
    const out = [];
    const walk = (s, path) => {
        if (!s || typeof s !== 'object') return;
        if (s.kind === 'enum') out.push({ path, values: s.values });
        if (s.items) walk(s.items, `${path}[]`);
        if (s.keys) for (const [k, v] of Object.entries(s.keys)) walk(v, path ? `${path}.${k}` : k);
    };
    walk({ keys: descriptor.keys }, '');
    return out;
}
const slotsOf = (descriptor) => {
    const out = [];
    const walk = (s) => { if (!s || typeof s !== 'object') return; if (s.slots) out.push(s.slots); if (s.items) walk(s.items); if (s.keys) Object.values(s.keys).forEach(walk); };
    walk({ keys: descriptor.keys });
    return out;
};

test('the Cell Grouping enums are the modules\' own arrays', async () => {
    const g = enums((await descriptors())['cell-grouping']);
    const { SMALL_MODES, REST_VALUES } = await quiet('utils/cell-grouping.js');
    const { KNOWN_RULES } = await quiet('utils/order-schema.js');
    const { MODES } = await quiet('utils/group-visible.js');
    const { EDGES_FROM, BINNING_METHODS } = await quiet('utils/binning.js');
    for (const [name, want] of Object.entries({ SMALL_MODES, REST_VALUES, KNOWN_RULES, MODES, EDGES_FROM, BINNING_METHODS })) {
        assert.ok(g.some((e) => JSON.stringify(e.values) === JSON.stringify(want)), `${name} ${JSON.stringify(want)} is an enum of the cell-grouping descriptor`);
    }
});

test('a grouping\'s binning.outside is a subset of the OUTSIDE values of binning.js (the copy kept on purpose)', async () => {
    const { OUTSIDE } = await quiet('utils/binning.js');
    const e = enums((await descriptors())['cell-grouping']).filter((x) => /binning\.outside$/.test(x.path));
    assert.ok(e.length >= 1, 'the descriptor declares binning.outside');
    for (const { values } of e) for (const v of values) assert.ok(OUTSIDE.includes(v), `${v} is an OUTSIDE value`);
});

test('the source type lists of the descriptors are built from the registry\'s and the sources\' own types', async () => {
    const ds = await descriptors();
    const { CELL_BUILT_IN_TYPES, GENE_BUILT_IN_TYPES } = await quiet('utils/source-registry.js');
    const { TABLE_TYPE } = await quiet('utils/grouping-entry.js');
    const { SCORE_TYPE } = await quiet('utils/score-source.js');
    const { cellGroupType } = await quiet('utils/cell-group-source.js');
    const { GROUP_STAT_TYPE } = await quiet('utils/group-stat-source.js');
    const { TABLE_STAT_TYPE } = await quiet('utils/table-stat-source.js');
    const cellWant = [...CELL_BUILT_IN_TYPES, TABLE_TYPE, SCORE_TYPE, cellGroupType()].sort();
    for (const t of ['cell-count', 'cell-grouping']) {
        assert.ok(slotsOf(ds[t]).every((s) => JSON.stringify([...s].sort()) === JSON.stringify(cellWant)), `${t}: ${JSON.stringify(cellWant)}`);
    }
    assert.deepEqual(slotsOf(ds['gene-plot'])[0], [...GENE_BUILT_IN_TYPES, GROUP_STAT_TYPE, TABLE_STAT_TYPE]);
    const want = JSON.stringify([...CELL_BUILT_IN_TYPES, TABLE_TYPE, cellGroupType(), SCORE_TYPE].sort());
    assert.ok(slotsOf(ds['cell-plot']).some((s) => JSON.stringify([...s].sort()) === want), 'cell-plot offers the full cell source list on an axis');
});

test('the Cell Count descriptor takes the UpSet and density limits from their modules', async () => {
    const { UPSET, TOP_MAX, UPSET_SORTS } = await quiet('utils/set-plot-model.js');
    const { ADJUST, LABEL_KINDS } = await quiet('panels/cell-count/controls-model.js');
    const d = (await descriptors())['cell-count'];
    assert.equal(d.keys.top.max, TOP_MAX);
    assert.equal(d.keys.top.default, UPSET.top);
    assert.equal(d.keys.minSize.default, UPSET.minSize);
    assert.deepEqual([d.keys.adjust.min, d.keys.adjust.max], [ADJUST.min, ADJUST.max]);
    const e = enums(d);
    assert.ok(e.some((x) => JSON.stringify(x.values) === JSON.stringify(LABEL_KINDS)), 'LABEL_KINDS');
    assert.ok(e.some((x) => x.values.includes(UPSET_SORTS[1]) && UPSET_SORTS.every((v) => x.values.includes(v))), 'UPSET_SORTS');
});
