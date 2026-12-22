/**
 * The panel schema (static/js/panels/panel-schema.json): generated from the descriptors, the Plot Options registry and the
 * normalisers' constants, and kept honest by these tests.
 *
 * Run:  node --test annzarro/tests/js/panel-schema.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ROOT, quiet, readSchema, descriptors, corpus, corpusFiles, panelsOf, undeclared, undeclaredInConfig } from './panel-schema-lib.mjs';

const { render, renderFacts, SCHEMA_PATH, FACTS_PATH } = await import(new URL(`file://${join(ROOT, 'scripts', 'gen-panel-schema.mjs')}`).href);
const { KINDS, kindsUsed } = await quiet('panels/schema/vocabulary.js');
const { settingsOf } = await quiet('panels/schema/settings.js');
const { documentGrammar } = await quiet('panels/schema/document.js');
const { fieldsOf } = await quiet('panels/plot-utilities/options-schema.js');

const D = await descriptors();

test('the committed panel-schema.json is what the generator writes now (run: node scripts/gen-panel-schema.mjs)', async () => {
    const have = readFileSync(SCHEMA_PATH, 'utf8');
    const want = await render();
    assert.ok(have === want, 'panel-schema.json differs from the generator output: regenerate and commit it');
});

test('the committed page-facts.json is what the generator writes now (check 1, generated-current)', async () => {
    const have = readFileSync(FACTS_PATH, 'utf8');
    assert.ok(have === await renderFacts(), 'page-facts.json is stale: run `node scripts/gen-panel-schema.mjs`');
});

test('the generator is deterministic', async () => {
    assert.equal(await render(), await render());
    assert.equal(await renderFacts(), await renderFacts());
});

test('every panel type of panel-types.json has a descriptor and an entry in the schema', () => {
    const schema = readSchema();
    const types = JSON.parse(readFileSync(join(ROOT, 'static', 'js', 'panels', 'panel-types.json'), 'utf8')).filter((t) => !t.reserved).map((t) => t.type);
    assert.deepEqual(Object.keys(schema.panelTypes), types);
    for (const t of types) assert.equal(D[t].type, t);
});

test('the descriptors use the nine kinds and every spec carries a sentence', () => {
    const used = new Set();
    for (const d of Object.values(D)) for (const k of kindsUsed(d)) used.add(k);
    for (const k of used) assert.ok(KINDS.includes(k), `unknown kind ${k}`);
    const bare = [];
    const walk = (s, path) => {
        if (!s || typeof s !== 'object') return;
        if (typeof s.doc !== 'string' || s.doc.trim().length < 1) bare.push(path);
        if (s.items) walk(s.items, `${path}[]`);
        if (s.keys) for (const [k, v] of Object.entries(s.keys)) walk(v, `${path}.${k}`);
    };
    for (const d of Object.values(D)) for (const [k, s] of Object.entries(d.keys)) walk(s, `${d.type}.${k}`);
    for (const [name, s] of Object.entries(documentGrammar)) if (name !== 'limits') walk(s, `document.${name}`);
    assert.deepEqual(bare, []);
    // all nine kinds are in use somewhere (the vocabulary is exactly what the panels need)
    for (const k of KINDS) assert.ok(used.has(k) || k === 'enum' || k === 'string', `kind ${k} is used by no descriptor`);
});

/** Check 2: every key an author writes (top level of a panel, of the view and its constants, of the set) has a label of at most four words. */
function unlabelled(grammar = documentGrammar) {
    const out = [];
    const need = (specs, where, file) => {
        for (const [k, s] of Object.entries(specs)) {
            if (s.transient) continue;
            if (typeof s.label !== 'string' || !s.label.trim()) out.push(`${where}.${k} has no label (${file})`);
            else if (s.label.trim().split(/\s+/).length > 4) out.push(`${where}.${k} has a label of more than four words: "${s.label}" (${file})`);
        }
    };
    for (const d of Object.values(D)) need(d.keys, d.type, `static/js/panels/schema/${d.type}.js`);
    need(grammar.view.keys, 'view', 'static/js/panels/schema/document.js');
    need(grammar.view.keys.constants.keys, 'view.constants', 'static/js/panels/schema/document.js');
    need(grammar.envelope.keys, 'set', 'static/js/panels/schema/document.js');
    return out;
}

test('every key an author writes has a label (check 2)', () => {
    assert.deepEqual(unlabelled(), []);
});

