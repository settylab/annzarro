// The attributes the descriptors gain (design-0100-one-source.md section 4, lane B) hold what they say, against the modules that own the facts.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ROOT, quiet, readSchema } from './panel-schema-lib.mjs';

const idx = await quiet('panels/schema/index.js');
const { SLOTS, KEY_ATTRIBUTES, TYPE_ATTRIBUTES } = await quiet('panels/schema/vocabulary.js');
const { CELL_BUILT_IN_TYPES, GENE_BUILT_IN_TYPES, allSources, isProviderType } = await quiet('utils/source-registry.js');
const { VIAS, isPanelSourceType } = await quiet('utils/panel-references.js');
for (const f of ['group-stat-source', 'cell-table-source', 'score-source', 'cell-group-source', 'table-stat-source']) await quiet(`utils/${f}.js`);
const registry = JSON.parse(readFileSync(join(ROOT, 'static', 'js', 'panels', 'panel-types.json'), 'utf8'));

/** Every spec of a descriptor with its path (keys, items, nested keys). */
function specs(descriptor) {
    const out = [];
    const walk = (s, path) => {
        if (!s || typeof s !== 'object') return;
        out.push([path, s]);
        if (s.items) walk(s.items, `${path}[]`);
        if (s.keys) for (const [k, v] of Object.entries(s.keys)) walk(v, `${path}.${k}`);
    };
    for (const [k, s] of Object.entries(descriptor.keys)) walk(s, `${descriptor.type}.${k}`);
    return out;
}

test('the index holds exactly the non-reserved types of panel-types.json, in its order', () => {
    assert.deepEqual([...idx.TYPES], registry.filter((t) => !t.reserved).map((t) => t.type));
    assert.deepEqual(Object.keys(idx.DESCRIPTORS), [...idx.TYPES]);
    assert.deepEqual([...idx.RESERVED_TYPES], registry.filter((t) => t.reserved).map((t) => t.type));
    for (const t of idx.TYPES) assert.equal(idx.DESCRIPTORS[t].type, t);
});

test('the attributes of a type and of a key hold the values the vocabulary allows', () => {
    for (const d of Object.values(idx.DESCRIPTORS)) {
        assert.ok(['cells', 'genes'].includes(d.entity), `${d.type}.entity`);
        assert.ok(typeof d.defaultTitle === 'string' && d.defaultTitle, `${d.type}.defaultTitle`);
        for (const k of Object.keys(d)) assert.ok(['type', 'label', 'summary', 'look', 'keys', 'normalizer', 'initial', 'initialLook', 'columnRole', ...TYPE_ATTRIBUTES].includes(k), `${d.type}: unknown attribute ${k}`);
        for (const n of d.notCaptured || []) assert.ok(n.what && n.why, `${d.type}.notCaptured needs what and why`);
        for (const [path, s] of specs(d)) {
            for (const [a, allowed] of Object.entries(KEY_ATTRIBUTES)) if (s[a] !== undefined) assert.ok(allowed.includes(s[a]), `${path}.${a} = ${s[a]}`);
            if (s.followsSwitch) assert.equal(d.keys[s.followsSwitch] && d.keys[s.followsSwitch].kind, 'boolean', `${path}.followsSwitch names a boolean key`);
        }
    }
    assert.equal(idx.DESCRIPTORS['cell-plot'].largeMode, true);
});

test('the type attributes agree with the registry: `plot` is the registry\'s, and every plot has an entity', () => {
    assert.deepEqual([...idx.PLOT_TYPES], registry.filter((t) => t.plot === true).map((t) => t.type));
    const schema = readSchema();
    for (const t of idx.TYPES) assert.equal(schema.panelTypes[t].plot, registry.find((e) => e.type === t).plot === true, t);
});

test('every panel reference and every reference to a provider names how it is named (`via`), from the page\'s own list', () => {
    const bad = [];
    for (const d of Object.values(idx.DESCRIPTORS)) {
        for (const [path, s] of specs(d)) {
            const names = s.kind === 'panelRef' || ((s.kind === 'dataRef' || s.kind === 'factor') && (s.slots || []).some(isProviderType));
            if (!names) continue;
            if (!VIAS.has(s.via)) bad.push(`${path}: via ${JSON.stringify(s.via)} is not one of ${[...VIAS]}`);
        }
    }
    assert.deepEqual(bad, []);
});

test('the slot table is the registry\'s built-in lists, and the schema states the plottable ones', () => {
    const plottable = Object.keys(SLOTS).filter((k) => SLOTS[k].plottable);
    assert.deepEqual([...CELL_BUILT_IN_TYPES].sort(), plottable.filter((k) => ['cells', 'both'].includes(SLOTS[k].axis)).sort());
    assert.deepEqual([...GENE_BUILT_IN_TYPES].sort(), plottable.filter((k) => ['genes', 'both'].includes(SLOTS[k].axis)).sort());
    for (const k of plottable) assert.ok(k === 'none' || !isProviderType(k), `${k} is built in`);
    for (const k of Object.keys(SLOTS)) if (SLOTS[k].plottable) assert.equal(isProviderType(k), false, k);
    assert.equal(isProviderType('raw'), true, 'raw is not a source a plot reads');
    const schema = readSchema();
    assert.deepEqual(schema.dataRef.builtInSlots, plottable);
    assert.deepEqual(schema.slots, JSON.parse(JSON.stringify(SLOTS)));
    assert.deepEqual(SLOTS.layer.implicit, ['X']);
    assert.equal(SLOTS.obs.indexKey && SLOTS.var.indexKey, true);
    for (const k of ['obsm', 'varm']) assert.equal(SLOTS[k].column, 'dimension');
});

