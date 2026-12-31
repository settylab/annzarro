/**
 * The request vectors: how a stored configuration becomes the body the page sends, as a shared vector file.
 *
 * Only the page knows this mapping (`planGrid`, static/js/utils/count-plot-model.js; `serverRequest`,
 * static/js/utils/cell-grouping.js). The plot specification needs it in Python (annzarro/agent/plotspec/requests.py), held
 * to the page by this file: each vector is `{kind, name, config, ctx, request}` and `request` is what the page's own
 * mapper returns for `config` under `ctx`. `ctx` is DATA (what the page's functions answer: which sources are numbers,
 * how many levels, the cells of a table); this test turns it into the page's ctx functions, and the Python builder
 * reads the same data. A grid that is not drawn (`state` other than `ready`) has `request: null` and its `reason`.
 *
 * The kinds: `grid` (planGrid), `grouping` (serverRequest) and, from request-vectors-extra.mjs, `boxes`, `genes`,
 * `recipe` (a signature's recipe) and `subset` (the GET's parameter). Coverage is asserted below from the page's own
 * lists, never typed: a mode, a method or a statistic added to the page fails this test until a vector covers it, and the
 * Python test asserts the same from the server's lists.
 *
 * Rewrite the file with `UPDATE_VECTORS=1 node --test annzarro/tests/js/request-vectors.test.mjs` after a deliberate change.
 * Run:  node --test annzarro/tests/js/request-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { planGrid, normalizeCountPlot, COUNT_MODES, MEASURE_STATS, VALUE_KINDS, SET_OPS, SHARE_BASES } from '../../../static/js/utils/count-plot-model.js';
import { serverRequest, normalizeGrouping, SMALL_MODES, REST_VALUES } from '../../../static/js/utils/cell-grouping.js';
import { BINNING_METHODS, OUTSIDE, EDGES_FROM, EDGES_WITHIN } from '../../../static/js/utils/binning.js';
import { memberOnWire } from '../../../static/js/utils/set-plot-model.js';
import { extraVectors } from './request-vectors-extra.mjs';

const FILE = new URL('../data/request_vectors.json', import.meta.url);
/** The vectors of the page's other mappers (boxes, genes, a signature's recipe, the subset): no Python builder reads them yet. */
const OTHER_FILE = new URL('../data/request_vectors_other.json', import.meta.url);
const SCHEMA = JSON.parse(fs.readFileSync(new URL('../../../static/js/panels/panel-schema.json', import.meta.url), 'utf8'));

// --- ctx as data, and the page's functions made of it -----------------------------------------------------------------

/** A source's name in a ctx table: its type, key, column and layer, joined by `:`. */
const sid = (s) => [s.type, s.key, s.column, s.layer].filter((x) => x !== undefined).join(':');

/** The page's ctx (what `planGrid` and `serverRequest` ask of the page), made of the data a vector holds. */
function hydrate(c) {
    const flags = ({ length, rows }) => { const a = new Array(length).fill(false); for (const r of rows) a[r] = true; return a; };
    const pick = (table, source) => (c[table] && c[table][sid(source)] !== undefined ? c[table][sid(source)] : undefined);
    return {
        subset: c.subset || undefined,
        features: c.features,
        isNumeric: (source) => (c.numeric || []).includes(sid(source)),
        levelCount: (p) => { const n = pick('levels', p.source); return n === undefined ? null : n; },
        sourceLevels: (p) => { const n = pick('source_levels', p.source); return n === undefined ? null : n; },
        memberFor: memberOnWire,
        offOf: (source) => pick('off', source) || { off: [], total: 0 },
        groupingThreshold: (source) => { const t = pick('thresholds', source); return t === undefined ? null : t; },
        bitsetFor: (source) => { const t = pick('tables', source); return t ? flags(t) : null; },
        inlineRecipe: (source) => pick('inline', source) || null
    };
}

const plain = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));

const vectors = [];
const seen = new Set();
function add(vector) {
    const key = JSON.stringify([vector.kind, vector.config, vector.ctx, vector.covers || null]);
    if (seen.has(key)) return;
    seen.add(key);
    vectors.push(vector);
}

/** A grid vector: the stored config is the page's normaliser's, the request is what `planGrid` makes of it. */
function grid(name, raw, c = {}, covers) {
    const config = normalizeCountPlot(raw).config;
    const plan = planGrid(config, hydrate(c));
    add({ kind: 'grid', name, config: plain(config), ctx: c, state: plan.state, reason: plan.reason || null, request: plain(plan.request) || null, ...(covers ? { covers } : {}) });
}

