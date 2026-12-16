/**
 * Request vectors beyond the first set: what the page's own pure mappers return for a configuration, JSON-safe, so another
 * implementation can be held to the same request. Deterministic (no dates, no random). `extraVectors()` returns
 * `{kind, name, config, ctx, request}`. Enumerations (methods, statistics, scalings, operators) are read from the page's modules.
 *
 * Mappers (path:line, static/js/utils/):
 *   boxes   box-cells.js:50 planBoxFeatures, :81 boxesRequest; box-groups.js:28 groupBoxesRequest, :76 groupCellsRequest, :51 boxesOverGroups
 *   genes   group-stat-model.js:81 genesRequest, :236 memberRequest
 *   recipe  gene-signature.js:59 normalizeRecipe, :97 serverRecipe
 *   subset  subset.js:185 subsetParam (through canonicalSubset :150, canonicalCondition :104)
 *
 * Functions the mappers take are replaced by deterministic stand-ins built here and described in `ctx` as data:
 *   scoreRecipe(column, layer) of a section: `section.recipe` null gives null, else {...recipe, method: column, input: layer}
 *   cannot(entry, method, layer): the reason `cannot <method>` when the section's `cannotMethods` holds the method, else null
 *
 * NOT COVERED:
 *   - the plan of groupBoxesRequest comes from the page's planFeatures (sections.js is not a module in this tree and the
 *     function needs page state: the panel's sections, sources and channels). The vectors give it as DATA of the documented
 *     shape ({features: [{key, wire}], rows}); only groupBoxesRequest runs. Its row kinds are covered by hand-built plans.
 *   - grouping.serverRequest (cell-grouping.js) needs a Cell Grouping recipe and dataset context: genesRequest, memberRequest
 *     and boxesOverGroups are fed the grouping's request body as DATA ({partitionings, small, sets, subset}), not computed.
 */
import { planBoxFeatures, boxesRequest } from '../../../static/js/utils/box-cells.js';
import { groupBoxesRequest, groupCellsRequest, boxesOverGroups } from '../../../static/js/utils/box-groups.js';
import { genesRequest, memberRequest, STAT_IDS, ZSCORE } from '../../../static/js/utils/group-stat-model.js';
import { SCALINGS, BOX_ARRANGEMENTS } from '../../../static/js/utils/cell-gene-model.js';
import { normalizeRecipe, serverRecipe } from '../../../static/js/utils/gene-signature.js';
import { METHODS, DOWN_METHODS, DOWN_WEIGHTS, WEIGHTED_METHODS } from '../../../static/js/utils/signature-options.js';
import { subsetParam, SUBSET_OPS, MAX_NEEDLE } from '../../../static/js/utils/subset.js';

const json = (x) => JSON.parse(JSON.stringify(x === undefined ? null : x));
const out = [];
const add = (kind, name, config, ctx, request) => out.push({ kind, name, config: json(config), ctx: json(ctx), request: json(request) });

// ---------------------------------------------------------------- boxes
const STANDINS = {
    scoreRecipe: 'section.recipe null -> null, else {...recipe, method: column, input: layer}',
    cannot: 'reason "cannot <method>" when section.cannotMethods includes the method, else null'
};
function plan(config) {
    const sections = config.sections.map((s) => ({
        section: s.section, genes: s.genes, title: s.title, ...(s.empty !== undefined ? { empty: s.empty } : {}),
        scoreRecipe: (column, layer) => (s.recipe ? { ...s.recipe, method: column, input: layer } : null)
    }));
    const args = { sections, layer: config.layer };
    if (config.method !== undefined) args.method = config.method;
    if (config.cannotMethods) args.cannot = (entry, method) => (config.cannotMethods.includes(method) ? `cannot ${method}` : null);
    return planBoxFeatures(args);
}
const recipeOf = (genes) => ({ genes, down: [], clip: 10, seed: null, bins: 25, controls: 50, detect_above: 0, version: 1 });
const mixed = [
    { section: { rows: 'gene' }, genes: ['CD3E', 'CD8A', 'CD3E'], title: 'T genes' },
    { section: { rows: 'set' }, genes: ['MS4A1', 'CD79A'], title: 'B set', recipe: recipeOf(['CD79A', 'MS4A1']) },
    { section: { rows: 'set' }, genes: ['X1'], title: 'No recipe', recipe: null },
    { section: { rows: 'gene' }, genes: [], title: 'Nothing', empty: 'No genes here' },
    { section: { rows: 'set' }, genes: [], title: 'Empty set' }
];
const planCases = [
    ['genes only', { sections: [mixed[0]], layer: 'X' }],
    ['mixed sections, default method', { sections: mixed, layer: 'X' }],
    ['layer counts', { sections: mixed, layer: 'counts' }],
    ['cannot names a reason', { sections: [mixed[1], mixed[0]], layer: 'X', method: 'sum', cannotMethods: ['sum'] }],
    ['cannot does not apply to another method', { sections: [mixed[1]], layer: 'X', method: 'mean', cannotMethods: ['sum'] }],
    ...METHODS.map((m) => [`set scored by ${m}`, { sections: [mixed[1]], layer: 'X', method: m }]),
    ['no sections', { sections: [], layer: 'X' }]
];
for (const [name, config] of planCases) {
    const p = plan(config);
    add('boxes', `over cells: ${name}`, { op: 'boxesRequest', ...config }, { standins: STANDINS, plan: p }, boxesRequest(p));
}

