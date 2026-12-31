/**
 * Every free text a panel's settings can hold is sorted here by what it says. A name of a group of one dataset must not be used over
 * another (utils/names-of-dataset.js); a title of the user's own stays. A new field of the schema turns this red until it is sorted.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { namesFor, useNames, datasetMark } from '../../../static/js/utils/names-of-dataset.js';

const TYPES = JSON.parse(fs.readFileSync(new URL('../../../static/js/panels/panel-schema.json', import.meta.url), 'utf8')).panelTypes;
const KINDS = new Set(['string', 'object', 'list', 'boolean', 'number', 'enum', 'dataRef', 'factor', 'panelRef']);
const under = (paths, ...ends) => paths.flatMap((p) => ends.map((e) => `${p}.${e}`));
const FACTORS = ['partitionings[]', 'x', 'y', 'split', 'value.factor'];
const SERVICES = ['enrichr', 'gprofiler-gost', 'hpa', 'links', 'mygene-card', 'mygene-mapping', 'reactome', 'string-enrichment', 'string-network', 'string-partners'];

/** Says what a group of one dataset is: kept aside over another. */
const OF_A_DATASET = ['groupOverrides[].label', 'groupOverrides[].color', 'order.anchors[].key[]', 'order.anchors[].after[]', 'sets[].name',
    'columns[].name', 'columns[].formula.text', ...under(FACTORS, 'labels', 'colors.overrides')];
/** The user's own title or look; a set's colour marks its place in the plot, not what it holds. */
const OF_THE_USER = ['title', 'xaxisTitle', 'yaxisTitle', 'zaxisTitle', 'sections[].title', 'sets[].color', 'separator'];
/** An id, a column, a gene, a cell, a condition or a kind of plot: looked up or worked out anew in the open dataset, and no name. */
const LOOKED_UP = ['id', 'idColumn', 'input', 'cluster', 'closedSelection', 'consent.hosts[]', 'consent.selection', 'currentEntries[]', 'down[]', 'filteredCells[]',
    'filteredGenes[]', 'genes[]', 'groupOverrides[].name', 'groupOverrides[].key[]', 'links.columns[]', 'measure', 'methods[]', 'searchText', 'subsettedCells[]',
    'subsettedGenes[]', 'tickDensity', 'value', 'viewport2D', 'visible.keys[][]', 'color', 'color.layer', 'color.map', 'color.palette', 'colors.palette', 'height',
    'height.layer', 'size', 'size.layer', 'columns[].formula.f', 'columns[].formula.of[].col', 'searchBuilderConfig.criteria[]', 'searchBuilderConfig.logic',
    'sections', 'sections[]', 'sections[].gene', 'sets[]', 'sets[].member', 'sets[].member.group[]', 'sets[].member.levels[]',
    ...under(FACTORS, 'colors.palette', 'levels[]', 'ticked[]', 'unticked[]'), ...under(['scoreOptions'], 'input', 'layers[]', 'methods[]', 'offered[]'),
    'rings.factors[]', ...under(['rings.factors[]'], 'type', 'key', 'column', 'layer'), ...SERVICES.map((s) => `sections.${s}.params`)];

/** The paths of every free text, open map and untyped list in the settings of all panels; `seen`: every setting looked at. */
function freeFields() {
    const paths = new Set(), seen = new Set();
    const walk = (spec, path) => {
        seen.add(spec);
        if ((spec.kind === 'string' && !spec.values) || (spec.kind === 'object' && (!spec.keys || spec.open)) || (spec.kind === 'list' && !spec.items)) paths.add(path);
        for (const [key, inner] of Object.entries(spec.keys || {})) walk(inner, `${path}.${key}`);
        if (spec.items && spec.items.kind) walk(spec.items, `${path}[]`);
    };
    for (const type of Object.values(TYPES)) for (const [key, spec] of Object.entries(type.keys)) walk(spec, key);
    return { paths, seen };
}

