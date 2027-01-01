/**
 * G9c: what the group grid of a Cell Grouping shows, without a page (panels/cell-grouping/group-rows.js): the rows
 * (colour, name, cells, share, the small mark), the search, the cross-table of two factors, and the CSV, whose columns
 * are the grid's (GRP-18).
 *
 * Run:  node --test annzarro/tests/js/group-rows.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const M = await import('../../../static/js/panels/cell-grouping/group-rows.js');

const REPLY = {
    n_shown: 100, n_grouped: 96,
    partitionings: [
        { kind: 'categorical', levels: ['c:B', 'c:T'], counts: [60, 36] },
        { kind: 'categorical', levels: ['c:old', 'c:young', 'c:mid'], counts: [50, 40, 6] }],
    groups: [{ key: ['c:B', 'c:old'], n: 40 }, { key: ['c:B', 'c:young'], n: 20 },
        { key: ['c:T', 'c:old'], n: 10 }, { key: ['c:T', 'c:young'], n: 20 }, { key: ['c:T', 'c:mid'], n: 6 }]
};
const NAMES = ['B | old', 'B | young', 'T | old', 'T | young', 'T | mid'];
const COLORS = ['#111111', '#222222', '#333333', '#444444', '#555555'];
const SMALL = { threshold: 10, mode: 'keep' };

/** A CSV text as rows of fields (RFC 4180: quoted fields, doubled quotes, line breaks inside quotes). */
function parseCsv(text) {
    const rows = [];
    let row = [], field = '', quoted = false;
    for (let i = 0; i < text.length; i++) {
        const ch = text[i];
        if (quoted) {
            if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; } else if (ch === '"') quoted = false; else field += ch;
        } else if (ch === '"') quoted = true;
        else if (ch === ',') { row.push(field); field = ''; } else if (ch === '\n') { row.push(field); rows.push(row); row = []; field = ''; } else field += ch;
    }
    return rows;
}

test('a row has colour, name, cells, share and a small mark; the mark is a count under the threshold', () => {
    const rows = M.groupRows({ reply: REPLY, names: NAMES, colors: COLORS, small: SMALL });
    assert.equal(rows.length, 5);
    assert.deepEqual(rows[0], { index: 0, key: ['c:B', 'c:old'], keyText: 'c:B\u0001c:old', name: 'B | old', color: '#111111', n: 40, share: 0.4, small: false });
    assert.equal(rows[4].small, true, '6 cells is under 10');
    assert.equal(rows[2].small, false, '10 cells is not under 10');
    assert.equal(M.groupRows({ reply: REPLY, names: NAMES, colors: COLORS, small: { threshold: 7, mode: 'keep' } })[4].small, true);
    assert.equal(M.groupRows({ reply: REPLY, names: NAMES, colors: COLORS, small: { threshold: 6, mode: 'keep' } })[4].small, false);
});

test('the share is of the cells shown, to one decimal, and a tiny share is not 0', () => {
    assert.equal(M.shareText(0.0756), '7.6%');
    assert.equal(M.shareText(1), '100%');
    assert.equal(M.shareText(0.00001), '<0.1%');
    assert.equal(M.shareText(0), '0%');
});

test('the search keeps the groups whose name has the text, in any case, and keeps their order', () => {
    const rows = M.groupRows({ reply: REPLY, names: NAMES, colors: COLORS, small: SMALL });
    assert.deepEqual(M.filterRows(rows, 't |').map((r) => r.name), ['T | old', 'T | young', 'T | mid']);
    assert.equal(M.filterRows(rows, '').length, 5);
    assert.equal(M.filterRows(rows, '  ').length, 5);
    assert.equal(M.filterRows(rows, 'zzz').length, 0);
});

test('a cross-table of two factors: the first one down, the second across, counts, a muted 0 where nothing is', () => {
    const cross = M.crossTable({ reply: REPLY, levelName: (i, id) => id.slice(2) });
    assert.deepEqual(cross.rows.map((r) => r.label), ['B', 'T']);
    assert.deepEqual(cross.cols.map((c) => c.label), ['old', 'young', 'mid']);
    assert.equal(cross.count(0, 0), 40);
    assert.equal(cross.count(1, 2), 6);
    assert.equal(cross.count(0, 2), 0, 'B and mid hold no cell');
    assert.equal(cross.holds, 5);
    assert.equal(cross.combinations, 6);
    assert.equal(cross.text, '5 of 6 combinations hold cells.');
});