/** A grouping vector: the stored recipe is the page's normaliser's, the request is what `serverRequest` makes of it. */
function grouping(name, raw, c = {}, covers) {
    const recipe = normalizeGrouping(raw).recipe;
    const request = serverRequest(recipe, hydrate(c), c.want || {}, c.edges_default ? { edgesDefault: c.edges_default } : {});
    add({ kind: 'grouping', name, config: plain(recipe), ctx: c, state: 'ready', reason: null, request: plain(request), ...(covers ? { covers } : {}) });
}

// --- sources ----------------------------------------------------------------------------------------------------------

const CELL_TYPE = { type: 'obs', key: 'cell_type' };
const BATCH = { type: 'obs', key: 'batch' };
const AGE = { type: 'obs', key: 'age' };
const PSEUDOTIME = { type: 'obs', key: 'pseudotime' };
const DEPTH = { type: 'obs', key: 'depth' };
const GENE = { type: 'layer', key: 'X', column: 'CD3E' };
const EMBEDDING = { type: 'obsm', key: 'X_umap', column: '0' };
const TABLE = { type: 'table', key: 'cell-table-1' };
const TABLE_2 = { type: 'table', key: 'cell-table-2' };
const SCORE = { type: 'gene-score', key: 'gene-signature-1', column: 'score', layer: 'X' };
const GROUPING_SOURCE = { type: 'cell-group', key: 'cell-grouping-1' };
const SIGNATURE = { genes: ['CD3E', 'CD3D'], method: 'mean', input: 'X', version: 1 };
const SUBSET = { n: 5000, seed: 7 };

const NUMERIC = [sid(PSEUDOTIME), sid(DEPTH), sid(AGE), sid(GENE), sid(SCORE), sid(EMBEDDING)];
const TABLE_CELLS = { [sid(TABLE)]: { length: 20, rows: [0, 3, 4, 9, 17] }, [sid(TABLE_2)]: { length: 20, rows: [1, 2, 3, 19] } };
const INLINE_GROUPING = normalizeGrouping({ partitionings: [{ source: CELL_TYPE }, { source: PSEUDOTIME, binning: { method: 'equal_count', bins: 3 } }] }).recipe;
// a source of another panel carries its recipe (a grouping's is the server's: it does not know the panel)
const BASE_CTX = { numeric: NUMERIC, levels: { [sid(CELL_TYPE)]: 8, [sid(BATCH)]: 3, [sid(GROUPING_SOURCE)]: 6 }, inline: { [sid(GROUPING_SOURCE)]: { grouping: INLINE_GROUPING } } };
const ctx = (extra = {}) => ({ ...BASE_CTX, ...extra, inline: { ...BASE_CTX.inline, ...extra.inline } });

// --- the binning matrix: every method, with each value of each choice and the zero bin --------------------------------

/** A binning of `method` with one choice set; the choices are the page's own lists. */
function binnings(method) {
    const base = method === 'manual' ? { method, thresholds: [1, 5, 9] } : method === 'equal_width' || method === 'log' ? { method, range: [1, 100] } : { method };
    const out = [{ binning: base, covers: { method } }];
    for (const outside of OUTSIDE) out.push({ binning: { ...base, outside }, covers: { method, outside } });
    for (const edges_from of EDGES_FROM) out.push({ binning: { ...base, edges_from }, covers: { method, edges_from } });
    for (const edges_within of EDGES_WITHIN) out.push({ binning: { ...base, edges_within }, covers: { method, edges_within } });
    out.push({ binning: { ...base, zero_bin: true }, covers: { method, zero_bin: true } });
    if (method !== 'manual' && method !== 'categories') {
        out.push({ binning: { method, bins: 7 }, covers: { method, bins: 7 } });
        out.push({ binning: { ...base, outside: 'exclude', edges_from: 'all', edges_within: 'kept', zero_bin: true }, covers: { method, all: true } });
    }
    return out;
}

