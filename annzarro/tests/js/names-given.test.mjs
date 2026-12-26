/** What two views differ in of the names and colours given by hand (utils/names-given.js), in sentences, and which of them wait for a press. */
import test from 'node:test';
import assert from 'node:assert/strict';
import '../../../static/js/panels/registrations.js';
import { registerReferences } from '../../../static/js/utils/panel-references.js';
import { groupingReferences } from '../../../static/js/panels/cell-grouping/factors.js';
import { countReferences } from '../../../static/js/panels/cell-count/controls-model.js';
import { givenByHand, diffViews } from '../../../static/js/utils/view-diff.js';

registerReferences('cell-grouping', groupingReferences);
registerReferences('cell-count', countReferences);

const LEIDEN = { type: 'obs', key: 'leiden' }, OTHER = { type: 'obs', key: 'louvain' };
const G = 'cell-grouping-1', C = 'cell-count-1', T = 'gene-table-1';
const view = (panels) => ({ view: { layout: { hierarchy: Object.keys(panels).map((id) => ({ type: 'tile', id })), panelConfigs: Object.fromEntries(Object.entries(panels).map(([id, c]) => [id, { id, title: id, ...c }])) } } });
const group = (of, more) => ({ name: of, key: [`c:${of}`], ...more });
const grouping = (groups, factor = {}) => ({ partitionings: [{ source: LEIDEN, ...factor }], groupOverrides: groups });
const given = (was, will, more = {}) => givenByHand(was && { ...view(was), ...more }, view(will));
const names = (was, will, id = G) => given(was, will).get(id)?.names || [];

test('a name given, changed, swapped or taken away is said in words, whatever holds it', () => {
    const plain = { [G]: grouping([]) };
    assert.deepEqual(names(plain, { [G]: grouping([group('x', { label: 'z' }), group('z', { label: 'x' })]) }), ['“x” is called “z” here', '“z” is called “x” here']);
    const mine = { [G]: grouping([group('1', { label: 'B cells' })]) };
    assert.deepEqual(names(mine, { [G]: grouping([group('1', { label: 'T cells' })]) }), ['“1” is called “T cells” here, before “B cells”']);
    assert.deepEqual(names(mine, plain), ['“1” is no longer called “B cells”']);
    assert.deepEqual(names(mine, mine), []);
    assert.deepEqual(names(plain, { [G]: grouping([], { labels: { 'c:1': 'NK' } }) }), ['“1” is called “NK” here']);
    assert.deepEqual(names(null, mine), ['“1” is called “B cells” here'], 'an added panel brings its names');
    assert.deepEqual(names(plain, { [G]: grouping([group('1', { label: '1' })]) }), [], 'a name that repeats its own says nothing');
    assert.deepEqual(names(plain, { [G]: grouping([{ name: '1', key: ['c:2'], label: '1' }]) }), ['“2” is called “1” here'], 'the key says which group it is, not the text beside it');
});

test('a name that stays while what it stands on becomes another is said, at first and second hand', () => {
    const mine = grouping([group('1', { label: 'B cells' })]);
    const other = { ...mine, partitionings: [{ source: OTHER }] };
    assert.deepEqual(names({ [G]: mine }, { [G]: other }), ['“B cells” is made of other cells here']);
    const bins = (edges) => ({ partitionings: [{ source: { type: 'obs', key: 'age' }, binning: { method: 'manual', thresholds: edges } }], groupOverrides: [{ name: 'bin', key: ['bin:0'], label: 'young' }] });
    assert.deepEqual(names({ [G]: bins([10]) }, { [G]: bins([60]) }), ['“young” is made of other cells here']);
    const set = (levels) => ({ mode: 'venn', sets: [{ source: LEIDEN, member: { levels }, name: 'B cells' }] });
    const [line] = names({ [C]: set(['c:1']) }, { [C]: set(['c:2']) }, C);
    assert.match(line, /^“B cells” is made of other cells here: “.*2.*”, before “.*1.*”$/);
    // a count plot names a group of the grouping it reads
    const count = { x: { source: { type: 'cell-group', key: G }, labels: { 'g:["c:1"]': 'B cells' } } };
    assert.deepEqual(names({ [G]: grouping([]), [C]: count }, { [G]: { partitionings: [{ source: OTHER }] }, [C]: count }, C), ['“B cells” is made of other cells here']);
    const stat = (key) => ({ columns: [{ type: 'group-stat', key: G, column: `["c:${key}"]`, stat: 'mean', layer: 'X', groupWas: [key], name: 'B cells' }] });
    assert.match(names({ [T]: stat('1') }, { [T]: stat('2') }, T)[0], /^“B cells” is made of other cells here: “2: .*”, before “1: .*”$/);
    // a panel the view does not name stays, closed
    assert.deepEqual(names({ [G]: grouping([]), [C]: count }, { [G]: { partitionings: [{ source: OTHER }] } }, C), ['“B cells” is made of other cells here']);
});