test('a cross-table needs exactly two factors', () => {
    assert.equal(M.crossTable({ reply: { ...REPLY, partitionings: [REPLY.partitionings[0]] }, levelName: (i, id) => id }), null);
    assert.equal(M.crossTable({ reply: { ...REPLY, partitionings: [...REPLY.partitionings, REPLY.partitionings[0]] }, levelName: (i, id) => id }), null);
});

test('a collected small group is not a combination', () => {
    const reply = { ...REPLY, groups: [...REPLY.groups, { key: ['@small'], n: 3 }] };
    const cross = M.crossTable({ reply, levelName: (i, id) => id });
    assert.equal(cross.holds, 5);
});

test('a cross-table of 2,000 groups holds what the groups hold, not the product of its levels', () => {
    const levels = Array.from({ length: 2000 }, (_, i) => `c:L${i}`);
    const reply = { n_shown: 2000, partitionings: [{ levels }, { levels }], groups: levels.map((id) => ({ key: [id, id], n: 1 })) };
    const cross = M.crossTable({ reply, levelName: (i, id) => id });
    assert.equal(cross.combinations, 4000000);
    assert.equal(cross.holds, 2000);
    assert.equal(cross.count(1999, 1999), 1);
    assert.equal(cross.count(1999, 0), 0);
});

test('the list grid\'s columns, and the CSV that has exactly them after the key', () => {
    const rows = M.groupRows({ reply: REPLY, names: NAMES, colors: COLORS, small: SMALL });
    const columns = M.listColumns();
    assert.deepEqual(columns.map((c) => c.header), ['Name', 'Cells', 'Share'], 'no column for a focused gene');
    const csv = M.listCsv({ rows, columns });
    const lines = csv.trimEnd().split('\n');
    assert.equal(lines[0], 'Key,Name,Cells,Share,Shown');
    assert.equal(lines.length, 6);
    assert.equal(lines[1], '"[""c:B"",""c:old""]",B | old,40,40%,yes', 'the key is the typed ids as JSON; the share is a percent');
});

test('a group name that starts like a formula is written exactly as the panel shows it; the key and the headers stay as they were', () => {
    const reply = { n_shown: 3, partitionings: [{ levels: ['c:=1+1', 'c:+/+', 'c:-ve'] }], groups: [{ key: ['c:=1+1'], n: 1 }, { key: ['c:+/+'], n: 1 }, { key: ['c:-ve'], n: 1 }] };
    const names = ['=1+1', '+/+', '-ve'];
    const rows = M.groupRows({ reply, names, colors: ['#000000', '#000000', '#000000'], small: SMALL });
    const lines = M.listCsv({ rows, columns: M.listColumns() }).split('\n');
    assert.deepEqual(lines.slice(1, 4).map((l) => l.split(',').slice(-4)[0]), names, 'no apostrophe before = + - @');
    assert.equal(lines[0], 'Key,Name,Cells,Share,Shown');
});

test('every name in the list CSV is the name of its row, whatever it holds (comma, quote, line break, formula start)', () => {
    const odd = ['a, b', 'say "hi"', 'two\nlines', '@home', '-', '  padded  ', '=x'];
    const reply = { n_shown: odd.length, partitionings: [{ levels: odd.map((n) => `c:${n}`) }], groups: odd.map((n) => ({ key: [`c:${n}`], n: 1 })) };
    const rows = M.groupRows({ reply, names: odd, colors: odd.map(() => '#000000'), small: SMALL });
    const back = parseCsv(M.listCsv({ rows, columns: M.listColumns() }));
    assert.deepEqual(back.slice(1).map((r) => r[1]), rows.map((r) => r.name));
});

test('the cross-table CSV has the names the grid draws: the corner, the rows and the columns, formula-like ones included', () => {
    const cross = M.crossTable({ reply: REPLY, levelName: (i, id) => ({ 'c:B': '-B', 'c:T': '+T', 'c:old': '@old', 'c:young': '=young', 'c:mid': 'mid' })[id] });
    const back = parseCsv(M.crossCsv(cross, ['-factor', 'age']));
    assert.deepEqual(back[0], ['-factor', '@old', '=young', 'mid']);
    assert.deepEqual(back.slice(1).map((r) => r[0]), ['-B', '+T']);
});