test('check 2 names a key without a label, and says where to put it', () => {
    const d = D['cell-count'];
    const had = d.keys.adjust;
    d.keys.adjust = { ...had, label: undefined };
    try { assert.deepEqual(unlabelled(), ['cell-count.adjust has no label (static/js/panels/schema/cell-count.js)']); } finally { d.keys.adjust = had; }
});

test('check 2 covers the constants of the view, whose labels the card reads', () => {
    const c = documentGrammar.view.keys.constants;
    const without = { ...documentGrammar, view: { ...documentGrammar.view, keys: { ...documentGrammar.view.keys,
        constants: { ...c, keys: { ...c.keys, taxonomyId: { ...c.keys.taxonomyId, label: undefined } } } } } };
    assert.deepEqual(unlabelled(without), ['view.constants.taxonomyId has no label (static/js/panels/schema/document.js)']);
});

test('a descriptor never declares a key the Plot Options registry already writes', () => {
    for (const d of Object.values(D)) {
        if (!d.look) continue;
        const paths = new Set(fieldsOf(d.look).flatMap((f) => [f.path, f.unlinkedPath].filter(Boolean)));
        const both = Object.keys(d.keys).filter((k) => paths.has(k));
        assert.deepEqual(both, [], `${d.type}: declared in the descriptor and in fieldsOf('${d.look}')`);
    }
});

test('enum values are lists of distinct values, defaults are inside them, numbers inside their range', () => {
    const bad = [];
    const walk = (s, path) => {
        if (!s || typeof s !== 'object') return;
        if (s.kind === 'enum') {
            if (!Array.isArray(s.values) || !s.values.length) bad.push(`${path}: no values`);
            else if (new Set(s.values).size !== s.values.length) bad.push(`${path}: duplicate values`);
        }
        if ('default' in s && s.kind === 'enum') {
            const dv = typeof s.default === 'function' ? s.default() : s.default;
            if (dv !== null && dv !== undefined && !s.values.includes(dv)) bad.push(`${path}: default ${dv} is not allowed`);
        }
        if ('default' in s && s.kind === 'number') {
            const dv = typeof s.default === 'function' ? s.default() : s.default;
            if (typeof dv === 'number' && ((s.min !== undefined && dv < s.min) || (s.max !== undefined && dv > s.max))) bad.push(`${path}: default ${dv} out of range`);
        }
        if (s.items) walk(s.items, `${path}[]`);
        if (s.keys) for (const [k, v] of Object.entries(s.keys)) walk(v, `${path}.${k}`);
    };
    for (const d of Object.values(D)) for (const [k, s] of Object.entries(d.keys)) walk(s, `${d.type}.${k}`);
    assert.deepEqual(bad, []);
});

/** What the four panels' `_settings` literals held before they were built from descriptors (the 0.9.1 values, at Node's Config defaults). */
const OLD_LITERALS = {
    'cell-plot': {
        color: { type: 'none', key: '', column: '', auto: true }, pointSize: 5, pointOpacity: 1, autoPointSize: true, autoPointOpacity: true, colorScale: 'Portland',
        categoryPalette: 'uns', colorMin: null, colorMax: null, colorReversed: false, hoverInfo: [{ type: 'obs', key: '_index' }], subsettedCells: null,
        hideNonSubset: false, showGrid: true, flipX: false, flipY: false, drawMode: 'auto', lockColorRange: false, highlightFocusedCell: true,
        exportWidth: 1200, exportHeight: 800
    },
    'gene-plot': {
        color: { type: 'none', key: '', column: '', auto: true }, pointSize: 5, pointOpacity: 1, autoPointSize: true, autoPointOpacity: true, colorScale: 'Portland',
        categoryPalette: 'uns', colorMin: null, colorMax: null, colorReversed: false, hoverInfo: [{ type: 'var', key: '_index' }], subsettedGenes: null,
        hideNonSubset: false, showGrid: true, flipX: false, flipY: false, lockColorRange: false, highlightFocusedGene: true, exportWidth: 1200, exportHeight: 800
    },
    'cell-table': {
        columns: [], searchBuilderEnabled: true, responsive: false, fixedHeader: true, searchBuilderConfig: { criteria: [] }, searchText: '', searchRegex: false,
        searchSmart: true, searchCaseInsensitive: true, currentEntries: [], filteredCells: null
    },
    'gene-table': {
        columns: [], searchBuilderEnabled: true, responsive: false, fixedHeader: true, searchBuilderConfig: { criteria: [] }, searchText: '', searchRegex: false,
        searchSmart: true, searchCaseInsensitive: true, currentEntries: [], filteredGenes: null, scoreOptions: null
    }
};