for (const method of BINNING_METHODS) {
    for (const { binning, covers } of binnings(method)) {
        const label = `${method} ${Object.entries(covers).filter(([k]) => k !== 'method').map(([k, v]) => `${k}=${v}`).join(' ') || 'default'}`;
        // a number split by its values is not binned, so a histogram refuses it: its vectors are a bar's
        grid(`${method === 'categories' ? 'bar' : 'histogram'} x, ${label}`, { mode: method === 'categories' ? 'bar' : 'histogram', x: { source: PSEUDOTIME, binning } }, ctx(), covers);
        grouping(`grouping of a number, ${label}`, { partitionings: [{ source: PSEUDOTIME, binning }] }, ctx(), covers);
    }
}
// the grouping's own default of the edges ('all') against a count plot's ('shown'), and a grouping inlined in a source
grouping('edges default shown', { partitionings: [{ source: PSEUDOTIME, binning: { method: 'equal_width' } }] }, ctx({ edges_default: 'shown' }), { edges_default: 'shown' });

// --- every mode of the Count Plot -------------------------------------------------------------------------------------

grid('bar, one axis', { mode: 'bar', x: { source: CELL_TYPE } }, ctx());
grid('bar with a split', { mode: 'bar', x: { source: CELL_TYPE }, split: { source: BATCH } }, ctx());
grid('histogram with a split', { mode: 'histogram', x: { source: PSEUDOTIME }, split: { source: BATCH } }, ctx());
grid('density with a split', { mode: 'density', x: { source: PSEUDOTIME }, split: { source: BATCH } }, ctx());
grid('hist2d with a split', { mode: 'hist2d', x: { source: PSEUDOTIME }, y: { source: DEPTH }, split: { source: BATCH } }, ctx());
grid('hist2d, most frequent level', { mode: 'hist2d', x: { source: PSEUDOTIME }, y: { source: DEPTH }, value: { kind: 'top_level', factor: { source: CELL_TYPE } } }, ctx());
grid('hist2d, a share (the split is not read)', { mode: 'hist2d', x: { source: PSEUDOTIME }, y: { source: DEPTH }, split: { source: BATCH }, value: { kind: 'share', of: 'total' } }, ctx());
grid('density2d with a split', { mode: 'density2d', x: { source: PSEUDOTIME }, y: { source: DEPTH }, split: { source: BATCH } }, ctx());
grid('pie of a category', { mode: 'pie', x: { source: CELL_TYPE } }, ctx());
grid('pie of a number', { mode: 'pie', x: { source: PSEUDOTIME } }, ctx());
grid('heatmap', { mode: 'heatmap', x: { source: CELL_TYPE }, y: { source: BATCH } }, ctx());
grid('heatmap, most frequent level', { mode: 'heatmap', x: { source: CELL_TYPE }, y: { source: BATCH }, value: { kind: 'top_level', factor: { source: GROUPING_SOURCE } } }, ctx());
grid('a column of numbers split by its values', { mode: 'bar', x: { source: DEPTH, binning: { method: 'categories' } } }, ctx());

// --- a subset, and a measure of each statistic --------------------------------------------------------------------------

grid('bar with a subset', { mode: 'bar', x: { source: CELL_TYPE } }, ctx({ subset: SUBSET }));
grid('histogram with a subset', { mode: 'histogram', x: { source: PSEUDOTIME } }, ctx({ subset: SUBSET }));
for (const stat of MEASURE_STATS) {
    grid(`bar, measure ${stat}`, { mode: 'bar', x: { source: CELL_TYPE }, value: { kind: 'measure' }, measure: { source: GENE, stat } }, ctx());
}
grid('bar, measure with its own threshold', { mode: 'bar', x: { source: CELL_TYPE }, value: { kind: 'measure' }, measure: { source: GENE, stat: 'fraction_of_cells', above: 1.5 } }, ctx());
grid('bar, measure of a score', { mode: 'bar', x: { source: CELL_TYPE }, value: { kind: 'measure' }, measure: { source: SCORE, stat: 'mean' } }, ctx({ inline: { [sid(SCORE)]: { recipe: SIGNATURE } } }));
grid('bar, measure of an obs column', { mode: 'bar', x: { source: CELL_TYPE }, value: { kind: 'measure' }, measure: { source: AGE, stat: 'sum' } }, ctx());
grid('bar, measure over a grouping that holds the threshold', { mode: 'bar', x: { source: GROUPING_SOURCE }, value: { kind: 'measure' }, measure: { source: GENE, stat: 'fraction_of_cells' } },
    ctx({ thresholds: { [sid(GROUPING_SOURCE)]: 2.5 } }));