test('the cross-table CSV is the table: the first factor down, the second across', () => {
    const cross = M.crossTable({ reply: REPLY, levelName: (i, id) => id.slice(2) });
    assert.equal(M.crossCsv(cross, ['cell_type', 'age']), 'cell_type,old,young,mid\nB,40,20,0\nT,10,20,6\n');
});

test('the reasons a cell is in no group are rows of their own', () => {
    const rows = M.reasonRows(['78 have no value for Cd3e', '5 small groups (under 10 cells) are hidden']);
    assert.deepEqual(rows.map((r) => r.name), ['78 have no value for Cd3e', '5 small groups (under 10 cells) are hidden']);
    assert.equal(rows.length, 2);
});


test('a cross-table column is as wide as its longest name needs, between the number width and a cap', async () => {
    const { crossColumnWidth } = await import('../../../static/js/panels/cell-grouping/group-rows.js');
    assert.equal(crossColumnWidth([{ label: 'B' }, { label: 'T' }]), 84, 'short names keep the number width');
    assert.equal(crossColumnWidth([]), 84);
    const long = crossColumnWidth([{ label: 'kompot_da_Young_to_Old_lfc < -1' }, { label: 'kompot_da_Young_to_Old_lfc >= 1' }]);
    assert.ok(long > 200 && long <= 280, `a default bin name fits: ${long}`);
    assert.equal(crossColumnWidth([{ label: 'x'.repeat(200) }]), 280, 'capped: a longer name is cut and its title says it');
});

// --- the order of the groups (0.8.2, category-order-ux-082.md 2.3, 2.4): rows in display order, empty groups, marks, moves ---

const ORDER = await import('../../../static/js/utils/grouping-order.js');
const CG = await import('../../../static/js/utils/cell-grouping.js');
const GC = await import('../../../static/js/utils/grouping-colours.js');

function ordered(raw, parts, groups) {
    const recipe = CG.normalizeGrouping({ version: 1, ...raw }).recipe;
    const reply = { n_shown: groups.reduce((s, [, n]) => s + n, 0), partitionings: parts.map((p) => ({ counts: p.levels.map(() => null), ...p })),
        groups: groups.map(([key, n]) => ({ key, n })) };
    const generated = CG.generatedGroupNames(recipe, reply);
    const names = CG.groupNames(recipe, reply);
    const colours = GC.groupingColours(recipe, reply, generated);
    const ord = ORDER.groupingOrder(recipe, reply, names, { generated, colours });
    const rows = M.orderedRows({ reply, names, colors: colours.groups, small: { threshold: 10, mode: 'keep' }, generated, ord, grey: '#969696' });
    return { recipe, reply, ord, rows };
}
const obs = (key) => ({ source: { type: 'obs', key } });

test('the CSV lists a group that is off with Shown no, its cells and no share; the shares of the groups that are on sum to 1', () => {
    const make = (entries) => ordered({ partitionings: [obs('x')], ...(entries ? { groupOverrides: entries } : {}) },
        [{ levels: ['c:B', 'c:T', 'c:U'] }], [[['c:B'], 40], [['c:T'], 12], [['c:U'], 8]]).rows;
    const on = make(null);
    const off = make([{ name: 'T', key: ['c:T'], off: true }]);
    assert.ok(Math.abs(on.reduce((sum, r) => sum + r.share, 0) - 1) < 1e-12);
    const shares = off.filter((r) => !r.off).map((r) => r.share);
    assert.deepEqual(shares, [40 / 48, 8 / 48], 'over the cells of the groups that are on');
    assert.ok(Math.abs(shares.reduce((a, b) => a + b, 0) - 1) < 1e-12, 'they sum to 1');
    const t = off.find((r) => r.off);
    assert.deepEqual([t.n, t.share], [12, null], 'its cells stay, its share is empty');
    const lines = M.listCsv({ rows: off, columns: M.listColumns() }).trimEnd().split('\n');
    assert.equal(lines.length, 4, 'every group is a line');
    assert.equal(lines[2], '"[""c:T""]",T,12,,no', 'Shown no, its cells, an empty share');
    assert.ok(lines[1].endsWith(',83.33%,yes'), lines[1]);
});