test('a set or a column that goes takes its name with it: nothing is called otherwise', () => {
    const set = { source: LEIDEN, member: { levels: ['c:1'] }, name: 'B cells' }, bare = { source: LEIDEN, member: { levels: ['c:2'] } };
    assert.deepEqual(names({ [C]: { mode: 'venn', sets: [set, bare] } }, { [C]: { mode: 'venn', sets: [bare] } }, C), []);
    assert.match(names({ [C]: { mode: 'venn', sets: [set, bare] } }, { [C]: { mode: 'venn', sets: [{ ...set, name: undefined }, bare] } }, C)[0], /is no longer called “B cells”$/);
});

test('a colour goes through where nobody else has or had it, and asks where two groups would share or swap theirs', () => {
    const shown = () => new Map([['group ["c:1"]', '#ff0000'], ['group ["c:2"]', '#0000ff'], ['group ["c:3"]', '#00aa00']]);
    const of = (groups, was = []) => given({ [G]: grouping(was) }, { [G]: grouping(groups) }, { shown }).get(G);
    assert.deepEqual(of([group('1', { color: '#ffd700' })]), { names: [], colours: ['“1”: yellow #ffd700, was red #ff0000'], asks: false });
    assert.equal(of([group('1', { color: '#0000ff' })]).asks, true, 'as another one');
    assert.equal(of([group('1', { color: 'rgb(8, 8, 250)' })]).asks, true, 'nearly as another one, however it is written');
    assert.equal(of([group('1', { color: '#0000ff' }), group('2', { color: '#ff0000' })]).asks, true, 'a swap');
    assert.equal(of([group('1', { color: '#0000ff' }), group('2', { color: '#ffd700' })]).asks, true, 'one that another had');
    assert.equal(given({ [G]: grouping([]) }, { [G]: grouping([group('1', { color: '#ffd700' })]) }).get(G).asks, true, 'nobody knows what the others have');
});

test('another palette, or the same from another color on, gives a group the color another one had: it asks and says which', () => {
    const shown = () => new Map();
    const said = (id, was, will) => given({ [id]: was }, { [id]: will }, { shown }).get(id);
    const factor = (colors) => ({ partitionings: [{ source: LEIDEN, ...(colors ? { colors } : {}) }] });
    assert.deepEqual(said(G, factor(), factor({ start: 1 })), { names: [], colours: ['Palette of “leiden”: its own → its own from color 2'], asks: true });
    assert.deepEqual(said(G, factor({ palette: 'tab10' }), factor({ palette: 'tab20' })).colours, ['Palette of “leiden”: “tab10” → “tab20”']);
    assert.equal(said(G, factor(), { ...factor(), colors: { palette: 'tab20' } }).asks, true);
    const two = (by) => ({ partitionings: [{ source: LEIDEN }, { source: OTHER }], colors: { by } });
    assert.deepEqual(said(G, two(0), two(1)).colours, ['Groups colored by: factor 1 → factor 2']);
    assert.equal(said(C, { x: { source: LEIDEN } }, { x: { source: LEIDEN }, color: { palette: 'tab20' } }).asks, true);
    assert.equal(said('cell-plot-1', { color: LEIDEN }, { color: LEIDEN, categoryPalette: 'tab20' }).asks, true);
    assert.equal(said(G, factor({ start: 1 }), factor({ start: 1 })), undefined);
    assert.equal(given(null, { [G]: factor({ palette: 'tab20' }) }).size, 0, 'a panel that was not there has no colors to keep');
});

