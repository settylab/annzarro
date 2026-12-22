/**
 * The rule registry's key-named parameters and the descriptors' `rule` / `param` attributes name each other (both directions), and the
 * `follows` attribute of the Cell Gene section rows is tied to the page's row rules (cell-gene-model.js ROW_RULE).
 * A key path in a parameter (`color.min`) matches a descriptor key whose path ends with it (`cell-count.color.min`).
 *
 * Run:  node --test annzarro/tests/js/rule-params-descriptors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { quiet } from './panel-schema-lib.mjs';

const { DESCRIPTORS, TYPES } = await quiet('panels/schema/index.js');
const { DATA_REF_KEYS } = await quiet('panels/schema/vocabulary.js');
const { documentGrammar } = await quiet('panels/schema/document.js');
const { RULES, DATA } = await quiet('panels/schema/rules.js');
const { walkSpecs, ruleIdsOf } = await quiet('panels/schema/plots.js');
const { ROW_RULE } = await quiet('utils/cell-gene-model.js');
const { normalizeCellGene, addSection, setSectionRows, planFeatures } = await quiet('panels/cell-gene/sections.js');

/** [path segments, spec] for every key of every descriptor, the data reference keys and the document grammar (as rule-registry.test.mjs). */
function allSpecs() {
    const rows = [];
    for (const t of TYPES) for (const [k, s] of Object.entries(DESCRIPTORS[t].keys)) for (const [path, spec] of walkSpecs(s, `${t}.${k}`)) rows.push([path.replace(/\[\]/g, '').split('.'), spec]);
    for (const [k, s] of Object.entries(DATA_REF_KEYS)) rows.push([['dataRef', k], s]);
    for (const [name, root] of Object.entries(documentGrammar)) if (root && root.kind) for (const [path, spec] of walkSpecs(root, `document.${name}`)) rows.push([path.replace(/\[\]/g, '').split('.'), spec]);
    return rows;
}
const endsWith = (path, want) => path.length >= want.length && want.every((w, i) => path[path.length - want.length + i] === w);
const SPECS = allSpecs();

const contains = (path, want) => path.some((_, i) => want.every((w, j) => path[i + j] === w));

/**
 * Exclusions, each asserted below to be what it says:
 *  - subset.rank.*: the params are the parts of the whole object `subset`, which names the rule with no param;
 *  - point.auto_size.size, point.auto_opacity.opacity: pointSize and pointOpacity are `look` keys that follow a switch (`followsSwitch`),
 *    and the switch key names the rule;
 *  - groups.build.partitionings: Cell Grouping's `partitionings` is a list of factors, classed as data by its kind, and names no rule
 *    (a gap in the descriptor, listed here so it is not hidden).
 *  - count.range.mode, .view, .kind, .stat: the colour range reads these as context. The plot-spec builder fills any parameter of a rule that no
 *    key names from the configuration at the key path the registry gives (`annzarro/agent/plotspec/elements.py` `_context`), so the keys stay
 *    as they are (`view` is a look key, `value.kind` a selector with no param); a Python test holds the filled step.
 * The params of sets.regions name the whole list `sets`, whose nested keys each name the rule with param `sets`: matched anywhere in the path.
 */
const WHOLE_OBJECT = new Set(['subset.rank']);
const SWITCHED = { 'point.auto_size.size': 'autoPointSize', 'point.auto_opacity.opacity': 'autoPointOpacity' };
const UNNAMED = new Set(['groups.build.partitionings', 'count.range.mode', 'count.range.view', 'count.range.kind', 'count.range.stat']);

test('every key-named rule parameter is named by a descriptor key that names the rule and the parameter', () => {
    const problems = [];
    for (const [id, r] of Object.entries(RULES)) for (const [name, v] of Object.entries(r.params)) {
        if (v === DATA) continue;
        const want = v.split('.'), at = `${id}.${name}`;
        if (UNNAMED.has(at)) continue;
        if (WHOLE_OBJECT.has(id)) { assert.ok(SPECS.some(([p, s]) => p[0] === 'document' && p[p.length - 1] === 'subset' && ruleIdsOf(s).includes(id) && s.param === undefined), `${id} is named by the whole object`); continue; }
        if (SWITCHED[at]) {
            assert.ok(SPECS.some(([p, s]) => endsWith(p, want) && s.followsSwitch === SWITCHED[at]), `${at}: ${v} follows ${SWITCHED[at]}`);
            assert.ok(SPECS.some(([p, s]) => endsWith(p, [SWITCHED[at]]) && ruleIdsOf(s).includes(id)), `${at}: ${SWITCHED[at]} names ${id}`);
            continue;
        }
        if (!SPECS.some(([p, s]) => contains(p, want) && ruleIdsOf(s).includes(id) && s.param === name)) problems.push(`${at} is the key \`${v}\`, but no descriptor key at that path names rule ${id} with param ${name}`);
    }
    assert.deepEqual(problems, []);
});