test('the CSV writes no share of 0% beside cells: under 0.005% it has two digits', () => {
    const { rows } = ordered({ partitionings: [obs('x')] }, [{ levels: ['c:B', 'c:T', 'c:U'] }], [[['c:B'], 999900], [['c:T'], 99], [['c:U'], 1]]);
    const shares = M.listCsv({ rows, columns: M.listColumns() }).trimEnd().split('\n').slice(1).map((l) => l.split(',').slice(-3));
    assert.deepEqual(shares, [['999900', '99.99%', 'yes'], ['99', '0.01%', 'yes'], ['1', '0.0001%', 'yes']]);
});

test('orderedRows: display order, the groups with 0 cells among them, presence and origin, each row\'s place', () => {
    const { rows } = ordered({ partitionings: [obs('x')], order: { mode: 'manual', anchors: [{ key: ['c:Gone'], after: null }, { key: ['c:B'], after: ['c:Gone'] }] },
        groupOverrides: [{ name: 'T', key: ['c:T'], label: 'Tee' }, { name: 'Kept', key: ['c:Kept'], label: 'Kept one', color: '#112233' }] },
    [{ levels: ['c:B', 'c:T'] }], [[['c:B'], 40], [['c:T'], 12]]);
    assert.deepEqual(rows.map((r) => r.name), ['Gone', 'B', 'Tee', 'Kept one']);
    assert.deepEqual(rows.map((r) => r.empty), [true, false, false, true]);
    assert.deepEqual(rows.map((r) => r.position), [0, 1, 2, 3]);
    assert.deepEqual(rows.map((r) => r.n), [0, 40, 12, 0]);
    assert.deepEqual(rows.map((r) => r.share), [null, 40 / 52, 12 / 52, null]);
    assert.deepEqual(rows.map((r) => r.origin), ['custom', 'custom', 'custom', 'custom'], 'two origins: nothing saved, or something saved');
    assert.equal(rows[0].color, '#969696', 'a group with no colour is grey');
    assert.equal(rows[3].color, '#112233');
    assert.equal(rows[1].index, 0);
    assert.equal(rows[0].index, -1);
    assert.equal(rows[2].generated, 'T');
    assert.equal(rows[1].collected, false);
});

test('orderedRows: a moved group says where it was put, a frozen one says nothing of it, and no row is unlisted or separated', () => {
    const { rows } = ordered({ partitionings: [obs('x')], order: { mode: 'manual', anchors: [{ key: ['c:C'], after: null }, { key: ['c:B'], after: ['c:Gone'] },
        { key: ['c:A'], after: ['c:C'], pin: true }, { key: ['c:Z'], last: true }] } },
    [{ levels: ['c:A', 'c:B', 'c:C'] }], [[['c:A'], 30], [['c:B'], 20], [['c:C'], 20], [['@small'], 3]]);
    assert.deepEqual(rows.map((r) => r.keyText), ['c:C', 'c:A', 'c:B', 'c:Z', '@small']);
    assert.deepEqual(rows.map((r) => (r.place ? r.place.kind : null)), ['first', 'after', 'missing', 'last', null]);
    assert.deepEqual(rows[1].place, { kind: 'after', name: 'C', pin: true });
    assert.deepEqual(rows[2].place, { kind: 'missing', name: 'Gone' });
    assert.ok(rows.every((r) => !('unlisted' in r) && !('unlistedFirst' in r)));
    assert.equal(rows[4].collected, true);
    const none = ordered({ partitionings: [obs('x')] }, [{ levels: ['c:A'] }], [[['c:A'], 30]]).rows;
    assert.ok(none.every((r) => !r.place), 'no anchor, no place');
});

test('footCounts: custom and groups with 0 cells; the collected group is not counted; an entry with a key counts as custom', () => {
    const { rows } = ordered({ partitionings: [obs('x')], order: { mode: 'manual', anchors: [{ key: ['c:Gone'], after: null }] },
        groupOverrides: [{ name: 'A', key: ['c:A'], label: 'a' }, { name: 'K', key: ['c:K'], label: 'k' }] },
    [{ levels: ['c:A', 'c:B'] }], [[['c:A'], 30], [['c:B'], 20], [['@small'], 3]]);
    assert.deepEqual(M.footCounts(rows), { custom: 3, off: 0, empty: 2 });
    assert.deepEqual(M.footCounts(ordered({ partitionings: [obs('x')] }, [{ levels: ['c:A'] }], [[['c:A'], 30]]).rows), { custom: 0, off: 0, empty: 0 });
});