test('every free text of the panels\' settings is sorted, once', () => {
    const sorted = [...OF_A_DATASET, ...OF_THE_USER, ...LOOKED_UP];
    const { paths } = freeFields();
    assert.deepEqual(sorted.filter((p, i) => sorted.indexOf(p) !== i), [], 'sorted twice');
    assert.deepEqual([...paths].filter((p) => !sorted.includes(p)), [], 'not sorted: whose name is it?');
    assert.deepEqual(sorted.filter((p) => !paths.has(p)), [], 'no longer in the schema');
});

test('the walk looks at every setting of the schema', () => {
    const { seen } = freeFields();
    const missed = [];
    const look = (x, at) => {
        if (!x || typeof x !== 'object') return;
        if (KINDS.has(x.kind) && !seen.has(x)) missed.push(at);
        for (const [key, inner] of Object.entries(x)) look(inner, `${at}.${key}`);
    };
    for (const [name, type] of Object.entries(TYPES)) look(type.keys, name);
    assert.deepEqual(missed, []);
    assert.ok(seen.size > 500);
});

const GIVEN = 'given by hand', A = '/data/a.zarr', B = '/data/b.zarr';
const source = { type: 'obs', key: 'leiden' };
const stat = { type: 'group-stat', key: 'cell-grouping-1', column: '["c:1"]', stat: 'mean', layer: 'X', groupWas: ['1'] };
const read = 'group-stat_cell-grouping-1_\u241e5b\u241e"c:1"\u241e5d\u241e__of_X__as_mean';
const grouping = (more) => ({ partitionings: [{ source }], ...more });
const at = { 'partitionings[]': (f) => ({ partitionings: [f] }), x: (x) => ({ x }), y: (y) => ({ x: { source }, y }), split: (split) => ({ x: { source }, split }),
    'value.factor': (factor) => ({ x: { source }, value: { kind: 'factor', factor } }) };
const CASES = {
    'groupOverrides[].label': grouping({ groupOverrides: [{ name: '1', key: ['c:1'], label: GIVEN }] }),
    'groupOverrides[].color': grouping({ groupOverrides: [{ name: '1', key: ['c:1'], color: GIVEN }] }),
    'order.anchors[].key[]': grouping({ order: { by: 'name', anchors: [{ key: [GIVEN], after: null }] } }),
    'order.anchors[].after[]': grouping({ order: { by: 'name', anchors: [{ key: ['c:1'], after: [GIVEN] }] } }),
    'sets[].name': { sets: [{ source, member: { levels: ['c:1'] }, name: GIVEN }] },
    'columns[].name': { columns: [{ ...stat, name: GIVEN }] },
    'columns[].formula.text': { columns: [stat, { type: 'derived', key: 'f', column: '', formula: { f: '$0 * 2', of: [{ col: read }], text: `[${GIVEN}] * 2` } }] },
    ...Object.fromEntries(FACTORS.flatMap((f) => [[`${f}.labels`, at[f]({ source, labels: { 'c:1': GIVEN } })],
        [`${f}.colors.overrides`, at[f]({ source, colors: { overrides: { 'c:1': GIVEN } } })]]))
};

test('every name of a dataset has a case', () => assert.deepEqual(Object.keys(CASES).sort(), [...OF_A_DATASET].sort()));

for (const [field, given] of Object.entries(CASES)) {
    test(`${field}: not in use over another dataset, offered there, and back on its own`, () => {
        const there = namesFor(given, A, B);
        const { namesOf, ...used } = there;
        assert.ok(!JSON.stringify(used).includes(GIVEN), JSON.stringify(used));
        assert.ok(JSON.stringify(namesOf.kept[datasetMark(A)]).includes(GIVEN));
        const taken = { ...useNames(there, datasetMark(A)) };
        delete taken.namesOf;
        assert.ok(JSON.stringify(taken).includes(GIVEN));
        assert.deepEqual(namesFor(there, B, A), given);
    });
}
