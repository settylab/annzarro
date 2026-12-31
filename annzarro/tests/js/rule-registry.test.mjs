/**
 * The rule registry (static/js/panels/schema/rules.js) and what ties it to the descriptors and the page's methods
 * (design-0100-one-source.md 5 and 9): check 3 `key-plots-classed` and check 4 `rule-coverage`, and the inspect record.
 * Each failure text says what to do.
 *
 * Run:  node --test annzarro/tests/js/rule-registry.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ROOT, quiet } from './panel-schema-lib.mjs';

const { DESCRIPTORS, TYPES } = await quiet('panels/schema/index.js');
const { DATA_REF_KEYS, TYPE_ATTRIBUTES } = await quiet('panels/schema/vocabulary.js');
const { documentGrammar } = await quiet('panels/schema/document.js');
const { RULES, RULE_IDS, DATA, OUTPUT_KINDS, wordsOf, methodRuleId, out } = await quiet('panels/schema/rules.js');
const { walkSpecs, ruleIdsOf, plotsProblem, nestedProblems, classOf } = await quiet('panels/schema/plots.js');
const { FAMILIES, FAMILY_LINKS, definitionOf } = await quiet('utils/definitions.js');
const { INSPECT_RECORD } = await quiet('panels/schema/inspect-record.js');
const { PANEL_STATES } = await quiet('utils/headless-ready.js');
const { drawnFacts } = await quiet('app/headless-inspect.js');
const { subsetRecord } = await quiet('utils/subset-record.js');

/** The shipped specs with their names: every key of every descriptor, the data reference keys and the document grammar. */
function allSpecs() {
    const rows = [];
    for (const t of TYPES) for (const [k, s] of Object.entries(DESCRIPTORS[t].keys)) for (const [path, spec] of walkSpecs(s, `${t}.${k}`)) rows.push([path, spec]);
    for (const [k, s] of Object.entries(DATA_REF_KEYS)) rows.push([`dataRef.${k}`, s]);
    for (const [name, root] of Object.entries(documentGrammar)) if (root && root.kind) for (const [path, spec] of walkSpecs(root, `document.${name}`)) rows.push([path, spec]);
    return rows;
}

/** Whether `<path>#<symbol>` names a file of the repository that defines the symbol. */
function resolves(code) {
    const [path, symbol] = code.split('#');
    const file = join(ROOT, path);
    if (!symbol || !existsSync(file)) return false;
    const text = readFileSync(file, 'utf8');
    // a definition at the top of the file (column 0, or exported): a local variable of some function is no symbol of the file
    return new RegExp(`^(?:export\\s+(?:default\\s+)?)?(?:async\\s+)?(?:function\\*?\\s+|const\\s+|let\\s+|class\\s+|def\\s+)${symbol}\\b|^${symbol}\\s*=`, 'm').test(text);
}

// ---- check 3: key-plots-classed

test('every top-level key of every panel descriptor says what it does to a plot (check 3, key-plots-classed)', () => {
    const problems = [];
    for (const t of TYPES) for (const [k, s] of Object.entries(DESCRIPTORS[t].keys)) {
        const p = plotsProblem(`${t}.${k}`, s);
        if (p) problems.push(`${p} (static/js/panels/schema/${t}.js)`);
    }
    assert.deepEqual(problems, []);
});

test('the failure text of check 3 says what to write', () => {
    assert.equal(plotsProblem('cell-plot.newKey', { kind: 'boolean', doc: 'x', label: 'New' }),
        "cell-plot.newKey: say what it does to the plot: `plots: 'data'` with `rule`, `'look'`, or `'none'` with `why`");
    assert.match(plotsProblem('cell-plot.k', { kind: 'boolean', doc: 'x', plots: 'none' }), /needs `why`/);
    assert.match(plotsProblem('cell-plot.k', { kind: 'number', doc: 'x', plots: 'data' }), /needs `rule`/);
    assert.match(plotsProblem('cell-plot.k', { kind: 'number', doc: 'x', plots: 'sometimes' }), /use 'data', 'look' or 'none'/);
    assert.equal(plotsProblem('cell-plot.k', { kind: 'number', doc: 'x', plots: 'data', rule: 'color.domain' }), null);
    assert.equal(plotsProblem('cell-plot.k', { kind: 'dataRef', doc: 'x' }), null, 'a reference needs nothing');
    assert.equal(plotsProblem('cell-plot.k', { kind: 'string', doc: 'x', transient: true }), null, 'a transient key is none by itself');
});