test('moveTarget: a step, an end or a position; the group stays when there is nowhere to go; the collected group has no place', () => {
    const { ord } = ordered({ partitionings: [obs('x')] }, [{ levels: ['c:A', 'c:B', 'c:C', 'c:D'] }],
        [[['c:A'], 9], [['c:B'], 9], [['c:C'], 9], [['c:D'], 9], [['@small'], 1]]);
    const t = (key, how) => M.moveTarget(ord.all, [key], how);
    assert.deepEqual(t('c:B', 'up'), { before: ['c:A'], to: 1, of: 4 });
    assert.deepEqual(t('c:B', 'down'), { before: ['c:D'], to: 3, of: 4 });
    assert.deepEqual(t('c:C', 'down'), { before: null, to: 4, of: 4 });
    assert.deepEqual(t('c:D', 'top'), { before: ['c:A'], to: 1, of: 4 });
    assert.deepEqual(t('c:A', 'bottom'), { before: null, to: 4, of: 4 });
    assert.deepEqual(t('c:A', 3), { before: ['c:D'], to: 3, of: 4 });
    assert.deepEqual(t('c:D', 1), { before: ['c:A'], to: 1, of: 4 });
    assert.deepEqual(t('c:A', 99), { before: null, to: 4, of: 4 }, 'a number past the end snaps to the end');
    assert.deepEqual(t('c:A', -5), null, 'a number before the start snaps to the start, where it already is');
    assert.equal(t('c:A', 'up'), null);
    assert.equal(t('c:D', 'down'), null);
    assert.equal(t('c:B', 2), null);
    assert.equal(M.moveTarget(ord.all, ['@small'], 'up'), null);
});

test('the cross-table follows each factor\'s order when it is given', () => {
    const cross = M.crossTable({ reply: REPLY, levelName: (i, id) => id.slice(2), levelOrder: [['c:T', 'c:B'], ['c:mid', 'c:young', 'c:old']] });
    assert.deepEqual(cross.rows.map((r) => r.label), ['T', 'B']);
    assert.deepEqual(cross.cols.map((c) => c.label), ['mid', 'young', 'old']);
    assert.equal(cross.count(0, 0), 6);
    assert.equal(cross.count(1, 2), 40);
    assert.equal(cross.text, '5 of 6 combinations hold cells.');
});

// --- extension points: a row's decor, the foot line and the menus are lists built in one place each ---

test('rowDecor: classes, the mark and the title come from the row; an unknown field is ignored', () => {
    const { rows } = ordered({ partitionings: [obs('x')], order: { mode: 'manual', anchors: [{ key: ['c:Gone'], after: null }, { key: ['c:B'], after: ['c:Gone'] }, { key: ['c:U'], after: ['c:B'], pin: true }] },
        groupOverrides: [{ name: 'T', key: ['c:T'], label: 'Tee' }, { name: 'Kept', key: ['c:Kept'], label: 'Kept one' }] },
    [{ levels: ['c:B', 'c:T', 'c:U'] }], [[['c:B'], 40], [['c:T'], 12], [['c:U'], 8]]);
    const ctx = { total: rows.length, shown: M.shareText };
    const by = Object.fromEntries(rows.map((r) => [r.name, M.rowDecor({ ...r, laterField: true, laterCount: 3 }, ctx)]));
    assert.deepEqual(by.Gone.classes, { 'cgg-row--empty': true, 'cgg-row--off': false, 'cgg-row--dragging': false, 'cgg-row--moved': false });
    assert.equal(by.Gone.title, 'Gone: 0 cells; position 1 of 5 Custom: position (first).');
    assert.deepEqual(by.Gone.mark, { kind: 'custom', saved: 'position (first)' });
    assert.ok(by.B.title.endsWith("Custom: position (after 'Gone')."), by.B.title);
    assert.ok(by.U.title.endsWith("Custom: position (after 'B')."), 'a pinned place is listed with its place (0.8.2: a partly custom row shows which part is missing)');
    assert.deepEqual(by['Kept one'].mark, { kind: 'custom', saved: 'name' }, 'one mark for every custom group');
    assert.deepEqual(by.Tee.mark, { kind: 'custom', saved: 'name' });
    assert.ok(by.Tee.title.endsWith('Custom: name.') || by.Tee.title.includes('Custom: name.'));
    const T = rows.find((r) => r.name === 'Tee');
    assert.equal(M.rowDecor(T, { ...ctx, moved: T.keyText }).classes['cgg-row--moved'], true);
    assert.equal(M.rowDecor(T, { ...ctx, dragging: T.keyText }).classes['cgg-row--dragging'], true);
});

