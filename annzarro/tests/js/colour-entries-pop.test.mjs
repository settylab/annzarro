/**
 * The pop-over of the colour-entries tag (design-many-colour-categories A2.3 step F): its data (utils/colour-entries-table.js
 * `entriesPopData`, the tag's `pop`, `drawn`) and its markup (utils/colour-entries-pop.js).
 *
 * Run:  node --test annzarro/tests/js/colour-entries-pop.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { documentElement: { dataset: {}, getAttribute: () => null }, addEventListener() {}, getElementById: () => null };
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { entryTableFor, entriesStatusTag } = await import('../../../static/js/utils/colour-entries-table.js');
const { colourEntriesPopHtml } = await import('../../../static/js/utils/colour-entries-pop.js');
const { COLOUR_ENTRY_WORDS } = await import('../../../static/js/utils/vocabulary-colour-entries.js');

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const hex = (i) => '#' + (0x100000 + i * 0x030507).toString(16).padStart(6, '0');

/** 70 used categories; the stored colour of rank r is hex(r) except that rank 10 holds the colour of rank 3 */
function column(n = 70) {
    const colours = Array.from({ length: n }, (_, r) => hex(r));
    colours[10] = colours[3];
    const codes = Int32Array.from({ length: n }, (_, r) => n - 1 - r);
    const stored = new Array(n);
    codes.forEach((c, r) => { stored[c] = colours[r]; });
    return { info: { used: n, nCategories: n, labels: Array.from({ length: n }, (_, r) => `k${r}`), codes,
        counts: Float64Array.from({ length: n }, (_, r) => 1000 - r) }, stored, colours };
}

test('similar: each combined entry lists its members with their own stored colours, labels and cells', () => {
    const { info, stored, colours } = column();
    const table = entryTableFor(info, 70, { palette: 'uns', stored });
    const pop = entriesStatusTag(table).pop;
    assert.ok(pop.entries.list.length > 0);
    let members = 0;
    for (const e of pop.entries.list) {
        for (const m of e.members) {
            members++;
            const rank = Number(m.label.slice(1));
            assert.equal(m.colour, colours[rank], `the stored colour of ${m.label}`);
            assert.equal(m.cells, 1000 - rank);
        }
    }
    const combined = table.entries.filter((e) => e.members.length > 1);
    assert.equal(pop.entries.list.length, combined.length);
    assert.equal(members, combined.reduce((n, e) => n + e.members.length, 0));
    const pair = pop.entries.list.find((e) => e.members.some((m) => m.label === 'k3'));
    assert.ok(pair.members.some((m) => m.label === 'k10'));
    assert.equal(pair.colour, colours[3], 'identical colours: that colour, exactly');
    assert.equal(pop.current, 'colours-past:similar');
    assert.deepEqual(pop.actions.map((a) => a[1]), ['Similar colors', 'Other', 'Repeat colors']);
});

test('the counts by kind add up to the categories, and the tag says what was drawn', () => {
    const { info, stored } = column();
    const tag = entriesStatusTag(entryTableFor(info, 70, { palette: 'uns', stored }));
    assert.deepEqual(tag.drawn, { requested: 'similar', choice: 'similar', reason: null, categories: 70, entries: 64 });
    const counts = tag.pop.entries.kinds.map((k) => Number(k.split(' ')[0].replace(/,/g, '')));
    assert.equal(counts.reduce((a, b) => a + b, 0), 70);
});

test('other lists the smallest categories; a fallback says why', () => {
    const { info, stored } = column();
    const tag = entriesStatusTag(entryTableFor(info, 70, { past: 'similar', palette: 'default', stored }));
    assert.equal(tag.drawn.choice, 'other');
    assert.equal(tag.drawn.reason, 'palette');
    assert.match(tag.pop.text, /Combining needs Dataset colors/);
    assert.equal(tag.pop.entries.list.length, 1);
    assert.equal(tag.pop.entries.list[0].members.length, 7);
    assert.equal(tag.pop.current, 'colours-past:similar', 'the choice asked for stays marked');
});

test('a clipped column lists the ranks it read and counts the rest', () => {
    const n = 3000, used = 2049;
    const info = { used: n, nCategories: n, labels: Array.from({ length: 63 }, (_, r) => `k${r}`), codes: new Int32Array(used), counts: null };
    const tag = entriesStatusTag(entryTableFor(info, n, { palette: 'default', stored: null }));
    const other = tag.pop.entries.list.at(-1);
    assert.equal(other.members.length, 0);
    assert.ok(tag.pop.entries.unlisted > 0);
});

test('a long list is cut: members per entry and rows in all', () => {
    const n = 2000;
    const info = { used: n, nCategories: n, labels: Array.from({ length: n }, (_, r) => `k${r}`), codes: Int32Array.from({ length: n }, (_, r) => r), counts: Float64Array.from({ length: n }, () => 1) };
    const tag = entriesStatusTag(entryTableFor(info, n, { past: 'repeat', palette: 'default', stored: null }));
    const rows = tag.pop.entries.list.reduce((a, e) => a + e.members.length, 0);
    assert.ok(rows <= 600, rows);
    assert.ok(tag.pop.entries.list.every((e) => e.members.length <= 100));
});

test('the markup: the choice marks the one asked for, chips carry only plain colours, text is escaped', () => {
    const pop = { text: 't', actions: [['colours-past:similar', 'Similar colors'], ['colours-past:other', 'Other']], current: 'colours-past:other',
        entries: { kinds: ['3 keep their own color'], unlisted: 2, list: [{ colour: '#aabbcc', kind: 'blend', head: '2 categories, 9 cells',
            members: [{ colour: '#112233', label: '<b>x</b>', cells: 1234 }, { colour: 'red;background:url(//x)', label: 'y', cells: null }], more: 3 }] } };
    const html = colourEntriesPopHtml(pop, esc);
    assert.match(html, /data-ps-action="colours-past:other" aria-pressed="true"/);
    assert.match(html, /data-ps-action="colours-past:similar" aria-pressed="false"/);
    assert.match(html, /style="background:#aabbcc"/);
    assert.match(html, /style="background:#112233"/);
    assert.doesNotMatch(html, /url\(/);
    assert.match(html, /&lt;b&gt;x&lt;\/b&gt;/);
    assert.match(html, /1,234/);
    assert.match(html, /\+3 more/);
    assert.match(html, new RegExp(esc(COLOUR_ENTRY_WORDS.unlisted(2))));
});