test('the genes of a list the user gave a title do not change without a press, whatever becomes of the title', () => {
    const S = 'gene-signature-1', list = (genes, title = 'My markers', down = []) => ({ title, genes, down });
    const said = (was, will) => given({ [S]: was }, { [S]: will }).get(S);
    assert.deepEqual(said(list(['CD3E', 'CD8A']), list(['CD3E', 'CD4'])).names, ['“My markers” has other genes here: + “CD4”, - “CD8A”']);
    assert.deepEqual(said(list(['A'], 'My markers', ['B']), list(['B'], 'My markers', ['A'])).names, ['“My markers” has other genes here: + “B”, - “A”; down + “A”, - “B”']);
    for (const title of ['My markers ', 'My\u200b markers', 'my markers', '\u041cy markers', 'NK markers', '']) {
        assert.equal(said(list(['A']), list(['B'], title))?.asks, true, JSON.stringify(title));
        assert.equal(said(list(['A']), list(['A'], title))?.asks, true, 'its title is a name');
    }
    assert.equal(said({ ...list(['A']), _closed: true }, { ...list(['B']), _closed: true }).asks, true, 'a closed panel the same');
    assert.equal(said(list(['A'], 'Gene Signature 2'), list(['B'], 'Gene Signature 3')), undefined, 'a title AnnZarro made says nothing of the genes');
    assert.deepEqual(said(list(['A'], 'Gene Signature 2'), list(['A'])).names, ['“Gene Signature 2” is called “My markers” here']);
    assert.deepEqual(said(list(['A']), list(['B'], 'Gene Signature 2')).names, ['“My markers” is called “Gene Signature 2” here, and has other genes: + “B”, - “A”']);
    assert.equal(given({}, { [S]: list(['A']) }).size, 0, 'a panel that was not there comes with its title');
    assert.match(said(list(['A']), list(Array.from({ length: 12 }, (_, i) => `G${i}`))).names[0], /\+ “G0”, “G1”, .* and 7 more, - “A”$/);
});

test('the sections of a Cell-Gene Plot with a title of the user keep their genes and their titles', () => {
    const [S, T, P] = ['gene-signature-1', 'gene-signature-2', 'cell-gene-1'];
    const lists = { [S]: { title: 'Gene Signature 1', genes: ['CD3E'] }, [T]: { title: 'Gene Signature 2', genes: ['CD19'] } };
    const plot = (...of) => ({ mode: 'dot', cellAxis: LEIDEN, sections: of.map(([source, title]) => ({ source, rows: 'genes', ...(title ? { title } : {}) })) });
    const said = (was, will, after = lists) => given({ ...lists, [P]: plot(...was) }, { ...after, [P]: plot(...will) }).get(P)?.names;
    const own = [[S, 'T cells'], [T, 'B cells']];
    assert.deepEqual(said(own, own, { ...lists, [S]: { title: 'Gene Signature 1', genes: ['CD4'] } }), ['“T cells” has other genes here: + “CD4”, - “CD3E”']);
    assert.deepEqual(said(own, [[T, 'B cells'], [S, 'T cells']]), undefined, 'the same in another order');
    assert.equal(said(own, [[S, 'B cells'], [T, 'T cells']]).length, 2, 'the titles swapped');
    assert.deepEqual(said([[S, 'T cells']], [[T, 'T cells'], [S, 'T cells']]), ['A section “T cells” is added here: + “CD19”']);
    assert.deepEqual(said([[S, 'T cells']], [[S, 't cells']]), ['“T cells” is called “t cells” here']);
    assert.deepEqual(said([[S, 'T cells']], [[T, '\u0422 cells']]), ['“T cells” is called “\u0422 cells” here, and has other genes: + “CD19”, - “CD3E”']);
    assert.deepEqual(said(own, [own[0]]), ['The section “B cells” is not here']);
    assert.equal(said([[S], [T]], [[T], [T]]), undefined, 'no section with a title of its own');
    assert.deepEqual(said([[S]], [[S, 'T cells']]), ['A section without a title is called “T cells” here']);
    // a section without one shows the title of its signature: a second signature of the same title does not take its place
    const twice = { [S]: { title: 'My markers', genes: ['CD3E'] }, [T]: { title: 'My markers', genes: ['CD19'] } };
    const showing = (id) => given({ ...twice, [P]: plot([S]) }, { ...twice, [P]: plot([id]) }).get(P);
    assert.deepEqual([showing(S), showing(T).asks], [undefined, true]);
});