test('every descriptor key that names a rule with a param is the key that rule\'s param names', () => {
    const problems = [];
    for (const [p, s] of SPECS) {
        if (s.rule === undefined || s.param === undefined) continue;
        for (const id of ruleIdsOf(s)) {
            const v = RULES[id] && RULES[id].params[s.param];
            if (v === undefined) problems.push(`${p.join('.')}: ${id} has no param ${s.param}`);
            else if (v !== DATA && !contains(p, v.split('.'))) problems.push(`${p.join('.')}: ${id}.${s.param} names \`${v}\`, not this key`);
        }
    }
    assert.deepEqual(problems, []);
});

test('the colour range keys of both plots name the colour domain and the point drop', () => {
    for (const t of ['cell-plot', 'gene-plot']) for (const k of ['centeringActive', 'colorMin', 'colorMax']) {
        assert.deepEqual(DESCRIPTORS[t].keys[k].rule, ['color.domain', 'points.drop'], `${t}.${k}`);
    }
});

test('the plots list the colour source before the mask and the scale after it', () => {
    for (const t of ['cell-plot', 'gene-plot']) {
        const a = DESCRIPTORS[t].aspects, names = Object.keys(a);
        assert.deepEqual(a.color, ['color.log10']);
        assert.deepEqual(a.colorScale, ['color.domain']);
        assert.ok(names.indexOf('color') < names.indexOf('mask') && names.indexOf('mask') < names.indexOf('colorScale'), names.join());
    }
});

test('follows: the Cell Gene section rows follow the Color statistic, with the down mean standing in as the page does', () => {
    const rows = DESCRIPTORS['cell-gene'].keys.sections.items.keys.rows;
    const f = rows.follows;
    assert.ok(f, 'sections[].rows says what it follows');
    for (const c of f.channels) assert.ok(DESCRIPTORS['cell-gene'].keys[c.key.split('.')[0]], `${c.key} is a key of cell-gene`);
    assert.deepEqual(Object.keys(f).sort(), ['channels', 'standIn']);
    assert.deepEqual(Object.keys(f.standIn).sort(), ['except', 'for', 'rule', 'whenSourceHas']);
    assert.deepEqual([...f.standIn.for].sort(), Object.keys(ROW_RULE).filter((s) => ROW_RULE[s].downScore).sort());
    assert.ok(RULES[f.standIn.rule] && f.standIn.rule.startsWith('row.'), 'the stand-in is a row rule');
    assert.equal(f.standIn.whenSourceHas, 'down');
    // every row rule the page can choose exists, and the key names them all
    for (const s of Object.keys(ROW_RULE)) assert.ok(RULES[`row.${s}`], `row.${s}`);
    assert.deepEqual([...rows.rule].sort(), [...Object.keys(ROW_RULE).map((s) => `row.${s}`), f.standIn.rule].sort());
});

test('follows names every channel the page plans for a one-row section: Color, and Size while the plot draws dots', () => {
    const channels = DESCRIPTORS['cell-gene'].keys.sections.items.keys.rows.follows.channels;
    const planned = (mode) => {
        let cfg = normalizeCellGene({ mode, color: { stat: 'mean' }, size: { stat: 'fraction_of_cells' } }).config;
        cfg = addSection(cfg, 'sig'); cfg = setSectionRows(cfg, 0, 'set');
        const entry = { section: cfg.sections[0], genes: ['G1', 'G2'], down: 0, title: 'S', scoreRecipe: (c, l) => ({ genes: ['G1'], down: [], method: c, input: l }) };
        const row = planFeatures({ sections: [entry], color: cfg.color, size: mode === 'dots' ? cfg.size : null }).rows.find((r) => r.kind === 'set');
        return ['color', 'size'].filter((ch) => row[ch]);
    };
    const named = (mode) => channels.filter((c) => !c.when || (c.when.is === mode)).map((c) => c.key.split('.')[0]);
    for (const mode of ['dots', 'heatmap']) assert.deepEqual(named(mode), planned(mode), mode);
});

test('the colour range reads its mode, view, value kind and measure statistic as context the builder states (no descriptor key binds them to it)', () => {
    for (const name of ['mode', 'view', 'kind', 'stat']) assert.ok(RULES['count.range'].params[name], name);
});