test('a key classed by its kind needs nothing, and says nothing against it', () => {
    for (const t of TYPES) for (const [k, s] of Object.entries(DESCRIPTORS[t].keys)) {
        if (['dataRef', 'panelRef', 'factor'].includes(s.kind)) assert.equal(classOf(s), 'data', `${t}.${k}`);
        if (s.transient || s.owner === 'user') assert.equal(classOf(s), 'none', `${t}.${k}`);
    }
});

// ---- check 4: rule-coverage

test('every id of every family has a rule (check 4, rule-coverage)', () => {
    const problems = [];
    for (const [family, ids] of Object.entries(FAMILIES)) {
        for (const id of ids()) if (!RULES[methodRuleId(family, id)]) problems.push(`${family}.${id} is offered and has no rule \`${methodRuleId(family, id)}\` (static/js/panels/schema/rules.js)`);
    }
    assert.deepEqual(problems, []);
});

test('every family has a prefix and a server list, or says why it has none', () => {
    assert.deepEqual(Object.keys(FAMILY_LINKS).sort(), Object.keys(FAMILIES).sort(), 'FAMILY_LINKS names the families of FAMILIES, no more and no fewer');
    const prefixes = Object.values(FAMILY_LINKS).map((l) => l.prefix);
    assert.equal(new Set(prefixes).size, prefixes.length, 'a prefix belongs to one family');
    for (const [family, l] of Object.entries(FAMILY_LINKS)) {
        if (l.python === null) assert.ok(l.why, `${family}: no server list, so say why`);
        else assert.match(l.python, /^[a-z_.]+:[A-Z_]+$/, `${family}.python is '<module>:<NAME>'`);
    }
});

test('every rule of a method belongs to an id its family offers, and every rule is named by a family, a key or an aspect', () => {
    const named = new Set();
    for (const [, s] of allSpecs()) for (const id of ruleIdsOf(s)) named.add(id);
    for (const t of TYPES) for (const list of Object.values(DESCRIPTORS[t].aspects || {})) for (const e of list) if (typeof e === 'string') named.add(e);
    const problems = [];
    for (const id of RULE_IDS) {
        const r = RULES[id];
        if (r.family) {
            const [family, mid] = r.family;
            if (!FAMILIES[family] || !FAMILIES[family]().includes(mid)) problems.push(`${id} is a rule of ${family}.${mid}, which the page does not offer: remove it (static/js/panels/schema/rules.js)`);
            if (id !== methodRuleId(family, mid)) problems.push(`${id} should be called ${methodRuleId(family, mid)}`);
        } else if (!named.has(id)) problems.push(`${id} is named by no family and no key: name it with \`rule\` on a key of a descriptor, or remove it (static/js/panels/schema/rules.js)`);
    }
    assert.deepEqual(problems, []);
});

test('every rule a key or an aspect names is in the registry, and every `param` is one of its parameters', () => {
    const problems = [];
    for (const [path, s] of allSpecs()) {
        for (const id of ruleIdsOf(s)) {
            if (!RULES[id]) { problems.push(`${path} names the rule \`${id}\`, which rules.js does not have`); continue; }
            if (s.param !== undefined && !(s.param in RULES[id].params)) problems.push(`${path} is the parameter \`${s.param}\` of ${id}, which has ${Object.keys(RULES[id].params).join(', ')}`);
        }
        if (s.param !== undefined && s.rule === undefined) problems.push(`${path} has \`param\` and no \`rule\``);
    }
    for (const t of TYPES) for (const [aspect, list] of Object.entries(DESCRIPTORS[t].aspects || {})) for (const e of list) {
        if (typeof e === 'string' ? !RULES[e] : !FAMILIES[e.family]) problems.push(`${t}.aspects.${aspect} names ${JSON.stringify(e)}, which does not exist`);
    }
    assert.deepEqual(problems, []);
});