grid('bar, a grouping whose threshold is 0', { mode: 'bar', x: { source: GROUPING_SOURCE }, value: { kind: 'measure' }, measure: { source: GENE, stat: 'mean' } },
    ctx({ thresholds: { [sid(GROUPING_SOURCE)]: 0 } }));
grid('3d bars with a statistic as height', { mode: 'bar', view: '3d', x: { source: CELL_TYPE }, split: { source: BATCH }, height: 'stat:fraction_of_cells', measure: { source: GENE, stat: 'mean' } }, ctx());

// --- sets, groups turned off, the level limit, a table ------------------------------------------------------------------

const SET_CTX = ctx({ tables: TABLE_CELLS });
grid('venn of two tables', { mode: 'venn', sets: [{ source: TABLE }, { source: TABLE_2 }] }, SET_CTX);
grid('upset of levels, a group and a cutoff', { mode: 'upset', sets: [
    { source: CELL_TYPE, member: { levels: ['c:T cell', 'c:B cell'] } },
    { source: GROUPING_SOURCE, member: { group: ['c:T cell', '@zero'] } },
    { source: GENE, member: { op: '>', value: 1 } },
    { source: TABLE }
] }, SET_CTX);
grid('upset: sets are sent in a canonical order', { mode: 'upset', sets: [{ source: TABLE_2 }, { source: TABLE }] }, SET_CTX);
grid('bar of a table', { mode: 'bar', x: { source: TABLE } }, ctx({ tables: TABLE_CELLS }));
grid('groups turned off over a limit', { mode: 'bar', x: { source: GROUPING_SOURCE } },
    ctx({ levels: { [sid(GROUPING_SOURCE)]: 150 }, off: { [sid(GROUPING_SOURCE)]: { total: 250, off: ['c:T cell', 'c:B cell'] } } }));
grid('groups turned off under the limit are not sent', { mode: 'bar', x: { source: GROUPING_SOURCE } },
    ctx({ off: { [sid(GROUPING_SOURCE)]: { total: 6, off: ['c:T cell'] } } }));
grid('an input over its level limit asks for the ticked levels', { mode: 'bar', x: { source: CELL_TYPE, ticked: ['c:T cell', 'c:B cell'] } },
    ctx({ source_levels: { [sid(CELL_TYPE)]: 300 }, levels: {} }));
grid('levels kept as a fixed list', { mode: 'bar', x: { source: CELL_TYPE, fixed: true, ticked: ['c:T cell'] } }, ctx());
grid('levels left out', { mode: 'bar', x: { source: CELL_TYPE, unticked: ['c:T cell'], rest: 'exclude' } }, ctx());


// --- the values and paths the matrix above does not reach: every set operator, share base and kind of value, an obsm source ---

for (const op of SET_OPS) grid(`upset, a cutoff ${op}`, { mode: 'upset', sets: [{ source: GENE, member: { op, value: 0.5 } }, { source: TABLE }] }, SET_CTX);
for (const of of SHARE_BASES) grid(`bar, a share of ${of}`, { mode: 'bar', x: { source: CELL_TYPE }, split: { source: BATCH }, value: { kind: 'share', of } }, ctx());
grid('histogram, a measure', { mode: 'histogram', x: { source: PSEUDOTIME }, value: { kind: 'measure' }, measure: { source: GENE, stat: 'mean' } }, ctx());
grid('upset keeps its count', { mode: 'upset', sets: [{ source: TABLE }, { source: TABLE_2 }], value: { kind: 'count' } }, SET_CTX);
grid('hist2d over a measure', { mode: 'hist2d', x: { source: PSEUDOTIME }, y: { source: DEPTH }, value: { kind: 'measure' }, measure: { source: SCORE, stat: 'mean' } }, ctx({ inline: { [sid(SCORE)]: { recipe: SIGNATURE } } }));
grid('a column of an embedding, binned', { mode: 'histogram', x: { source: EMBEDDING } }, ctx());
grid('a column of an embedding in a set', { mode: 'venn', sets: [{ source: EMBEDDING, member: { op: '<', value: 0 } }, { source: TABLE }] }, SET_CTX);
grouping('a factor from an embedding', { partitionings: [{ source: EMBEDDING, binning: { method: 'equal_width', bins: 4 } }] }, ctx());
grid('an older link\'s levels', { mode: 'bar', x: { source: CELL_TYPE, levels: ['c:T cell', 'c:B cell'] } }, ctx());
const MANY = Array.from({ length: 201 }, (_, i) => `c:level ${i}`);
grid('over the level limit with more ticked than the cap', { mode: 'bar', x: { source: CELL_TYPE, ticked: MANY } }, ctx({ source_levels: { [sid(CELL_TYPE)]: 300 }, levels: {} }));
grid('over the level limit with none ticked', { mode: 'bar', x: { source: CELL_TYPE } }, ctx({ source_levels: { [sid(CELL_TYPE)]: 300 }, levels: {} }));
// (`grid_too_large` cannot be reached with the server's limits: its default is the product of the largest axes, 512 x 512 x 8)
grid('seventeen sets in an UpSet', { mode: 'upset', sets: Array.from({ length: 17 }, (_, i) => ({ source: CELL_TYPE, member: { levels: [`c:level ${i}`] } })) }, ctx());
grid('a density is smoothed on its own bins', { mode: 'density', x: { source: PSEUDOTIME, binning: { method: 'equal_width', bins: 7, outside: 'clamp' } } }, ctx());