test('an off row: its class, its mark, its title and the foot count; an inner grouping says where it is off', () => {
    const { rows } = ordered({ partitionings: [obs('x')], groupOverrides: [{ name: 'T', key: ['c:T'], off: true }, { name: 'U', key: ['c:U'], label: 'Uu' }] },
        [{ levels: ['c:B', 'c:T', 'c:U'] }], [[['c:B'], 40], [['c:T'], 12], [['c:U'], 8]]);
    const ctx = { total: rows.length, shown: M.shareText };
    const by = Object.fromEntries(rows.map((r) => [r.name, M.rowDecor(r, ctx)]));
    assert.equal(by.T.classes['cgg-row--off'], true);
    assert.equal('offMark' in by.T, false, 'the off mark is the eye now (eyeState)');
    // off is not custom (operator, 2026-12-01): T is only off, U is custom by its name
    assert.equal(by.T.title, 'T: off, 12 cells left out of plots, counts and every rest; position 2 of 3');
    assert.equal(by.B.classes['cgg-row--off'], false);
    assert.deepEqual(M.footCounts(rows), { custom: 1, off: 1, empty: 0 });
    assert.deepEqual(M.footItems(rows).map((i) => [i.id, i.count, i.text]), [['custom', 1, '1 custom'], ['off', 1, '1 off']]);
    const inner = M.rowDecor({ ...rows[0], off: true, offBy: ['Cell types'] }, ctx);
    assert.ok(inner.title.endsWith("Off in 'Cell types'. Turn it on there."), inner.title);
});

test('footItems: one item per kind of group with a count, none at zero (custom and 0 cells)', () => {
    const { rows } = ordered({ partitionings: [obs('x')], order: { mode: 'manual', anchors: [{ key: ['c:Gone'], after: null }] },
        groupOverrides: [{ name: 'A', key: ['c:A'], label: 'a' }, { name: 'K', key: ['c:K'], label: 'k' }] },
    [{ levels: ['c:A', 'c:B'] }], [[['c:A'], 30], [['c:B'], 20]]);
    assert.deepEqual(M.footItems(rows).map((i) => [i.id, i.count, i.mark]), [['custom', 3, 'custom'], ['empty', 2, null]]);
    assert.equal(M.footItems(rows)[1].text, '2 with 0 cells');
    assert.equal(M.footItems(rows)[0].text, '3 custom');
    assert.deepEqual(M.footItems(ordered({ partitionings: [obs('x')] }, [{ levels: ['c:A'] }], [[['c:A'], 3]]).rows), []);
});

// ---- where a drag puts a row (drag-placement-fix-082.md 4.1) ----
// Operator, 2026-11-30: "i still struggle moving the middle group of "Direction" to the top position (no matter the current order) by drag
// and drop, and moving the top group to the middle sometimes does not work, and somtimes even places it in the last of the 3 positions."

test('a drop takes the position of the row under the pointer, at every y of the row', () => {
    for (let count = 1; count <= 6; count++) {
        for (let from = 0; from < count; from++) {
            for (let y = -2 * 28; y <= count * 28 + 56; y++) {
                const got = M.dropSlot({ y, rowHeight: 28, count, from });
                const row = Math.min(count - 1, Math.max(0, Math.floor(y / 28)));
                if (row === from) { assert.equal(got, null, `count ${count} from ${from} y ${y}: the dragged row's own height does nothing`); continue; }
                assert.deepEqual(got, { to: row, line: row < from ? row : row + 1 }, `count ${count} from ${from} y ${y}`);
            }
        }
    }
});

test('a drop on a row of a bad index does nothing', () => {
    for (const from of [-1, 3, 4, NaN, undefined]) assert.equal(M.dropSlot({ y: 10, rowHeight: 28, count: 3, from }), null);
});

// ---------------------------------------------------------------------------------------------- records no row has (0.8.2)