test('a key with a `family` takes only ids of that family, each with a rule', () => {
    const problems = [];
    for (const [path, s] of allSpecs()) {
        if (!s.family) continue;
        if (s.kind !== 'enum') { problems.push(`${path}: \`family\` belongs to an enumeration of a method family, not a ${s.kind}; classify it with \`plots\` and \`rule\`/\`param\``); continue; }
        if (!FAMILIES[s.family]) { problems.push(`${path}: \`${s.family}\` is no family`); continue; }
        const offered = FAMILIES[s.family]();
        for (const v of s.values || []) {
            if (!offered.includes(v)) problems.push(`${path}: the page does not offer ${s.family}.${v}`);
            else if (!RULES[methodRuleId(s.family, v)]) problems.push(`${s.family}.${v} is offered by ${path} and has no rule \`${methodRuleId(s.family, v)}\` (static/js/panels/schema/rules.js)`);
        }
    }
    assert.deepEqual(problems, []);
});

test('every parameter the data decides has an output of the same name', () => {
    const problems = [];
    for (const [id, r] of Object.entries(RULES)) {
        for (const [name, v] of Object.entries(r.params)) if (v === DATA && !r.outputs[name]) problems.push(`${id}: the parameter \`${name}\` is decided by the data and has no output \`${name}\` (static/js/panels/schema/rules.js)`);
    }
    assert.deepEqual(problems, []);
});

test('every `code` of a rule is a file and a symbol the repository has', () => {
    const problems = [];
    for (const [id, r] of Object.entries(RULES)) if (r.code && !resolves(r.code)) problems.push(`${id}: code \`${r.code}\` does not resolve: update it where the function moved (static/js/panels/schema/rules.js)`);
    assert.deepEqual(problems, []);
});

test('the form of a rule: a version, words or math, one of reference and pseudocode, outputs of known kinds', () => {
    for (const [id, r] of Object.entries(RULES)) {
        assert.ok(Number.isInteger(r.version) && r.version >= 1, `${id}.version`);
        assert.ok(r.family || r.math, `${id}: a rule that is no menu method states its math`);
        assert.ok(!r.reference !== !r.pseudocode, `${id}: exactly one of reference and pseudocode`);
        for (const [name, o] of Object.entries(r.outputs)) {
            assert.match(o.kind, OUTPUT_KINDS, `${id}.${name}`);
            assert.ok(['server', 'page'].includes(o.by), `${id}.${name}.by`);
            assert.equal(o.by === 'page', Array.isArray(o.at), `${id}.${name}: a page output says what of the window it came from, a server output does not`);
        }
        if (r.family) {
            const w = wordsOf(id);
            const d = definitionOf(...r.family);
            assert.deepEqual(w, { short: d.short, formula: d.formula, notes: d.notes }, `${id}: its words are the page's own`);
        } else assert.equal(wordsOf(id), null);
    }
    assert.throws(() => out('int128'), /no output kind/);
    assert.throws(() => out('float64', { by: 'page' }), /says in `at`/);
});

test('a type that has rules says which, per part of the plot', () => {
    for (const t of TYPES) assert.ok(DESCRIPTORS[t].aspects && typeof DESCRIPTORS[t].aspects === 'object', `${t}.aspects`);
    assert.ok(TYPE_ATTRIBUTES.includes('aspects'));
});

// ---- the inspect record

test('the inspect record lists the end states of a tile as the page decides them', () => {
    assert.deepEqual([...INSPECT_RECORD.states], [...PANEL_STATES]);
});

test('the keys of the drawn and subset facts are what the page makes', () => {
    const gd = { _fullLayout: { xaxis: { range: [0, 1] }, yaxis: { range: [0, 1] } }, data: [{ type: 'scatter', x: [1], marker: { color: [1, 2] } }], _fullData: [] };
    assert.deepEqual(Object.keys(drawnFacts(gd)).sort(), Object.keys(INSPECT_RECORD.facts.drawn.keys).sort());
    assert.deepEqual(Object.keys(subsetRecord({ n: 5 }, { subset: { n: 5 }, n: 5, n_total: 9 })).sort(), Object.keys(INSPECT_RECORD.facts.subset.keys).sort());
});

test('every key of the record has a sentence', () => {
    for (const [k, v] of Object.entries(INSPECT_RECORD.tile)) assert.ok(typeof v === 'string' && v.length > 8, `tile.${k}`);
    for (const [name, f] of Object.entries(INSPECT_RECORD.facts)) {
        assert.ok(f.doc, `${name}.doc`);
        for (const [k, v] of Object.entries(f.keys)) assert.ok(typeof v === 'string' && v.length > 8, `${name}.${k}`);
    }
    for (const k of INSPECT_RECORD.view) assert.ok(k in INSPECT_RECORD.tile, `the view upload keeps ${k}, which a tile record has`);
});