// --- plans that draw nothing: the page sends no request -------------------------------------------------------------------

grid('no x', { mode: 'bar' }, ctx());
grid('no y', { mode: 'heatmap', x: { source: CELL_TYPE } }, ctx());
grid('a histogram of a category', { mode: 'histogram', x: { source: CELL_TYPE } }, ctx());
grid('too many levels', { mode: 'bar', x: { source: CELL_TYPE } }, ctx({ levels: { [sid(CELL_TYPE)]: 500 } }));
grid('too many bins', { mode: 'hist2d', x: { source: PSEUDOTIME, binning: { method: 'equal_width', bins: 600 } }, y: { source: DEPTH } }, ctx());
for (const n of [198, 199]) grid(`${n} thresholds and the zero bin: ${n + 2} bins, 200 are the most`, { mode: 'bar', x: { source: DEPTH, binning: { method: 'manual', thresholds: Array.from({ length: n }, (_, i) => i + 1), zero_bin: true } } }, ctx());
grid('one set', { mode: 'venn', sets: [{ source: TABLE }] }, SET_CTX);
grid('four sets in a Venn', { mode: 'venn', sets: [{ source: TABLE }, { source: TABLE_2 }, { source: CELL_TYPE, member: { levels: ['c:a'] } }, { source: BATCH, member: { levels: ['c:b'] } }] }, SET_CTX);

// --- the grouping -----------------------------------------------------------------------------------------------------

grouping('two factors', { partitionings: [{ source: CELL_TYPE }, { source: BATCH }] }, ctx());
grouping('four factors', { partitionings: [{ source: CELL_TYPE }, { source: BATCH }, { source: PSEUDOTIME, binning: { method: 'equal_count', bins: 3 } }, { source: DEPTH, binning: { method: 'manual', thresholds: [2, 4] } }] }, ctx());
for (const mode of SMALL_MODES) {
    grouping(`small groups: ${mode}`, { partitionings: [{ source: CELL_TYPE }, { source: BATCH }], small: { threshold: 25, mode } }, ctx());
}
grouping('small groups: the default threshold with a mode', { partitionings: [{ source: CELL_TYPE }], small: { mode: 'collect' } }, ctx());
for (const rest of REST_VALUES) {
    grouping(`rest: ${rest}`, { partitionings: [{ source: CELL_TYPE, rest, unticked: ['c:T cell'] }, { source: BATCH, rest }] }, ctx());
}
grouping('levels as a fixed list', { partitionings: [{ source: CELL_TYPE, fixed: true, ticked: ['c:T cell', 'c:B cell'] }] }, ctx());
grouping('an older link\'s levels', { partitionings: [{ source: CELL_TYPE, levels: ['c:T cell'] }] }, ctx());
grouping('a subset', { partitionings: [{ source: CELL_TYPE }] }, ctx({ subset: SUBSET }));
grouping('the codes and a histogram wanted', { partitionings: [{ source: PSEUDOTIME, binning: { method: 'equal_width' } }, { source: CELL_TYPE }] }, ctx({ want: { codes: true, histograms: [0] } }));
grouping('features of the page', { partitionings: [{ source: CELL_TYPE }] }, ctx({ features: [{ id: 'f0', source: GENE, stat: 'mean' }] }));
grouping('a factor from a table (a bitset)', { partitionings: [{ source: TABLE }, { source: CELL_TYPE }] }, ctx({ tables: TABLE_CELLS }));
grouping('two tables, one table twice', { partitionings: [{ source: TABLE }, { source: TABLE_2 }, { source: TABLE }] }, ctx({ tables: TABLE_CELLS }));
grouping('a factor from a signature', { partitionings: [{ source: SCORE, binning: { method: 'equal_count', bins: 3 } }, { source: CELL_TYPE }] }, ctx({ inline: { [sid(SCORE)]: { recipe: SIGNATURE } } }));
grouping('a factor from another grouping', { partitionings: [{ source: GROUPING_SOURCE, rest: 'exclude' }, { source: BATCH }] }, ctx({ inline: { [sid(GROUPING_SOURCE)]: { grouping: INLINE_GROUPING } } }));
grouping('a labelled, coloured grouping (display fields are not sent)', {
    partitionings: [{ source: CELL_TYPE, labels: { 'c:T cell': 'T' }, colors: { palette: 'tab10' } }], separator: ' / ', colors: { palette: 'tab20' },
    groupOverrides: [{ name: 'T', label: 'T cells' }]
}, ctx());