test('the Cell Plot, Gene Plot and the two tables start from their descriptors: the same settings as before', () => {
    for (const [type, want] of Object.entries(OLD_LITERALS)) assert.deepEqual(settingsOf(D[type]), want, type);
});

test('settingsOf returns a fresh object each time (nothing shared with the descriptor)', () => {
    const a = settingsOf(D['cell-plot']);
    a.hoverInfo.push({ type: 'obs', key: 'x' });
    a.color.type = 'obs';
    const b = settingsOf(D['cell-plot']);
    assert.deepEqual(b.hoverInfo, [{ type: 'obs', key: '_index' }]);
    assert.equal(b.color.type, 'none');
});

test('the corpus: 73 panel sets (5 of them the agents page stories) and 118 views of the docs hold no key the schema does not declare', () => {
    const docs = corpus();
    assert.equal(corpusFiles(), 191, 'the docs hold 73 panel set files (68 + the 5 stories) and 118 views');
    const schema = readSchema();
    const panels = panelsOf(docs);
    assert.ok(panels.length > 400);
    const bad = [];
    for (const p of panels) for (const path of undeclaredInConfig(schema, p.type, p.config)) bad.push(`${p.file} ${p.id} ${path}`);
    assert.deepEqual(bad, []);
});

test('the corpus: the view-level keys are declared too', () => {
    const schema = readSchema();
    const bad = [];
    for (const { file, doc } of corpus()) {
        if (!doc) continue;
        const view = doc.view || doc;
        for (const path of undeclared(schema.document.view, view)) bad.push(`${file} ${path}`);
        if (doc.view) for (const path of undeclared(schema.document.envelope, doc)) bad.push(`${file} ${path}`);
    }
    assert.deepEqual(bad, []);
});

test('a misspelt key is found', () => {
    const schema = readSchema();
    assert.deepEqual(undeclaredInConfig(schema, 'cell-plot', { id: 'cell-plot-a', colour: { type: 'obs', key: 'x' } }), ['/colour']);
    assert.deepEqual(undeclaredInConfig(schema, 'cell-plot', { id: 'cell-plot-a', color: { type: 'obs', key: 'x' }, fontSize: 14 }), []);
});

test('the limits are those of limits-defaults.json', () => {
    const schema = readSchema();
    const limits = JSON.parse(readFileSync(join(ROOT, 'static', 'js', 'limits-defaults.json'), 'utf8'));
    delete limits._comment;
    assert.deepEqual(schema.limits, limits);
});

test('description is declared in the document grammar, up to 2000 characters', () => {
    const schema = readSchema();
    assert.equal(schema.document.envelope.keys.description.maxLength, 2000);
    assert.equal(schema.document.limits.descriptionChars, 2000);
});

test('every panelRef in the generated schema names its types as one non-empty list, `panelTypes`, and nothing else (review M3)', () => {
    const refs = [];
    const walk = (s, path) => {
        if (!s || typeof s !== 'object') return;
        if (s.kind === 'panelRef') refs.push([path, s]);
        if (s.items) walk(s.items, `${path}[]`);
        if (s.keys) for (const [k, v] of Object.entries(s.keys)) walk(v, `${path}.${k}`);
    };
    const schema = readSchema();
    for (const [type, entry] of Object.entries(schema.panelTypes)) for (const [k, s] of Object.entries(entry.keys)) walk(s, `${type}.${k}`);
    assert.ok(refs.length >= 4, 'the walk found the panel references');
    for (const [path, s] of refs) {
        assert.ok(Array.isArray(s.panelTypes) && s.panelTypes.length > 0 && s.panelTypes.every((t) => typeof t === 'string' && t in schema.panelTypes), `${path}: panelTypes`);
        for (const old of ['panelType', 'alsoPanelTypes']) assert.ok(!(old in s), `${path}: ${old} is gone`);
    }
    const gene = refs.find(([p]) => p === 'gene-plot.tableFilter')[1];
    assert.deepEqual(gene.panelTypes, ['gene-table', 'gene-signature']);
});