// ---- review of lane D (R2): F1 to F11

test('F8: a key inside a compound data key says what it does (check 3, nested keys)', () => {
    const problems = [];
    for (const t of TYPES) for (const [k, s] of Object.entries(DESCRIPTORS[t].keys)) problems.push(...nestedProblems(`${t}.${k}`, s).map((p) => `${t}: ${p}`));
    assert.deepEqual(problems, []);
    const probe = { kind: 'object', doc: 'x', plots: 'data', keys: { trim: { kind: 'number', doc: 'x' }, stat: { kind: 'enum', doc: 'x', values: ['mean'], family: 'group' } } };
    assert.equal(nestedProblems('cell-count.measure', probe).length, 1, 'a nested scalar with no class is named');
    assert.match(nestedProblems('cell-count.measure', probe)[0], /trim: .*says what it does/);
    assert.deepEqual(nestedProblems('cell-count.measure', { ...probe, rule: 'stat.mean', param: 'clip' }), [], 'a whole object that is one parameter of a rule needs no more');
});

test('F10: every parameter that is a key path is a key some descriptor or the document has', () => {
    const paths = allSpecs().map(([p]) => p.replace(/\[\]/g, '').split('.'));
    const has = (want) => paths.some((p) => p.length >= want.length && want.every((w, i) => p[p.length - want.length + i] === w));
    const problems = [];
    for (const [id, r] of Object.entries(RULES)) for (const [name, v] of Object.entries(r.params)) {
        if (v !== DATA && !has(v.split('.'))) problems.push(`${id}: the parameter \`${name}\` is the key \`${v}\`, which no descriptor has (static/js/panels/schema/rules.js)`);
    }
    assert.deepEqual(problems, []);
    assert.equal(resolves('static/js/utils/count-plot-model.js#cat'), false, 'a local variable is no symbol of the file');
    assert.equal(resolves('static/js/utils/count-plot-model.js#axisOrder'), true);
});

test('F6: every family is named by a key or an aspect, not only by its rules', () => {
    const named = new Set();
    for (const [, s] of allSpecs()) for (const f of [].concat(s.family || [])) named.add(f);
    for (const [, s] of allSpecs()) for (const id of ruleIdsOf(s)) if (RULES[id] && RULES[id].family) named.add(RULES[id].family[0]);
    for (const t of TYPES) for (const list of Object.values(DESCRIPTORS[t].aspects || {})) for (const e of list) if (typeof e !== 'string') named.add(e.family);
    assert.deepEqual(Object.keys(FAMILIES).filter((f) => !named.has(f)), [], 'a family no key and no aspect reaches: name it with `family`, a `rule` or an aspect entry');
});

test('F1: bin.manual has open end bins and no outside; bin.log says what the zero bin takes', () => {
    const m = RULES['bin.manual'];
    assert.equal(m.params.outside, undefined);
    assert.equal(m.outputs.outside, undefined);
    assert.match(m.math, /\(-inf, t0\).*\+inf\)/);
    assert.match(RULES['bin.log'].math, /at or below 0/);
});

test('F2 to F5: the keys the review classed again', () => {
    const k = (t, key) => DESCRIPTORS[t].keys[key];
    assert.equal(classOf(k('cell-count', 'color')), 'data');
    assert.deepEqual(ruleIdsOf(k('cell-count', 'color').keys.min), ['count.range']);
    assert.equal(k('cell-count', 'color').keys.palette.plots, 'look');
    assert.equal(classOf(k('cell-count', 'arrangement')), 'data');
    assert.equal(classOf(k('cell-grouping', 'order')), 'data');
    assert.deepEqual(ruleIdsOf(k('cell-grouping', 'order')), ['order.levels']);
    assert.deepEqual(ruleIdsOf(k('cell-grouping', 'detect_above')).sort(), ['stat.fraction_of_cells', 'stat.mean_expressing']);
    for (const t of ['cell-table', 'gene-table']) for (const key of ['responsive', 'fixedHeader']) assert.equal(classOf(k(t, key)), 'none', `${t}.${key}`);
    for (const key of ['down_weight', 'input']) assert.ok(ruleIdsOf(k('gene-signature', key)).every((id) => id.startsWith('score.')), `gene-signature.${key} is a parameter of the score rules`);
    assert.ok(RULES['count.none'].pseudocode && !RULES['count.none'].reference, 'count.none: the colour is constant, no number');
    assert.match(RULES['count.none'].pseudocode, /constant/);
});