// --- every key of the panels' descriptors: a key the page gains must be set by a vector, or the coverage below fails ---------------

grid('every key of the count panel, with its display fields', {
    mode: 'bar', id: 'cell-count-1', title: 'T', version: 1, controlsVisible: false, viewport2D: { x: [0, 1], y: [0, 1] },
    x: { source: CELL_TYPE, rest: 'exclude', unticked: ['c:T cell'], ticked: ['c:B cell'], fixed: true, locked: true, labels: { 'c:B cell': 'B' },
        colors: { palette: 'tab10', overrides: { 'c:B cell': '#ff0000' }, start: 2 }, order: { by: 'size' } },
    split: { source: BATCH }, arrangement: 'dodge', value: { kind: 'measure', of: 'x' }, measure: { source: GENE, stat: 'mean', locked: true, above: 1 },
    view: '3d', height: 'count', camera: { eye: { x: 1, y: 1, z: 1 }, center: { x: 0, y: 0, z: 0 }, up: { x: 0, y: 0, z: 1 } },
    color: { map: 'Viridis', reverse: true, min: 0, max: 1, center: 0.5, palette: 'tab10', slices: 'levels' }, binSpacing: { x: 'even', y: 'value' },
    labels: 'count', reverse: true, sort: 'size', sortReverse: true, setOrder: { by: 'size', reverse: true }, horizontal: true, log: true, ring: true,
    rings: { by: 'factors', groups: true, factors: [{ type: 'layer', key: 'X', column: 'CD3E', layer: 'X' }] }, names: true, fade: true, adjust: true, scale: 'size', layers: { image: true, lines: true, fill: true, points: true },
    style: 'image', vennLabels: 'count', vennNames: true, vennArea: true, top: 5, minSize: 3
}, ctx());
grid('every key of a set', { mode: 'venn', sets: [{ source: TABLE, color: '#ff0000', name: 'A', follows: true, locked: true }, { source: TABLE_2, color: '#00ff00', name: 'B', follows: false, locked: false }] }, SET_CTX);
grouping('every key of the grouping panel, with its display fields', {
    id: 'cell-grouping-1', title: 'G', controlsVisible: false, version: 1, separator: ' / ', small: { threshold: 5, mode: 'collect' }, detect_above: 1.5, clip: 5,
    colors: { by: 0, palette: 'tab20' }, groupOverrides: [{ name: 'T cell', label: 'T', color: '#ff0000', key: ['c:T cell'] }],
    visible: { mode: 'except', keys: [['c:T cell']] }, order: { by: 'size', reverse: true, mode: 'manual', anchors: [{ key: ['c:T cell'], after: ['c:B cell'], pin: true }, { key: ['c:B cell'], last: true }] },
    partitionings: [
        { source: CELL_TYPE, unticked: ['c:T cell'], ticked: ['c:B cell'], fixed: true, rest: 'exclude', labels: { 'c:B cell': 'B' }, colors: { palette: 'tab10', overrides: { 'c:B cell': '#ff0000' }, start: 2 }, order: { by: 'name', reverse: true } },
        { source: PSEUDOTIME, binning: { method: 'equal_count', bins: 3 } }
    ]
}, ctx());
grid('a binned input keeps its values outside when it says so', { mode: 'histogram', x: { source: PSEUDOTIME, binning: { method: 'equal_width', outside: 'exclude' } } }, ctx());

