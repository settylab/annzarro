/**
 * What a name given by hand stands on where a table's rows are below it, and titles of panels that others read. Sentences as the card says them; `asks`: nothing
 * of it goes in without a press.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import '../../../static/js/panels/registrations.js';
import '../../../static/js/utils/cell-table-source.js';
import '../../../static/js/utils/cell-group-source.js';
import { registerReferences } from '../../../static/js/utils/panel-references.js';
import { groupingReferences } from '../../../static/js/panels/cell-grouping/factors.js';
import { countReferences } from '../../../static/js/panels/cell-count/controls-model.js';
import { cellGeneReferences } from '../../../static/js/panels/cell-gene/sections.js';
import { givenByHand, diffViews, changeText } from '../../../static/js/utils/view-diff.js';

registerReferences('cell-grouping', groupingReferences);
registerReferences('cell-count', countReferences);
registerReferences('cell-gene', cellGeneReferences);

const [G, C, T, T2, S, S2, P, E] = ['cell-grouping-1', 'cell-count-1', 'cell-table-1', 'cell-table-2', 'gene-signature-1', 'gene-signature-2', 'cell-plot-1', 'cell-gene-1'];
const LEIDEN = { type: 'obs', key: 'leiden', column: '' };
const view = (panels) => ({ view: { layout: { hierarchy: Object.keys(panels).map((id) => ({ type: 'tile', id })), panelConfigs: panels } } });
const given = (was, will, more = {}) => givenByHand({ ...view(was), ...more }, view(will));
const names = (was, will, id) => given(was, will).get(id)?.names || [];
const where = (value, more = {}) => ({ logic: 'AND', criteria: [{ data: 'n_counts', condition: '>', value: [value], type: 'num', ...more }] });
const table = (more = {}) => ({ title: 'Cells', columns: [{ type: 'obs', key: 'n_counts', column: '' }], searchBuilderConfig: where(1), ...more });
const rows = { type: 'table', key: T, column: '' };
const inTable = (more = {}) => ({ partitionings: [{ source: rows, labels: { 'c:in': 'my T cells' } }], ...more });
const other = [/“my T cells” is made of other cells here/];
const says = (lines, wanted, why) => { assert.equal(lines.length, wanted.length, `${why}: ${lines.join(' | ')}`); wanted.forEach((re, i) => assert.match(lines[i], re)); };

test('a name on the cells in a table asks where the table shows others: its filter, its search, a formula below the filter, a table over it', () => {
    const over = (one, two, why, more = {}) => {
        says(names({ [T]: one, [G]: inTable(), ...more.was }, { [T]: two, [G]: inTable(), ...more.will }, G), other, why);
        assert.equal(given({ [T]: one, [G]: inTable(), ...more.was }, { [T]: two, [G]: inTable(), ...more.will }).get(G).asks, true);
    };
    over(table(), table({ searchBuilderConfig: where(5) }), 'filter');
    over(table({ searchText: 'a' }), table({ searchText: 'b' }), 'search');
    const formula = (text) => ({ columns: [{ type: 'computed', key: 'f', column: '', label: 'score', formula: { f: 'mean', of: [text] } }], searchBuilderConfig: where(1, { data: 'score', origData: 'computed_f_main' }) });
    over(table(formula('mean(CD3E)')), table(formula('mean(CD19)')), 'a formula under the filter');
    over(table({ tableFilter: T2 }), table({ tableFilter: T2 }), 'a table over the table', { was: { [T2]: table() }, will: { [T2]: table({ searchBuilderConfig: where(5) }) } });
    const set = { [C]: { mode: 'venn', sets: [{ source: rows, member: { levels: ['c:in'] }, name: 'my T cells' }] } };
    says(names({ [T]: table(), ...set }, { [T]: table({ searchBuilderConfig: where(5) }), ...set }, C), other, 'a set from a table');
    const count = { [C]: { x: { source: rows, labels: { 'c:in': 'my T cells' } } } };
    says(names({ [T]: table(), ...count }, { [T]: table({ searchBuilderConfig: where(5) }), ...count }, C), other, 'a bar of a count plot');
    const stat = { [T2]: { title: 'Stats', columns: [{ type: 'group-stat', key: G, column: '["c:in"]', stat: 'mean', layer: 'X', groupWas: ['in'], name: 'my T cells' }] }, [G]: { partitionings: [{ source: rows }] } };
    says(names({ [T]: table(), ...stat }, { [T]: table({ searchBuilderConfig: where(5) }), ...stat }, T2), other, 'a column of one group, over a grouping, over a table');
});

test('a section with a title over a table asks where the table shows other rows', () => {
    const plot = { cellAxis: LEIDEN, sections: [{ title: 'my genes', source: 'gene-table-1' }] };
    const genes = (v) => ({ title: 'Gene Table', columns: [], searchBuilderConfig: where(v) });
    const [line] = names({ 'gene-table-1': genes(1), [E]: plot }, { 'gene-table-1': genes(5), [E]: plot }, E);
    assert.match(line || '', /^“my genes” has other genes here: those its table shows now$/);
});

test('nothing asks where no name hangs on the filter, or where it says the same in another form', () => {
    const bare = { partitionings: [{ source: rows }] };
    assert.deepEqual(names({ [T]: table(), [G]: bare }, { [T]: table({ searchBuilderConfig: where(5) }), [G]: bare }, G), []);
    const plain = { partitionings: [{ source: LEIDEN, labels: { 'c:1': 'my T cells' } }], tableFilter: T };
    assert.deepEqual(names({ [T]: table(), [G]: plain }, { [T]: table({ searchBuilderConfig: where(5) }), [G]: plain }, G), [], 'a category is what it is, however many of its cells are shown');
    const back = table({ searchText: '', searchBuilderConfig: { criteria: [{ condition: '>', data: 'n_counts', origData: 'obs_n_counts_main', type: 'num', value: ['1'], value1: '1' }], logic: 'AND' }, pageLength: 50, order: [[1, 'asc']] });
    assert.deepEqual(names({ [T]: table(), [G]: inTable() }, { [T]: back, [G]: inTable() }, G), [], 'as the table writes it back');
    const shown = table({ columns: [...table().columns, LEIDEN] });
    assert.deepEqual(names({ [T]: table(), [G]: inTable() }, { [T]: shown, [G]: inTable() }, G), [], 'one more column that no condition reads');
});

test('the title of a panel that others read is a name: another one asks; a plot\'s title goes through', () => {
    const grouping = (title) => ({ ...(title ? { title } : {}), partitionings: [{ source: LEIDEN }] });
    says(names({ [G]: grouping('T cells') }, { [G]: grouping('B cells') }, G), [/^“T cells” is called “B cells” here$/], 'a grouping');
    says(names({ [T]: table({ title: 'T cells' }) }, { [T]: table({ title: 'B cells' }) }, T), [/^“T cells” is called “B cells” here$/], 'a table');
    says(names({ [T]: table({ title: 'Cell Table' }) }, { [T]: table({ title: 'T cells' }) }, T), [/^“Cell Table” is called “T cells” here$/], 'in place of AnnZarro\'s own');
    says(names({ [G]: grouping('Grouping 1') }, { [G]: grouping('Cell Grouping 2') }, G), [], 'AnnZarro\'s own for its own');
    assert.equal(given({ [G]: grouping('T cells') }, { [G]: grouping('B cells') }).get(G).asks, true);
    const { panels: [panel] } = diffViews(view({ [G]: grouping('T cells') }), { ...view({ [G]: grouping('B cells') }), origin: 'proposal' });
    assert.deepEqual(panel.changes.map((c) => c.label), ['“T cells” is called “B cells” here'], 'and is said once');
    assert.equal(given({ [P]: { title: 'One', x: LEIDEN } }, { [P]: { title: 'Two', x: LEIDEN } }).has(P), false);
});

test('a panel to read whose title reads like one that is there asks, whether it comes open or closed or as a set to add', () => {
    const mine = { title: 'T cells', genes: ['CD3E', 'CD4'] }, line = /^“T cells” is there already; this is another one, with other genes: \+ “CD19”, - “CD3E”$/;
    for (const title of ['T cells', ' t  CELLS ', 'T\u200bcells'.replace('\u200b', '\u200b '), 'Ｔ cells']) {
        const got = given({ [S]: mine }, { [S]: mine, [S2]: { title, genes: ['CD19', 'CD4'] } }).get(S2);
        assert.ok(got && got.asks, title);
        assert.match(got.names[0], line);
        const added = givenByHand({ ...view({ [S]: mine }), adds: true }, view({ [S2]: { title, genes: ['CD19', 'CD4'], _closed: true } }));
        assert.ok(added.get(S2)?.asks, `added: ${title}`);
        assert.equal(added.size, 1, 'what is there and not in the set is not said');
    }
    const asks = (one, two) => !!given(one, { ...one, ...two }).get(Object.keys(two)[0])?.asks;
    assert.ok(asks({ [T]: table({ title: 'T cells' }) }, { [T2]: table({ title: 'T cells', searchBuilderConfig: where(9) }) }), 'a table');
    assert.ok(asks({ [G]: { title: 'T cells', partitionings: [] } }, { [S2]: { title: 'T cells', genes: ['CD19'] } }), 'of another kind');
    assert.ok(asks({ [S]: mine }, { [S2]: mine }), 'the same genes too: they can be changed after');
    assert.ok(!asks({ [S]: mine }, { [S2]: { title: 'B cells', genes: ['CD19'] } }), 'another title');
    assert.ok(!asks({ [T]: table({ title: 'Cell Table' }) }, { [T2]: table({ title: 'Cell Table' }) }), 'a title AnnZarro gives');
    assert.ok(!asks({ [S]: mine }, { [P]: { title: 'T cells', x: LEIDEN } }), 'a plot is not read');
});

test('where a source moves to another panel, the line says what that one holds', () => {
    const score = (key) => ({ type: 'gene-score', key, column: '' });
    const base = { [S]: { title: 'T cells', genes: ['CD3E'] }, [S2]: { title: 'Т cells', genes: ['CD19', 'MS4A1', 'CD79A', 'CD22'] }, [G]: { title: 'Mine', partitionings: [{ source: LEIDEN }] }, [T]: table() };
    const line = (one, two) => diffViews(view({ ...base, [P]: { title: 'P', ...one } }), { ...view({ ...base, [P]: { title: 'P', ...two } }), origin: 'proposal' }).panels.find((p) => p.id === P).changes.map(changeText);
    assert.deepEqual(line({ color: score(S) }, { color: score(S2) }).filter((l) => l.startsWith('Color by')), ['Color by: T cells → Т cells (holds “CD19”, “MS4A1”, “CD79A” and 1 more)']);
    assert.ok(line({ color: score(S) }, { color: { type: 'cell-group', key: G, column: '' } }).some((l) => l.endsWith('(holds the groups of “leiden”)')));
    assert.ok(line({}, { tableFilter: T }).some((l) => /\(holds the rows where “n_counts > 1”\)$/.test(l)), line({}, { tableFilter: T }).join(' | '));
    assert.ok(!line({ color: score(S) }, { color: LEIDEN }).some((l) => l.includes('(holds')), 'a column is what its name says');
});
