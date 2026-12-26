/**
 * What a change without a press tells of the tables' filters: what the page sends of them, the sentence of each, and every panel they reach.
 */
import { after as atTheEnd, test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const load = (rel) => import(path.join(ROOT, 'static/js', rel));
const { filtersOnScreen, changeTold, addedTold, standingLines, toldLines, titleIn, FILTER_SETTINGS } = await load('agents/proposal-check.js');
await load('utils/cell-table-source.js');
await load('utils/cell-group-source.js');
await load('panels/registrations.js');
const { registerReferences } = await load('utils/panel-references.js');
registerReferences('cell-grouping', (await load('panels/cell-grouping/factors.js')).groupingReferences);
registerReferences('cell-count', (await load('panels/cell-count/controls-model.js')).countReferences);
registerReferences('cell-gene', (await load('panels/cell-gene/sections.js')).cellGeneReferences);
const { diffViews } = await load('utils/view-diff.js');

const [T, T2, P, P2, G] = ['cell-table-t', 'cell-table-u', 'cell-plot-p', 'cell-plot-q', 'cell-grouping-g'];
const A = { type: 'obs', key: 'A', column: '' }, B = { type: 'obs', key: 'B', column: '' };
const filter = { logic: 'AND', criteria: [{ condition: '=', data: 'A', origData: 'obs_A_main', type: 'string', value: ['x'] }] };
const table = { title: 'Cells', columns: [A, B], searchBuilderConfig: filter }, plot = { title: 'One', tableFilter: T, removeNonTableEntries: true };
const view = (open, closed = {}) => ({ layout: { hierarchy: Object.keys(open).map((id) => ({ type: 'tile', id })), panelConfigs: { ...open, ...closed } } });

/** The server's comparison of the same two views (annzarro/server/agent/table_filters.py). */
const python = spawn(process.env.ANNZARRO_PYTHON || 'python3', ['-u', '-c', `import json, sys
from annzarro.server.agent import table_filters as t
for line in sys.stdin:
    g = json.loads(line)
    print(json.dumps({"changes": t.changes(g["screen"], {"view": g["after"]}), "settings": t.SETTINGS,
        "same": t.of_document({"view": g["before"]}) == {i: {k: t._digest(v) for k, v in t._parts(o["config"], o["follows"]).items()} for i, o in g["screen"].items()}}))`],
{ cwd: ROOT, stdio: ['pipe', 'pipe', 'inherit'] });
const answers = createInterface({ input: python.stdout })[Symbol.asyncIterator]();
atTheEnd(() => python.stdin.end());
async function server(before, after) {
    python.stdin.write(`${JSON.stringify({ screen: filtersOnScreen(before), before, after })}\n`);
    const { value } = await answers.next();
    return JSON.parse(value);
}
const told = async (before, after, losses) => changeTold(diffViews({ view: before }, { view: after }), (await server(before, after)).changes, { view: before }, { view: after }, losses);

test('the page sends what the server digests of an uploaded view, closed tables too', async () => {
    const before = view({ [P]: plot, [P2]: { tableFilter: T2 } }, { [T]: { ...table, searchText: 'b', searchRegex: true }, [T2]: { title: 'No filter' } });
    const sent = filtersOnScreen(before);
    assert.deepEqual(Object.keys(sent), [T]);
    assert.deepEqual([sent[T].closed, sent[T].follows], [true, [[P, true]]]);
    const there = await server(before, before);
    assert.equal(there.same, true);
    assert.deepEqual([...there.settings].sort(), [...FILTER_SETTINGS].sort());
    assert.equal(titleIn(before, T), 'Cells');
    assert.equal(titleIn(before, 'cell-table-none'), null);
});

test('every setting of a table is said to choose its rows or not: a new one that does cannot slip through', async () => {
    const { DESCRIPTORS } = await load('panels/schema/index.js');
    const others = 'closedSelection currentEntries filterFolded filteredCells filteredGenes fixedHeader pageLength responsive scoreOptions searchBuilderEnabled'.split(' ');
    const all = new Set(Object.keys(DESCRIPTORS).filter((type) => type.endsWith('-table')).flatMap((type) => Object.keys(DESCRIPTORS[type].keys)));
    assert.deepEqual([...all].sort(), [...FILTER_SETTINGS, ...others].sort(), 'does it choose the rows that pass? Then FILTER_SETTINGS of agents/proposal-check.js, else here');
});

test('a filter and a search are told first, each with what was there before', async () => {
    const other = { ...filter, criteria: [{ ...filter.criteria[0], value: ['y'] }] };
    const lines = async (from, to) => toldLines(await told(view({ [T]: { ...table, ...from }, [P]: plot }), view({ [T]: { ...table, ...to }, [P]: { ...plot, title: 'New' } })), 3);
    assert.deepEqual((await lines({}, { searchBuilderConfig: other })).slice(0, 2), ['Filter of “Cells”: A = “y”. Before: A = “x”.', 'Also changes: “New”']);
    assert.deepEqual((await lines({ searchBuilderConfig: {} }, {}))[0], 'Filter of “Cells”: A = “x”.');
    assert.deepEqual((await lines({}, { searchBuilderConfig: { criteria: [] } }))[0], 'Filter of “Cells” taken away: A = “x”.');
    assert.deepEqual((await lines({ searchText: 'b' }, {}))[0], 'Search of “Cells” taken away: “b”.');
    assert.deepEqual((await lines({ searchText: 'b' }, { searchText: 'b', searchRegex: true }))[0], 'Search of “Cells” changed: “b”.');
    assert.deepEqual((await lines({ searchText: 'b' }, { searchBuilderConfig: { criteria: [] } })).slice(0, 2),
        ['Filter of “Cells” taken away: A = “x”.', 'Search of “Cells” taken away: “b”.'], 'both, where both go');
    assert.ok(!(await lines({}, { searchBuilderConfig: other })).some((line) => /Filters:|follows a panel/.test(line)), 'and not a second time in other words');
});

test('a title of the agent\'s cannot end its quotation in the sentence of a filter', async () => {
    const [line] = toldLines(await told(view({ [T]: { ...table, searchBuilderConfig: {} } }), view({ [T]: { ...table, title: 'x” taken away. “' } })));
    assert.equal((line.match(/”/g) || []).length, 2, line);
});

// every way in which a panel loses or changes a filter it stood under: once a question, now a line of the notice
const group = { type: 'cell-group', key: G };
const was = view({ [T]: table, [P]: plot });
const fixed = { [T]: table, [G]: { title: 'Groups', partitionings: [{ source: { type: 'table', key: T } }] } };
const emptied = { ...table, searchBuilderConfig: { criteria: [] } };
for (const [name, before, after, words] of [
    ['the plot no longer follows the table', was, view({ [T]: table, [P]: { title: 'One', pointSize: 9 } }), /“One” .*(Table|table|Filter)/],
    ['the plot draws the cells the table leaves out', was, view({ [T]: table, [P]: { title: 'One', tableFilter: T } }), /“One” /],
    ['the table under a new id without its filter', was, view({ [T2]: { title: 'Cells 2', columns: [A, B] }, [P]: { ...plot, tableFilter: T2 } }), /^Filter of “Cells” taken away: A = “x”\.$/],
    ['a tile of the table with no entry', was, { layout: { ...was.layout, panelConfigs: { [P]: plot } } }, /^Filter of “Cells” taken away/],
    ['the column the condition reads is taken out', was, view({ [T]: { ...table, columns: [B] }, [P]: plot }), /^Filter of “Cells” changed/],
    ['the table off the screen', was, view({ [P]: plot }), /^Filter of “Cells” taken away/],
    ['a new plot of every cell in place of the filtered one', was, view({ [T]: table, [P2]: { title: 'Two' } }), /^“One” closed$/],
    ['the plot followed a closed table', view({ [P]: plot }, { [T]: table }), view({ [P]: { title: 'One' } }), /“One” /],
    ['a search that read a column taken out', view({ [T]: { ...emptied, searchText: 'x' } }), view({ [T]: { ...emptied, columns: [A], searchText: 'x' } }), /^Search of “Cells” changed/],
]) {
    test(`named in the notice: ${name}`, async () => {
        const lines = toldLines(await told(before, after), 3);
        assert.ok(lines.some((line) => words.test(line)), JSON.stringify(lines));
    });
}

test('what a filter reaches is named at second hand too, and closed panels with the word', async () => {
    for (const [id, reads] of [['cell-count-c', { x: { source: group } }], ['cell-gene-g', { cellAxis: group }], ['cell-plot-c', { color: { type: 'table', key: T } }]]) {
        const to = { ...fixed, [T]: emptied };
        const { reach } = await told(view({ ...fixed, [id]: { title: 'Far', ...reads } }), view({ ...to, [id]: { title: 'Far', ...reads } }));
        assert.deepEqual(reach, ['“Groups”', '“Far”'], id);
        const shut = await told(view({ [T]: table, [id]: { title: 'Far', ...reads } }, { [G]: fixed[G] }), view({ [T]: emptied, [id]: { title: 'Far', ...reads } }));
        assert.ok(shut.reach.includes('“Groups” (closed)') && shut.reach.includes('“Far”'), JSON.stringify(shut.reach));
    }
    const let_go = await told(was, view({ [T]: emptied, [P]: { title: 'One' } }));
    assert.deepEqual(let_go.reach, ['“One”'], 'also what followed it before and does not any more');
});

test('a table whose filter reads a panel that is computed differently is named with what follows it; a new title or look reaches nothing', async () => {
    const S = 'gene-signature-s', L = 'cell-table-l';
    const score = { type: 'gene-score', key: S, column: '' };
    const high = { logic: 'AND', criteria: [{ condition: '>', data: 'S', origData: `gene-score_${S}_main`, type: 'num', value: ['1'] }] };
    const own = { [L]: { title: 'High', columns: [score], searchBuilderConfig: high }, [P]: { title: 'One', tableFilter: L }, [T]: table };
    const signature = { title: 'S', genes: ['g1', 'g2'] };
    const of = async (from, to, more = {}) => told(view({ ...own, ...more, [S]: from }), view({ ...own, ...more, [S]: to }));
    assert.deepEqual((await of(signature, { ...signature, genes: ['g1'] })).reach, ['“High”', '“One”']);
    assert.deepEqual((await of(signature, { ...signature, genes: ['g1'] })).filters, [], 'the filter itself is as it was');
    const { [L]: high_, ...open } = own;
    const closed = await told(view({ ...open, [S]: signature }, { [L]: high_ }), view({ ...open, [S]: { ...signature, genes: ['g1'] } }));
    assert.deepEqual(closed.reach, ['“High” (closed)', '“One”'], 'a closed table the set does not name stays, and so does what follows it');
    assert.deepEqual((await of(signature, { ...signature, title: 'Renamed' })).reach, []);
    assert.deepEqual((await of(signature, { ...signature, genes: ['g1'] }, { [L]: { ...own[L], searchBuilderConfig: { criteria: [] } } })).reach, [], 'without a filter every row stays');
});

test('the notice names three filters and counts the rest as filters, and no title or size takes their place', async () => {
    const filters = ['F1.', 'F2.', 'F3.', 'F4.', 'F5.'], reach = ['“a”', '“b”', '“c”', '“d”'], others = ['o1', 'o2', 'o3', 'o4', 'o5'];
    assert.deepEqual(toldLines({ filters, reach, losses: ['One condition was not used.'], others }, 3), ['F1.', 'F2.', 'F3.', 'and 2 more filters',
        'Also changes: “a”, “b”, “c” and 1 more panel', 'One condition was not used.', 'o1', 'o2', 'o3', 'and 2 more']);
    assert.equal(toldLines({ filters, reach, losses: [], others }).length, 11, 'Review lists them all');
});

test('of an earlier change only what still stands is named, and what leaves something out before the rest', async () => {
    const filtered = (value) => ({ ...table, searchBuilderConfig: value ? { criteria: [{ data: 'A', condition: '=', value: [value], type: 'string' }], logic: 'AND' } : {} });
    const at = (filter, size, color) => view({ [T]: filtered(filter), [P]: { ...plot, x: A, y: B, color: A, pointSize: size, autoPointSize: false, colorScale: color } });
    const [before, after] = [at(null, 3, 'Viridis'), at('x', 9, 'Portland')];
    const one = await told(before, after);
    const lines = (now, then = after) => standingLines(one, then, now);
    const all = lines(after);
    assert.equal(all.length, toldLines(one).length, 'nothing is counted away');
    assert.ok(all[0].first && all[0].text.startsWith('Filter of '), 'the filter first');
    assert.ok(all.some((l) => l.first && l.text.startsWith('Also changes: ')));
    const gone = lines(at(null, 9, 'Portland')).map((l) => l.text);
    assert.ok(!gone.some((text) => text.startsWith('Filter of ')), 'the filter was taken away since');
    assert.ok(!gone.some((text) => text.startsWith('Also changes: ')), 'and with it what it reached');
    assert.ok(gone.some((text) => text.includes('Point size: 3 → 9')));
    const written = at('x', 9, 'Portland');          // as the table writes it back
    written.layout.panelConfigs[T].searchBuilderConfig = { logic: 'AND', criteria: [{ condition: '=', data: 'A', origData: 'obs_A_main', type: 'string', value: ['x'] }] };
    written.layout.panelConfigs[T].searchText = '';
    assert.equal(lines(written).length, all.length, 'the same filter in another form stands');
    assert.ok(!lines(at('x', 4, 'Portland')).some((l) => l.text.includes('Point size')), 'the size is another one now');
    assert.deepEqual(lines(before), [], 'nothing of it is left');
    assert.equal(lines(null).length, all.length, 'a view that is not known: everything stands');
});

test('a panel a set brings closed is told, a list that was not there was none, and an axis title is the agent\'s words', () => {
    const { x, y, color } = { x: A, y: B, color: A }, one = { title: 'One', x, y, color };
    const lines = (before, after) => toldLines(changeTold(diffViews({ view: before }, { view: after, origin: 'proposal' }), [], { view: before }, { view: after }));
    assert.deepEqual(lines(view({ [P]: one }), view({ [P]: one }, { [P2]: { ...one, title: 'Hidden one', _closed: true } })), ['“Hidden one” is new, closed']);
    assert.deepEqual(lines(view({ [P]: one }, { [P2]: { ...one, _closed: true } }), view({ [P]: one }, { [P2]: { ...one, _closed: true } })), [], 'one that is there says nothing');
    assert.deepEqual(lines(view({ [P]: one }), view({ [P]: { ...one, color: { ...color, hiddenLevels: ['c:x', 'c:y'] } } })), ['“One” Color by · hidden levels: none → “x, y”']);
    assert.deepEqual(lines(view({ [P]: one }), view({ [P]: { ...one, xaxisTitle: 'on' } })), ['“One” X axis title, written by the agent: “on”']);
    assert.deepEqual(lines(view({ [P]: { ...one, xaxisTitle: 'Mine' } }), view({ [P]: { ...one, xaxisTitle: 'Theirs' } })), ['“One” X axis title, written by the agent: “Mine” → “Theirs”']);
});

test('added panels are told by their titles', () => {
    const added = addedTold(view({ a: { title: 'One' }, b: { title: 'Two” closed' } }));
    assert.deepEqual(toldLines(added), ['“One” is new, closed', '“Two" closed” is new, closed']);
});