// --- the other kinds, from the page's own functions (request-vectors-extra.mjs) ------------------------------------------

for (const vector of extraVectors()) add(vector);

// --- the file, and the coverage ----------------------------------------------------------------------------------------

/** One vector to a line: a mapper change then diffs the vectors it changes, and no more. */
const lines = (list) => `[\n${list.map((v) => JSON.stringify(v)).join(',\n')}\n]\n`;
const own = vectors.filter((v) => v.kind === 'grid' || v.kind === 'grouping');
const other = vectors.filter((v) => v.kind !== 'grid' && v.kind !== 'grouping');
const of = (kind) => vectors.filter((v) => v.kind === kind);
const ready = (kind) => of(kind).filter((v) => v.state === undefined || v.state === 'ready');

test('the request vectors are what the page maps', () => {
    if (process.env.UPDATE_VECTORS) {
        fs.writeFileSync(FILE, lines(own));
        fs.writeFileSync(OTHER_FILE, lines(other));
    }
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(own)));
    assert.deepEqual(JSON.parse(fs.readFileSync(OTHER_FILE, 'utf8')), JSON.parse(JSON.stringify(other)));
});

test('the vectors cover every mode, method, choice and statistic the page lists', () => {
    const grids = ready('grid');
    const groupings = ready('grouping');
    for (const mode of COUNT_MODES) assert.ok(grids.some((v) => v.config.mode === mode), `no ready grid of mode ${mode}`);
    const wired = (v) => v.request.partitionings.map((p) => p.binning).filter(Boolean);
    for (const kind of [grids, groupings]) {
        for (const method of BINNING_METHODS) assert.ok(kind.some((v) => wired(v).some((b) => b.method === method)), `no ${method} binning`);
    }
    for (const method of BINNING_METHODS) {
        const derived = grids.filter((v) => v.covers && v.covers.method === method);
        for (const value of OUTSIDE) assert.ok(derived.some((v) => v.covers.outside === value), `${method}: no outside=${value}`);
        for (const value of EDGES_FROM) assert.ok(derived.some((v) => v.covers.edges_from === value), `${method}: no edges_from=${value}`);
        for (const value of EDGES_WITHIN) assert.ok(derived.some((v) => v.covers.edges_within === value), `${method}: no edges_within=${value}`);
        assert.ok(derived.some((v) => v.covers.zero_bin), `${method}: no zero bin`);
    }
    // what the wire shows of each choice: both populations of the edges, both outside rules, the kept population, the zero bin
    for (const value of EDGES_FROM) assert.ok(grids.some((v) => wired(v).some((b) => b.edges_from === value)), `no request with edges_from=${value}`);
    for (const value of OUTSIDE) assert.ok(grids.some((v) => wired(v).some((b) => b.outside === value)), `no request with outside=${value}`);
    assert.ok(grids.some((v) => wired(v).some((b) => b.edges_within === 'kept')));
    assert.ok(groupings.some((v) => wired(v).some((b) => b.zero_bin === true)));
    for (const stat of MEASURE_STATS) assert.ok(grids.some((v) => v.config.measure && v.config.measure.stat === stat && v.request.measures), `no measure ${stat}`);
    assert.ok(grids.some((v) => v.config.split && v.request.partitionings.length > 1), 'a split');
    assert.ok(grids.some((v) => v.config.mode === 'upset' && v.request.sets), 'sets sent as bitsets');
    assert.ok(grids.some((v) => v.request.groups_off), 'groups turned off');
    assert.ok(grids.some((v) => v.request.subset), 'a grid with a subset');
    assert.ok(grids.some((v) => v.request.partitionings.some((p) => p.member)), 'a set with a member');
    assert.ok(grids.some((v) => v.request.measures && v.request.measures[0].above !== undefined), 'a measure with a threshold');
    assert.ok(of('grid').some((v) => v.state !== 'ready'), 'a plan the page does not send');
    assert.ok(groupings.some((v) => v.request.partitionings.length === 2) && groupings.some((v) => v.request.partitionings.length === 4), 'two and four factors');
    for (const mode of SMALL_MODES) assert.ok(groupings.some((v) => v.request.small.mode === mode), `small mode ${mode}`);
    for (const rest of REST_VALUES.filter((r) => r !== 'other')) assert.ok(groupings.some((v) => v.request.partitionings.some((p) => p.rest === rest)), `rest ${rest}`);
    assert.ok(groupings.some((v) => v.request.sets && v.request.partitionings.some((p) => p.source.ref)), 'a factor from a table');
    assert.ok(groupings.some((v) => v.request.partitionings.some((p) => p.source.recipe && p.source.recipe.genes)), 'a factor from a signature');
    assert.ok(groupings.some((v) => v.request.partitionings.some((p) => p.source.recipe && p.source.recipe.partitionings)), 'a factor from another grouping');
    assert.ok(groupings.some((v) => v.request.subset), 'a grouping with a subset');
    for (const kind of ['boxes', 'genes', 'recipe', 'subset']) assert.ok(of(kind).length > 0, `no ${kind} vector`);
    // the kinds of value and the operators of a set, from the page's lists
    for (const kind of VALUE_KINDS) assert.ok(grids.some((v) => v.config.value && v.config.value.kind === kind), `no ready grid with a value of kind ${kind}`);
    for (const op of SET_OPS) assert.ok(grids.some((v) => v.request.partitionings.some((p) => p.member && p.member.op === op)), `no set member with the operator ${op}`);
    for (const of of SHARE_BASES) assert.ok(grids.some((v) => v.config.value && v.config.value.of === of), `no share of ${of}`);
    for (const reason of ['too_many_sets', 'too_many_levels', 'too_many_bins', 'needs_numeric', 'choose_x', 'choose_y', 'choose_sets']) {
        assert.ok(of('grid').some((v) => v.reason === reason), `no plan the page refuses as ${reason}`);
    }
    assert.ok(of('grid').some((v) => v.state === 'refused' && v.reason === 'too_many_sets') && of('grid').some((v) => v.state === 'unusable' && v.reason === 'too_many_sets'), 'both ways too many sets');
    assert.ok(grids.some((v) => v.request.partitionings.some((p) => p.source.type === 'obsm')), 'an obsm source');
    // KEYS: every key of the panels' descriptors (generated from the page's, panel-schema.json) is set by some vector; a key the
    // page gains fails here until a vector sets it, and that vector then fails the Python test until the builder follows
    const have = (kind) => of(kind).flatMap((v) => pathsOf(v.config, kind === 'grid' ? FACTORS : []));
    const checks = [['count', new Set(have('grid')), keysOf('sets', 'measure', 'mode')], ['grouping', new Set([...have('grouping'), ...have('grid')]), keysOf('partitionings', 'small', 'detect_above')]];
    for (const [label, set, wanted] of checks) {
        const missing = wanted.filter((path) => !set.has(path));
        assert.deepEqual(missing, [], `keys of the ${label} panel that no vector sets: ${missing.join(', ')}`);
    }
});