const cellsPlan = plan({ sections: mixed, layer: 'X' });
const grouping = { partitionings: [{ column: 'cluster' }], small: { min: 10 }, subset: 'all' };
const groupingSets = { ...grouping, sets: { s0: { kind: 'bitset', n: 4, hex: 'f0' } }, subset: '{"n":null,"seed":0}' };
const gplan = {
    features: [{ key: 'ka', wire: { kind: 'gene', name: 'CD3E', layer: 'X' } }, { key: 'kb', wire: { kind: 'gene', name: 'CD8A', layer: 'X' } },
        { key: 'kc', wire: { kind: 'score', recipe: recipeOf(['A', 'B']), column: 'mean', layer: 'X' } }],
    rows: [{ kind: 'empty', section: 0 }, { kind: 'gene', section: 1, color: 'ka' }, { kind: 'gene', section: 1 },
        { kind: 'set', section: 2, color: { step: { genes: 'count' } } },
        { kind: 'set', section: 3, color: { keys: ['ka', 'kb'], step: { genes: 'mean' } } },
        { kind: 'set', section: 4, color: { key: 'kc' } }]
};
const colors = [{ stat: 'count' }, ...STAT_IDS.map((stat) => ({ stat })),
    { stat: 'mean', layer: 'counts', detect_above: 2 }, { stat: 'fraction_of_cells', detect_above: 0 }];
for (const color of colors) {
    for (const [threshold, clip] of [[0, null], [1.5, 7]]) {
        const config = { op: 'groupBoxesRequest', plan: gplan, color, threshold, clip, boxes: 'gene_groups', scaling: 'none' };
        add('boxes', `over groups: ${color.stat}${color.layer ? ' layer' : ''}${color.detect_above !== undefined ? ' own detect' : ''} t=${threshold} clip=${clip}`,
            config, { plan: 'given as data (planFeatures not run)' }, groupBoxesRequest({ plan: gplan, color, threshold, clip, boxes: 'gene_groups', scaling: 'none' }));
    }
}
for (const scaling of SCALINGS) {
    for (const boxes of ['gene_groups', 'group_genes']) {
        for (const off of [[], [['2'], ['5', 'x']]]) {
            const a = { plan: gplan, color: { stat: ZSCORE }, threshold: 0, clip: 5, boxes, scaling, off };
            add('boxes', `over groups: scaling ${scaling} ${boxes} off=${off.length}`, { op: 'groupBoxesRequest', ...a }, { plan: 'given as data' }, groupBoxesRequest(a));
        }
    }
}
add('boxes', 'over groups: no off argument, clip default', { op: 'groupBoxesRequest', plan: gplan, color: { stat: 'sum' }, threshold: 0, boxes: 'gene_groups', scaling: 'none' },
    { plan: 'given as data' }, groupBoxesRequest({ plan: gplan, color: { stat: 'sum' }, threshold: 0, boxes: 'gene_groups', scaling: 'none' }));
for (const off of [[], [['3']]]) {
    const a = { plan: cellsPlan, off };
    add('boxes', `group cells request off=${off.length}`, { op: 'groupCellsRequest', plan: cellsPlan, off }, { plan: 'from planBoxFeatures, sections as in "over cells: mixed"' }, groupCellsRequest(a));
}
add('boxes', 'group cells request, no off', { op: 'groupCellsRequest', plan: cellsPlan }, { plan: 'from planBoxFeatures' }, groupCellsRequest({ plan: cellsPlan }));
// boxesOverGroups: over groups (every arrangement of the page's list that is over groups) and group_cells
const bGroups = groupBoxesRequest({ plan: gplan, color: { stat: 'mean' }, threshold: 0, boxes: 'gene_groups', scaling: 'var', off: [['9']] });
const bGroupsNoOff = groupBoxesRequest({ plan: gplan, color: { stat: 'mean' }, threshold: 0, boxes: 'group_genes', scaling: 'var' });
const bCells = groupCellsRequest({ plan: cellsPlan, off: [['9']] });
const bCellsNoOff = groupCellsRequest({ plan: cellsPlan });
const boxesIn = (b) => ({ ...b, over: b.over });
const overCases = [];
for (const [gname, g] of [['plain', grouping], ['with sets', groupingSets]]) {
    overCases.push([`groups, off, ${gname}`, g, { ...bGroups, over: 'groups' }], [`groups, no off, ${gname}`, g, { ...bGroupsNoOff, over: 'groups' }],
        [`group_cells, off, ${gname}`, g, bCells], [`group_cells, no off, ${gname}`, g, bCellsNoOff]);
}
for (const [name, g, b] of overCases) {
    add('boxes', `boxesOverGroups ${name}`, { op: 'boxesOverGroups', grouping: g, boxes: boxesIn(b) },
        { arrangements: BOX_ARRANGEMENTS.map((a) => a.value), note: 'over:"groups" is added to the request of gene_groups/group_genes as the page does' }, boxesOverGroups(g, boxesIn(b)));
}