test('no walk of three steps that nobody was asked about puts a name of the user on something else', () => {
    const [S, N, P, Q] = ['gene-signature-1', 'gene-signature-2', 'cell-gene-1', 'cell-gene-2'];
    const set = (level, name) => ({ source: LEIDEN, member: { levels: [`c:${level}`] }, ...(name ? { name } : {}) });
    const stat = (key, name) => ({ type: 'group-stat', key: G, column: `["c:${key}"]`, stat: 'mean', layer: 'X', groupWas: [key], ...(name ? { name } : {}) });
    const plot = (...sections) => ({ mode: 'dot', cellAxis: LEIDEN, sections });
    const start = {
        [G]: { partitionings: [{ source: LEIDEN, labels: { 'c:2': 'NK' } }], groupOverrides: [group('1', { label: 'B cells' })] },
        [C]: { mode: 'venn', sets: [set(1, 'My set'), set(2)] }, [T]: { columns: [stat('1', 'My column'), stat('2')] },
        [S]: { title: 'My markers', genes: ['CD3E'] }, [P]: plot({ source: S, title: 'T cells' }), [Q]: plot({ source: S }),
    };
    /** What each name stands on, read from the view by itself and not by the code under test. */
    const standing = (v) => {
        const out = [], put = (name, on) => { if (name) out.push(`${name} = ${JSON.stringify(on)}`); }, factor = v[G].partitionings[0];
        for (const o of v[G].groupOverrides) put(o.label, [o.key, factor.source.key]);
        for (const [level, name] of Object.entries(factor.labels || {})) put(name, [level, factor.source.key]);
        for (const s of v[C].sets) put(s.name, [s.source.key, s.member.levels]);
        for (const c of v[T].columns) put(c.name, [c.column, factor.source.key]);
        put(v[S].title, v[S].genes);
        for (const id of [P, Q]) for (const s of v[id].sections) put(`section ${s.title || v[s.source].title}`, v[s.source].genes);
        return out;
    };
    const first = standing(start), mine = ['B cells', 'NK', 'My set', 'My column', 'My markers', 'section T cells', 'section My markers'];
    const on = (edit) => (v) => { const next = structuredClone(v); edit(next); return next; };
    const steps = [
        ...['B cells', 'T cells', undefined].flatMap((label) => ['1', '2'].map((of) => on((v) => { v[G].groupOverrides = label ? [group(of, { label })] : []; }))),
        ...[{}, { 'c:1': 'NK' }, { 'c:2': 'NK' }].map((labels) => on((v) => { v[G].partitionings[0].labels = labels; })),
        ...[LEIDEN, OTHER].map((source) => on((v) => { v[G].partitionings[0].source = source; })),
        ...[[], [set(1)], [set(2)], [set(1, 'My set')], [set(2, 'My set')], [set(1, 'Another')]].map((sets) => on((v) => { v[C].sets = sets; })),
        ...[[], [stat('1')], [stat('2')], [stat('1', 'My column')], [stat('2', 'My column')]].map((columns) => on((v) => { v[T].columns = columns; })),
        ...['My markers', 'my markers', 'Gene Signature 1', undefined].map((title) => on((v) => { v[S].title = title; })),
        ...[['CD3E'], ['CD19']].map((genes) => on((v) => { v[S].genes = genes; })),
        ...['My markers', 'T cells', undefined].map((title) => on((v) => { v[N] = { title, genes: ['CD19'] }; })),
        ...[P, Q].flatMap((id) => [S, N].flatMap((source) => ['T cells', 'My markers', undefined].map((title) => on((v) => { if (v[source]) v[id].sections = [{ source, ...(title ? { title } : {}) }]; })))),
        ...[P, Q].map((id) => on((v) => { v[id].sections = []; })),
    ];
    const reached = new Map([[JSON.stringify(start), []]]);
    let edge = [start];
    for (let n = 0; n < 3; n++) {
        const next = [];
        for (const v of edge) steps.forEach((step, i) => {
            const to = step(v), text = JSON.stringify(to);
            if (reached.has(text) || [...given(v, to).values()].some((g) => g.asks)) return;
            reached.set(text, [...reached.get(JSON.stringify(v)), i]);
            next.push(to);
        });
        edge = next;
    }
    assert.ok(reached.size > 10, `${reached.size} views reached`);
    for (const [text, way] of reached) {
        const wrong = standing(JSON.parse(text)).filter((line) => mine.includes(line.split(' = ')[0]) && !first.includes(line));
        assert.deepEqual(wrong, [], `steps ${way.join()}`);
    }
});