test('missingRows: one row per saved record no row has, with the words of what is saved and the place, word for word', () => {
    const ord = { missing: [
        { id: 'k["c:up"]', key: ['c:up'], name: 'up', entry: { name: 'up', key: ['c:up'], label: 'Up-regulated', color: '#d62728' }, anchor: { key: ['c:up'], after: null, pin: true }, saved: ['name', 'colour', 'position'] },
        { id: 'k["c:neutral"]', key: ['c:neutral'], name: 'neutral', entry: null, anchor: { key: ['c:neutral'], last: true }, saved: ['position'] },
        { id: 'k["c:x"]', key: ['c:x'], name: 'x', entry: null, anchor: { key: ['c:x'], after: ['c:down'] }, saved: ['position'] }] };
    const rows = M.missingRows(ord, { nameOfKey: (key) => key.map((id) => id.slice(2)).join(' | ') });
    assert.deepEqual(rows.map((r) => [r.name, r.label, r.color, r.saved]), [
        ['up', 'Up-regulated', '#d62728', 'name, color, position (first)'],
        ['neutral', null, null, 'position (last)'],
        ['x', null, null, "position (after 'down')"]]);
    assert.equal(rows[0].id, 'k["c:up"]');
    assert.deepEqual(M.missingRows({ missing: [] }, {}), []);
    assert.deepEqual(M.missingRows({}, {}), []);
});

test('missingRows: the list is cut at 20 rows and says how many more', () => {
    const missing = Array.from({ length: 25 }, (_, i) => ({ id: `k${i}`, key: [`c:g${i}`], name: `g${i}`, entry: null, anchor: { key: [`c:g${i}`], last: true }, saved: ['position'] }));
    const cut = M.missingRows({ missing }, {}, { limit: 20 });
    assert.equal(cut.length, 20);
    assert.equal(M.missingRows({ missing }, {}).length, 25, 'all of them when no limit is asked');
});

// ---- the eye (group-eye-toggle-082.md 3) ----

const EYE = (r) => M.eyeState(r);

test('eyeState: on, off by its own switch, off by another grouping only, both, the collected group, a row that is not a group', () => {
    const on = { key: ['c:A'], name: 'A', n: 5 };
    assert.deepEqual(EYE(on), { kind: 'on', icon: 'eye', pressed: true, enabled: true, always: false, next: true, by: [] });
    const own = { ...on, off: true, offOwn: true };
    assert.deepEqual(EYE(own), { kind: 'off', icon: 'eye-slash', pressed: false, enabled: true, always: true, next: false, by: [] });
    const inherited = { ...on, off: true, offBy: ['Cell types'] };
    assert.deepEqual(EYE(inherited), { kind: 'inherited', icon: 'eye-slash', pressed: false, enabled: false, always: true, next: null, by: ['Cell types'] });
    const both = { ...own, offBy: ['Cell types'] };
    assert.deepEqual(EYE(both), { kind: 'off', icon: 'eye-slash', pressed: false, enabled: true, always: true, next: false, by: ['Cell types'] });
    assert.deepEqual(EYE({ key: ['small'], collected: true, name: 'Small groups' }), { kind: 'collected', icon: 'eye', pressed: true, enabled: false, always: false, next: null, by: [] });
    assert.deepEqual(EYE({ collected: true, off: true, offOwn: true, key: ['x'] }).kind, 'collected', 'the collected test comes first');
    for (const r of [{ name: 'reason' }, { key: [] }, null, undefined]) assert.equal(EYE(r), null);
    // a 0-cell row follows its switch
    assert.equal(EYE({ ...on, n: 0, empty: true }).kind, 'on');
    assert.equal(EYE({ ...on, n: 0, empty: true, off: true, offOwn: true }).kind, 'off');
});

test('the eye\'s strings, exactly', async () => {
    const { VOCABULARY: V } = await import('../../../static/js/utils/vocabulary.js');
    assert.equal(V.order.off.eye.label('NK cell'), 'Show NK cell in plots');
    assert.equal(V.order.off.eye.titleOn('NK cell'), 'Turn off NK cell: leave it out of every plot that uses the grouping (E). Alt+click shows only this group.');
    assert.equal(V.order.off.eye.titleOff('NK cell'), 'Turn on NK cell (E). Alt+click shows only this group.');
    assert.equal(V.order.off.said.offEmpty('Plasmablast'), 'Turned off Plasmablast. It has no cells now and stays off when it has cells again.');
    assert.equal(V.order.off.said.onStill('NK cell', ['Cell types']), "Turned on NK cell here. It is still off in 'Cell types'. Turn it on there.");
    assert.equal(V.order.off.said.onStill('NK cell', ['A', 'B']), "Turned on NK cell here. It is still off in 'A', 'B'. Turn it on there.");
    assert.equal(V.order.row.keys.off, 'E');
});