// ---------------------------------------------------------------- genes
const gReq = { partitionings: [{ column: 'cluster' }], small: { min: 5 } };
const gReqSets = { ...gReq, sets: { s0: { kind: 'bitset', n: 8, hex: 'ff' } } };
const geneCases = [];
for (const [rn, r] of [['plain', gReq], ['sets', gReqSets]]) {
    for (const transform of [null, 'zscore']) {
        for (const clip of [undefined, 4, null]) {
            for (const universe of [false, true]) {
                geneCases.push({ rn, r, group: ['3'], layer: 'X', threshold: 0, transform, clip, universe });
            }
        }
    }
}
geneCases.push({ rn: 'plain', r: gReq, group: ['a', 'b'], layer: 'counts', threshold: 1.5, transform: undefined, clip: undefined, universe: undefined });
for (const c of geneCases) {
    // positional: an omitted clip is passed as undefined, which takes the default
    const full = [c.r, c.group, c.layer, c.threshold, c.transform === undefined ? null : c.transform, c.clip, c.universe];
    add('genes', `genesRequest ${c.rn} ${JSON.stringify(c.group)} ${c.layer} t=${c.threshold} transform=${c.transform} clip=${c.clip} universe=${c.universe}`,
        { op: 'genesRequest', groupingRequest: c.r, group: c.group, layer: c.layer, threshold: c.threshold, transform: c.transform === undefined ? null : c.transform,
            clip: c.clip === undefined ? 'default' : c.clip, universe: c.universe === undefined ? false : c.universe },
        { groupingRequest: 'given as data', statistics: STAT_IDS, clipDefault: 'DEFAULT_CLIP when "default"' }, genesRequest(...full));
}
const tReq = { sets: { t0: { kind: 'bitset', n: 8, hex: '0f' } } };
for (const transform of [null, 'zscore']) {
    for (const clip of [undefined, 3, null]) {
        for (const universe of [false, true]) {
            const a = [tReq, 'X', 0.5, transform, clip, universe];
            add('genes', `memberRequest transform=${transform} clip=${clip} universe=${universe}`,
                { op: 'memberRequest', tableRequest: tReq, layer: 'X', threshold: 0.5, transform, clip: clip === undefined ? 'default' : clip, universe },
                { clipDefault: 'DEFAULT_CLIP when "default"' }, memberRequest(...a));
        }
    }
}
add('genes', 'memberRequest minimal (defaults)', { op: 'memberRequest', tableRequest: tReq, layer: 'counts', threshold: 0 }, {}, memberRequest(tReq, 'counts', 0));
let thrown = null;
try { memberRequest({ sets: {} }, 'X', 0); } catch (e) { thrown = e.message; }
add('genes', 'memberRequest with no bitset throws', { op: 'memberRequest', tableRequest: { sets: {} }, layer: 'X', threshold: 0 }, { throws: true }, { error: thrown });