test('a provider that names panels is a panel source of panel-references.js, and the schema states its panel types', async () => {
    const schema = readSchema();
    const named = allSources().filter((p) => p.names);
    assert.deepEqual(named.map((p) => p.type).sort(), ['cell-group', 'gene-score', 'group-stat', 'table', 'table-stat']);
    for (const p of named) {
        assert.deepEqual(schema.sources[p.type].panelTypes, p.names, p.type);
        for (const t of p.names) assert.ok(idx.TYPES.includes(t), `${p.type} names ${t}`);
        assert.ok(isPanelSourceType(p.type), `${p.type} is registered as a panel source`);
    }
    for (const p of allSources()) if (!p.names) assert.equal(isPanelSourceType(p.type), false, `${p.type} names no panel and is not a panel source`);
});

test('names and holds mark the keys that carry dataset names', () => {
    const named = (a) => idx.TYPES.flatMap((t) => specs(idx.DESCRIPTORS[t]).filter(([, s]) => s[a]).map(([p, s]) => `${p}=${s[a]}`));
    assert.deepEqual(named('names').sort(), ['cell-gene.color.layer=layer', 'cell-gene.height.layer=layer', 'cell-gene.sections[].gene=var', 'cell-gene.size.layer=layer']);
    assert.deepEqual(named('holds').sort(), ['cell-table.currentEntries=names', 'cell-table.closedSelection=names', 'cell-table.filteredCells=names', 'gene-table.currentEntries=names', 'gene-table.closedSelection=names', 'gene-table.filteredGenes=names'].sort());
});

test('a Cell Count input has the structure of a Cell Grouping factor, its source a data reference', () => {
    const grouping = idx.DESCRIPTORS['cell-grouping'].keys.partitionings.items.keys;
    const input = idx.DESCRIPTORS['cell-count'].keys.x;
    assert.equal(input.kind, 'factor');
    assert.equal(input.keys.source.kind, 'dataRef');
    const shared = ['unticked', 'ticked', 'fixed', 'levels', 'rest', 'labels', 'binning', 'colors'];
    for (const k of shared) assert.ok(input.keys[k] && grouping[k], k);
    assert.deepEqual(Object.keys(input.keys), ['source', ...shared, 'locked']);
    // the binning's methods come from binning.js, once
    const methods = (s) => s.keys.method.values;
    assert.deepEqual(methods(input.keys.binning), methods(grouping.binning));
    assert.deepEqual(input.keys.binning.keys.outside.values, ['clamp', 'exclude']);
    assert.deepEqual(grouping.binning.keys.outside.values, ['clamp']);
    for (const t of ['x', 'y', 'split']) assert.deepEqual(Object.keys(idx.DESCRIPTORS['cell-count'].keys[t].keys), Object.keys(input.keys));
    assert.ok(!/equal_width\|equal_count/.test(input.doc), 'the methods are not retyped in the sentence');
});

test('the document grammar states what `check` tier 0 holds a layout to', () => {
    const schema = readSchema();
    const node = schema.document.view.keys.layout.keys.hierarchy.items.keys;
    assert.equal(node.id.pattern, '^[A-Za-z0-9_.:-]+$');
    assert.equal(node.id.maxLength, 128);
    assert.equal(node.children.minItems, 2);
    assert.equal(node.panes.sameLengthAs, 'children');
    assert.equal(node.panes.sumsTo, 100);
    assert.equal(node.panes.items.keys.percentage.exclusiveMin, true);
    assert.equal(node.height.topLevelOnly, true);
    assert.deepEqual(node.type.values, ['tile', 'split', 'selector']);
    assert.deepEqual(node.direction.values, ['horizontal', 'vertical']);
    assert.equal(schema.document.view.keys.constants.keys.focusedGene.names, 'var');
    assert.equal(schema.document.view.keys.constants.keys.focusedCell.names, 'obs');
});

test('the reserved types and the drift in the generated schema are the index\'s', () => {
    const schema = readSchema();
    assert.deepEqual(schema.reservedTypes, [...idx.RESERVED_TYPES]);
    for (const t of idx.TYPES) for (const a of TYPE_ATTRIBUTES) {
        const d = idx.DESCRIPTORS[t];
        assert.deepEqual(schema.panelTypes[t][a], d[a], `${t}.${a}`);
    }
});