test('what a line of a name or a palette says is not said again as a setting', () => {
    const lines = (id, was, will) => diffViews(view({ [id]: was }), { ...view({ [id]: will }), origin: 'proposal' }).panels[0].changes.map((c) => c.label);
    const palette = (start) => ({ partitionings: [{ source: LEIDEN, ...(start ? { colors: { start } } : {}) }] });
    assert.deepEqual(lines(G, palette(0), palette(1)), ['Palette of “leiden”: its own → its own from color 2']);
    const plot = (more) => ({ x: LEIDEN, y: LEIDEN, color: LEIDEN, ...more });
    assert.deepEqual(lines('cell-plot-1', plot(), plot({ categoryPalette: 'tab20' })).length, 1);
    const list = (title, genes) => ({ title, genes });
    assert.deepEqual(lines('gene-signature-1', list('My markers', ['A']), list('NK', ['B'])), ['“My markers” is called “NK” here, and has other genes: + “B”, - “A”']);
    assert.deepEqual(lines('gene-signature-1', list('Gene Signature 1', ['A']), list('Gene Signature 1', ['B'])), ['Up genes'], 'and its genes are told where no name is');
});

test('the first name of a grouping, and the last one gone, are told once: as the name', () => {
    const none = grouping([]), one = grouping([group('x', { label: 'z' })]);
    delete none.groupOverrides;
    const lines = (was, will) => diffViews(view({ [G]: was }), { ...view({ [G]: will }), origin: 'proposal' }).panels[0].changes.map((c) => c.label);
    assert.deepEqual(lines(none, one), ['“x” is called “z” here']);
    assert.deepEqual(lines(one, none), ['“x” is no longer called “z”']);
});

test('the card and the lines name it first, and no sum stands for it', () => {
    const live = { ...view({ [G]: { ...grouping([]), separator: '-' } }) }, next = { ...view({ [G]: { ...grouping([group('x', { label: 'z' })]), visible: { mode: 'except', keys: [['c:1']] } } }), origin: 'proposal' };
    const [panel] = diffViews(live, next).panels;
    assert.equal(panel.changes[0].label, '“x” is called “z” here');
    assert.ok(!JSON.stringify(panel.changes).match(/custom|groupOverrides/), JSON.stringify(panel.changes));
});

test('a name is quoted, one line and cut: it cannot run on as words of the page', () => {
    const [line] = names({ [G]: grouping([]) }, { [G]: grouping([group('1', { label: `a” is what it was.\n${'x'.repeat(200)}` })]) });
    assert.ok(line.length < 100 && !line.includes('\n') && line.endsWith('” here') && line.match(/”/g).length === 2, line);
});