// ---------------------------------------------------------------- recipe
const upGenes = ['GZMB', 'CD3E', 'CD8A', 'CD3E', ''];
const downGenes = ['IL7R', 'CCR7', 'CD8A'];
const base = { genes: upGenes, input: 'X', clip: 10, bins: 25, controls: 50, detect_above: 0 };
for (const method of METHODS) {
    for (const down of [[], downGenes]) {
        for (const weight of [undefined, ...DOWN_WEIGHTS]) {
            if (weight !== undefined && !down.length) continue;
            for (const extra of [{}, { controls: 80, seed: 7, bins: 40, clip: 4, detect_above: 1.5 }, { seed: 0 }, { clip: null }]) {
                const raw = { ...base, down, method, ...extra, ...(weight ? { down_weight: weight } : {}) };
                const { recipe } = normalizeRecipe(raw);
                add('recipe', `${method}${down.length ? ' down' : ''}${weight ? ' ' + weight : ''} ${JSON.stringify(extra)}`, raw,
                    { methods: METHODS, downMethods: DOWN_METHODS, downWeights: DOWN_WEIGHTS, weightedMethods: WEIGHTED_METHODS,
                        canScoreDown: DOWN_METHODS.includes(method), weighted: WEIGHTED_METHODS.includes(method), via: 'normalizeRecipe then serverRecipe' },
                    serverRecipe(recipe));
            }
        }
    }
}
for (const [name, raw] of [['empty', {}], ['unknown method', { genes: ['A'], method: 'nope' }], ['alias detected', { genes: ['A'], method: 'detected' }],
    ['bad down_weight', { genes: ['A'], down: ['B'], down_weight: 'x' }], ['layer input', { genes: ['A'], input: 'counts' }]]) {
    add('recipe', `raw: ${name}`, raw, { via: 'normalizeRecipe then serverRecipe' }, serverRecipe(normalizeRecipe(raw).recipe));
}

// ---------------------------------------------------------------- subset
const conds = {
    in: { col: 'cluster', op: 'in', values: ['5', '3', '3', 7] },
    not_in: { col: 'cluster', op: 'not_in', values: ['x'] },
    contains: { col: 'name', op: 'contains', value: 'ab' },
    not_contains: { col: 'name', op: 'not_contains', value: 'ab' },
    starts_with: { col: 'name', op: 'starts_with', value: 'ab' },
    not_starts_with: { col: 'name', op: 'not_starts_with', value: 'ab' },
    ends_with: { col: 'name', op: 'ends_with', value: 'ab' },
    not_ends_with: { col: 'name', op: 'not_ends_with', value: 'ab' },
    empty: { col: 'name', op: 'empty', value: 'ignored' },
    not_empty: { col: 'name', op: 'not_empty' },
    '>': { col: 'n_genes', op: '>', value: '200' },
    '>=': { col: 'n_genes', op: '>=', value: 200 },
    '<': { col: 'n_genes', op: '<', value: 0.5 },
    '<=': { col: 'n_genes', op: '<=', value: -3 },
    '==': { col: 'n_genes', op: '==', value: 0 },
    '!=': { col: 'n_genes', op: '!=', value: 1e-7 },
    between: { col: 'n_genes', op: 'between', value: [900, '100'] }
};
const subsetAdd = (name, spec) => {
    let request;
    try { request = subsetParam(spec); } catch (e) { request = { error: e.message }; }
    add('subset', name, spec, { enumerations: { ops: SUBSET_OPS.map((o) => o.op), maxNeedle: MAX_NEEDLE } }, request);
};
subsetAdd('all (null)', null);
subsetAdd('all (string)', 'all');
subsetAdd('empty spec', {});
subsetAdd('n only', { n: 5000 });
subsetAdd('n and seed', { n: 5000, seed: 12 });
subsetAdd('seed only', { seed: 3 });
subsetAdd('balance', { n: 3000, seed: 1, balance: 'cell_type' });
subsetAdd('balance without n errors', { balance: 'cell_type' });
subsetAdd('part 0 omitted', { n: 100, part: 0 });
subsetAdd('part 2', { n: 100, seed: 4, part: 2 });
subsetAdd('bad n errors', { n: 0 });
subsetAdd('bad seed errors', { seed: -1 });
subsetAdd('key order independent', { part: 1, where: [conds['>']], balance: 'b', seed: 2, n: 10 });
for (const op of SUBSET_OPS.map((o) => o.op)) {
    subsetAdd(`where op ${op}`, { n: 1000, seed: 0, where: [conds[op]] });
}
subsetAdd('where all ops together (over the condition limit errors)', { where: Object.values(conds).concat(Object.values(conds)) });
subsetAdd('where group any', { where: [{ any: [conds.in, conds['>']] }] });
subsetAdd('where group all nested', { where: [{ all: [conds.contains, { any: [conds.empty, conds.between] }] }] });
subsetAdd('where group too deep errors', { where: [{ all: [{ any: [{ all: [conds.empty] }] }] }] });
subsetAdd('where text no values errors', { where: [{ col: 'c', op: 'in', values: [] }] });
subsetAdd('where between reversed bounds', { where: [{ col: 'c', op: 'between', value: [9, 1] }] });
subsetAdd('where needle too long errors', { where: [{ col: 'c', op: 'contains', value: 'x'.repeat(MAX_NEEDLE + 1) }] });
subsetAdd('where unknown op errors', { where: [{ col: 'c', op: 'like', value: 'x' }] });
subsetAdd('where missing column errors', { where: [{ op: 'empty' }] });

export function extraVectors() {
    return json(out);
}