test('F7: the bins bound of a Cell Count input says the mode and axis limit applies', () => {
    const bins = DESCRIPTORS['cell-count'].keys.x.keys.binning.keys.bins;
    assert.match(bins.doc, /modeLimits/);
    assert.equal(DESCRIPTORS['cell-grouping'].keys.partitionings.items.keys.binning.keys.bins.max, 1000);
});

test('F9: the Cell Count statistic and shares are tied to their rules, with the parameters they read', () => {
    const cc = DESCRIPTORS['cell-count'].keys;
    assert.deepEqual(ruleIdsOf(cc.measure.keys.stat), ['count.stat', 'count.fraction_of_total', 'count.zscore']);
    assert.equal(cc.measure.keys.stat.param, 'stat');
    assert.equal(cc.measure.keys.above.param, 'threshold');
    assert.ok('stat' in RULES['count.stat'].params && 'threshold' in RULES['count.stat'].params);
    assert.equal(cc.value.keys.of.param, 'base');
    for (const id of RULE_IDS.filter((i) => i.startsWith('count.share:'))) assert.ok('base' in RULES[id].params, id);
    assert.ok(ruleIdsOf(cc.value.keys.kind).includes('count.top_level'));
});

test('F11: row.fraction_of_cells names both rules it is made of', () => {
    assert.match(RULES['row.fraction_of_cells'].math, /stat\.fraction_of_cells/);
    assert.match(RULES['row.fraction_of_cells'].math, /score\.fraction_of_genes/);
});

test('N1 to N6: family only on enumerations; factor and binning keys walked; count.range; manual zero_bin; down_weight', () => {
    const q = { kind: 'object', doc: 'x', plots: 'data', keys: { trim: { kind: 'number', doc: 'x' } } };
    assert.equal(nestedProblems('cell-count.x', { kind: 'factor', doc: 'x', keys: { binning: q } }).length, 1, 'a factor is walked, and so is the binning inside it');
    const cc = DESCRIPTORS['cell-count'].keys;
    assert.ok(!cc.x.keys.binning.family, 'the binning object has no family');
    assert.deepEqual(ruleIdsOf(cc.x.keys.binning.keys.bins), ['bin.equal_width', 'bin.equal_count', 'bin.log']);
    const stat = DESCRIPTORS['cell-gene'].keys.color.keys;
    assert.equal(stat.layer.family, undefined);
    assert.equal(stat.layer.param, 'layer');
    assert.equal(stat.detect_above.param, 'detect_above');
    assert.equal(RULES['count.range'].code, 'static/js/panels/cell-count/colour.js#scaleKeys');
    assert.match(RULES['count.range'].math, /zmid/);
    assert.ok(RULES['bin.manual'].params.zero_bin && /len\(t\) \+ 2/.test(RULES['bin.manual'].math));
    assert.deepEqual(RULE_IDS.filter((i) => i.startsWith('score.') && 'down_weight' in RULES[i].params), ['score.zscore_mean', 'score.mean']);
});

test('R4: a nested scalar says what it does as a top-level key does; stat.count reads no layer and no gene', () => {
    const nest = (c) => ({ kind: 'object', doc: 'x', plots: 'data', keys: { winsor: { kind: 'number', doc: 'x', ...c } } });
    assert.equal(nestedProblems('cell-count.measure', nest({ plots: 'data' })).length, 1, "plots 'data' with no rule is refused");
    assert.equal(nestedProblems('cell-count.measure', nest({ plots: 'none' })).length, 1, "plots 'none' with no why is refused");
    assert.deepEqual(nestedProblems('cell-count.measure', nest({ plots: 'none', why: 'x' })), []);
    assert.deepEqual(nestedProblems('cell-count.measure', nest({ plots: 'data', rule: 'stat.mean', param: 'layer' })), []);
    assert.deepEqual(Object.keys(RULES['stat.count'].params), []);
    assert.ok(!ruleIdsOf(DESCRIPTORS['cell-gene'].keys.color.keys.layer).includes('stat.count'));
    assert.ok(DESCRIPTORS['cell-count'].aspects.color.includes('count.range'));
});