/** The descriptors of the panel type whose keys include `names`. */
function keysOf(...names) {
    const type = Object.values(SCHEMA.panelTypes).find((t) => names.every((n) => n in t.keys));
    const walk = (keys, prefix) => Object.entries(keys).flatMap(([k, spec]) => {
        const inner = spec.keys || (spec.items && spec.items.keys);
        return [`${prefix}${k}`, ...(inner ? walk(inner, `${prefix}${k}.`) : [])];
    });
    // a count plot's inputs are factors, whose keys are the grouping panel's `partitionings.*` keys: each is read as that
    return [...new Set(walk(type.keys, '').map((path) => path.replace(/^(x|y|split|value\.factor)\./, 'partitionings.')))];
}
/** The key paths a stored config holds; an input of a count plot is read under `partitionings` (the grouping's factor). */
const FACTORS = ['x', 'y', 'split', 'value.factor'];
function walkInto(value, path, out) {
    if (Array.isArray(value)) { for (const item of value) walkInto(item, path, out); return; }
    if (value === null || typeof value !== 'object') return;
    for (const [k, v] of Object.entries(value)) { out.push(path ? `${path}.${k}` : k); walkInto(v, path ? `${path}.${k}` : k, out); }
}
function pathsOf(config, factors) {
    const out = [];
    walkInto(config, '', out);
    for (const f of factors) {
        const root = f.split('.').reduce((o, k) => (o && o[k]) || undefined, config);
        if (root) walkInto(root, 'partitionings', out);
    }
    return out;
}
