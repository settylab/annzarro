/**
 * The descriptors held to the five normalisers (Cell Count, Cell-Gene, Cell Grouping, Gene Signature, Gene Set): a value
 * generated from a descriptor passes its normaliser with no problem and keeps its meaning; a value outside the descriptor
 * is reported or dropped by every key the normaliser validates; every key a normaliser writes is declared.
 *
 * Most keys of the Cell-Gene and Cell Count plots, and a few of the others, are NOT validated by their normaliser (they are
 * read, and clamped, where they are drawn). Those are listed in PASSES_THROUGH, so a normaliser that starts validating one
 * shows up here, and `panel-sets check` (tier 1) is the stricter reader for them.
 *
 * Run:  node --test annzarro/tests/js/panel-schema-normalisers.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { quiet, descriptors, readSchema, lookTops } from './panel-schema-lib.mjs';
import { rng, validValue, invalidValue } from './panel-schema-values.mjs';

const D = await descriptors();
const schema = readSchema();
const { defaultOf } = await quiet('panels/schema/vocabulary.js');
const cc = await quiet('utils/count-plot-model.js');
const cg = await quiet('panels/cell-gene/sections.js');
const gr = await quiet('utils/cell-grouping.js');
const gs = await quiet('utils/gene-signature.js');
const st = await quiet('panels/gene-set-utilities/state.js');
const services = await quiet('panels/gene-set-utilities/services/index.js');
const registry = await quiet('panels/gene-set-utilities/registry.js');
services.registerAll({});
const adapters = registry.allAdapters();

/** Each normaliser as `config in -> {out, problems}`; problems are the fields (or sentences) it reports. */
const RUN = {
    'cell-count': (c) => { const r = cc.normalizeCountPlot(c); return { out: r.config, problems: r.problems.map((p) => p.field) }; },
    'cell-gene': (c) => { const r = cg.normalizeCellGene(c); return { out: r.config, problems: r.problems }; },
    'cell-grouping': (c) => { const r = gr.normalizeGrouping(c); return { out: r.recipe, problems: r.problems.map((p) => p.field) }; },
    'gene-signature': (c) => { const r = gs.normalizeRecipe(c); return { out: gs.storedRecipe(r.recipe), problems: r.notes }; },
    'gene-set': (c) => { const warned = []; const out = st.normalizeConfig(c, adapters, (m) => warned.push(m)); return { out, problems: warned }; }
};

/**
 * Keys whose generated value does not come back as it went in, and why (each is a fact about the normaliser, not a gap in the
 * test): the panel strips them before normalising, or the normaliser completes or drops a value at its default.
 */
const NOT_KEPT = {
    'cell-count': { sets: 'a set member is cleaned to the shape its source allows', value: 'kind count is the absence of `value`', height: 'a grammar string: "count", "share:<base>" or "stat:<statistic>"',
        color: 'min and max are dropped when they equal the automatic range' },
    'cell-gene': { sections: 'a row `gene` is dropped when a `source` is given', color: 'the layer X is filled in', size: 'the layer X is filled in', height: 'the layer X is filled in',
        valueRefOff: 'false is the absence', boxes: 'a value the page does not know is dropped' },
    'cell-grouping': { partitionings: 'a factor needs a real source shape, checked by the normaliser', visible: 'a visibility rule needs its own shape' },
    'gene-signature': { id: 'the panel strips id, title and controlsVisible before normalising', title: 'see id', controlsVisible: 'see id', down_weight: 'the default weighting is not written' },
    'gene-set': { id: 'the panel strips id, title and controlsVisible', title: 'see id', controlsVisible: 'see id', sections: 'every known section is filled in with its parameters', sectionOrder: 'every known section is appended',
        links: 'listOpen is filled in' }
};

/** Keys whose value outside the descriptor is neither reported nor dropped by the normaliser. */
const PASSES_THROUGH = {
    'cell-count': ['title', 'labels', 'reverse', 'sort', 'horizontal', 'log', 'ring', 'names', 'fade', 'adjust', 'scale', 'style', 'vennLabels', 'vennNames', 'vennArea', 'top', 'minSize', 'sortReverse', 'setOrder'],
    'cell-gene': ['title', 'colorScale', 'reverse', 'limits', 'center', 'printValues', 'printMedians', 'valueScale', 'valueRef', 'dotMin', 'dotMax', 'dotSizes', 'sortGroups', 'heightLimits'],
    'cell-grouping': ['id', 'title', 'controlsVisible', 'detect_above'],
    'gene-signature': ['seed'],
    'gene-set': []
};

/** `inner` is inside `outer`: every leaf of `inner` is in `outer` at the same place (the normaliser may add more). */
function within(inner, outer) {
    if (inner === null || typeof inner !== 'object') return inner === outer;
    if (outer === null || typeof outer !== 'object') return false;
    if (Array.isArray(inner)) return Array.isArray(outer) && inner.length <= outer.length && inner.every((v, i) => within(v, outer[i]));
    return Object.entries(inner).every(([k, v]) => within(v, outer[k]));
}

for (const type of Object.keys(RUN)) {
    const d = D[type];
    const authored = Object.entries(d.keys).filter(([, s]) => !s.transient);

    test(`${type}: a value generated from each key of the descriptor passes the normaliser and keeps its meaning`, () => {
        const bad = [];
        for (const [key, spec] of authored) {
            if (NOT_KEPT[type][key]) continue;
            const value = validValue(spec, rng(7));
            const { out, problems } = RUN[type]({ [key]: value });
            const atDefault = 'default' in spec && JSON.stringify(defaultOf(spec)) === JSON.stringify(value);
            if (!within(value, out[key]) && !(atDefault && out[key] === undefined)) bad.push(`${key}: ${JSON.stringify(value)} became ${JSON.stringify(out[key])}`);
            if (problems.length) bad.push(`${key}: reported ${JSON.stringify(problems)}`);
        }
        assert.deepEqual(bad, []);
    });

    test(`${type}: a value outside the descriptor is reported or dropped, except by the keys the normaliser does not read`, () => {
        const missed = [];
        for (const [key, spec] of authored) {
            const bad = invalidValue(spec);
            if (bad === undefined) continue;
            const { out, problems } = RUN[type]({ [key]: bad });
            if (JSON.stringify(out[key]) === JSON.stringify(bad) && !problems.length) missed.push(key);
        }
        assert.deepEqual(missed.sort(), [...PASSES_THROUGH[type]].sort());
    });

    test(`${type}: every key the normaliser writes is declared`, () => {
        const known = new Set([...Object.keys(d.keys), ...Object.keys(schema.commonKeys), ...lookTops(schema.panelTypes[type])]);
        const all = {};
        const written = new Set();
        for (const [key, spec] of authored) {
            const value = validValue(spec, rng(11));
            all[key] = value;
            for (const k of Object.keys(RUN[type]({ [key]: value }).out)) written.add(k);
        }
        for (const k of Object.keys(RUN[type]({}).out)) written.add(k);
        for (const k of Object.keys(RUN[type](all).out)) written.add(k);
        assert.deepEqual([...written].filter((k) => !known.has(k)), []);
    });
}

test('the five normalised types are the five the design names', () => {
    assert.deepEqual(Object.keys(RUN), ['cell-count', 'cell-gene', 'cell-grouping', 'gene-signature', 'gene-set']);
});