test('a Cell Count mode states which inputs it reads as numbers (`numeric`), from the model\'s own table', async () => {
    const { MODES, COUNT_MODES } = await quiet('utils/count-plot-model.js');
    const NUMERIC_INPUTS = Object.fromEntries(COUNT_MODES.map((m) => [m, MODES[m].numeric || []]));
    const mode = idx.DESCRIPTORS['cell-count'].keys.mode;
    assert.ok(mode.numeric && typeof mode.numeric === 'object', 'mode states `numeric`');
    assert.deepEqual(Object.keys(mode.numeric), [...COUNT_MODES]);
    assert.ok(Object.isFrozen(MODES.histogram) && Object.isFrozen(MODES.histogram.numeric), 'the model\'s table is frozen all the way down');
    assert.deepEqual(readSchema().panelTypes['cell-count'].keys.mode.numeric, JSON.parse(JSON.stringify(NUMERIC_INPUTS)));
    assert.deepEqual(mode.numeric.histogram, ['x']);
    assert.deepEqual(mode.numeric.density2d, ['x', 'y']);
    assert.deepEqual(mode.numeric.bar, []);
});

test('the panels a provider names are the ones its own module resolves a key to', () => {
    // one panel of every type stands in for the page's registry; a provider lists (or resolves) only the panels it reads
    const panel = (type) => ({ getType: () => type, getId: () => `${type}-1`, getTitle: () => type, getConfig: () => ({}), getSettings: () => ({}), getOptions: () => ({}), getMethods: () => ({}) });
    const panels = idx.TYPES.map(panel);
    const had = globalThis.PanelManager;
    globalThis.PanelManager = { getPanel: (id) => panels.find((p) => p.getId() === id) || null, getAllPanels: () => panels, getActivePanels: () => panels };
    try {
        const resolved = (p) => idx.TYPES.filter((t) => p.entities().some((e) => e.id === `${t}-1`)).sort();
        const listing = allSources().filter((p) => p.names && p.entities().length);
        assert.deepEqual(listing.map((p) => p.type).sort(), ['cell-group', 'gene-score', 'group-stat', 'table-stat'], 'these four list the panels they read');
        const agrees = (p) => JSON.stringify(resolved(p)) === JSON.stringify([...p.names].sort());
        for (const p of listing) assert.ok(agrees(p), `${p.type}: the panel types it lists are the ones it names, both ways`);
        // the check is not vacuous: the wrong name, and a missing one, are seen (cell-group naming the table panel; the score source without the gene table)
        const group = allSources().find((p) => p.type === 'cell-group'), score = allSources().find((p) => p.type === 'gene-score');
        const names = (p, v, fn) => { const old = p.names; p.names = v; try { return fn(); } finally { p.names = old; } };
        assert.equal(names(group, ['cell-table'], () => agrees(group)), false);
        assert.equal(names(group, ['cell-grouping', 'cell-table'], () => agrees(group)), false);
        assert.equal(names(score, ['gene-signature'], () => agrees(score)), false);
    } finally { if (had === undefined) delete globalThis.PanelManager; else globalThis.PanelManager = had; }
    // the cell-table source lists nothing: it checks the type of the panel a key names, once, in its own module
    const text = readFileSync(join(ROOT, 'static', 'js', 'utils', 'cell-table-source.js'), 'utf8');
    const checked = [...text.matchAll(/getType\(\)\s*[!=]==\s*'([a-z-]+)'/g)].map((m) => m[1]);
    assert.deepEqual([...new Set(checked)], allSources().find((p) => p.type === 'table').names);
});

test('a Cell Count mode states which inputs it reads as numbers (`numeric`), from the model\'s own table', async () => {
    const { MODES, COUNT_MODES } = await quiet('utils/count-plot-model.js');
    const NUMERIC_INPUTS = Object.fromEntries(COUNT_MODES.map((m) => [m, MODES[m].numeric || []]));
    const mode = idx.DESCRIPTORS['cell-count'].keys.mode;
    assert.ok(mode.numeric && typeof mode.numeric === 'object', 'mode states `numeric`');
    assert.deepEqual(Object.keys(mode.numeric), [...COUNT_MODES]);
    assert.ok(Object.isFrozen(MODES.histogram) && Object.isFrozen(MODES.histogram.numeric), 'the model\'s table is frozen all the way down');
    assert.deepEqual(readSchema().panelTypes['cell-count'].keys.mode.numeric, JSON.parse(JSON.stringify(NUMERIC_INPUTS)));
    assert.deepEqual(mode.numeric.histogram, ['x']);
    assert.deepEqual(mode.numeric.density2d, ['x', 'y']);
    assert.deepEqual(mode.numeric.bar, []);
});

test('the panels a provider names are the ones its own module resolves a key to', () => {
    const files = { 'cell-group': 'cell-group-source', table: 'cell-table-source', 'gene-score': 'score-source', 'group-stat': 'group-stat-source', 'table-stat': 'table-stat-source' };
    for (const p of allSources().filter((q) => q.names)) {
        const text = readFileSync(join(ROOT, 'static', 'js', 'utils', `${files[p.type]}.js`), 'utf8');
        for (const t of p.names) {
            assert.ok(new RegExp(`getType\\(\\)\\s*[!=]==\\s*'${t}'|_PANEL = '${t}'`).test(text), `${p.type} names ${t}, and ${files[p.type]}.js never resolves a panel of that type`);
        }
    }
});
