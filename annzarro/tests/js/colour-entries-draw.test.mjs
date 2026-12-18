/**
 * How a Cell or Gene Plot draws a colour column with more categories than colours (design-many-colour-categories A2, step C):
 * the table per column and settings (utils/colour-entries-table.js) and one trace per entry (colour-entry-traces.js).
 *
 * Run:  node --test annzarro/tests/js/colour-entries-draw.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { documentElement: { dataset: {}, getAttribute: () => null }, addEventListener() {}, getElementById: () => null };

globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { entryTableFor, entriesStatusTag } = await import('../../../static/js/utils/colour-entries-table.js');
const { entryTraces, entryNote } = await import('../../../static/js/panels/plot-utilities/colour-entry-traces.js');

const hex = (i) => '#' + (0x100000 + i * 0x030507).toString(16).padStart(6, '0');
/** 70 used categories, ranks 0..69, stored code of rank r = 69 - r, sizes 1000 - r; the colours are distinct but for ranks 3 and 10 */
function info(n = 70) {
    const colours = Array.from({ length: n }, (_, r) => hex(r));
    colours[10] = colours[3];
    const codes = Int32Array.from({ length: n }, (_, r) => n - 1 - r);
    const stored = new Array(n);
    codes.forEach((c, r) => { stored[c] = colours[r]; });
    return { column: { used: n, nCategories: n, labels: Array.from({ length: n }, (_, r) => `k${r}`), codes,
        counts: Float64Array.from({ length: n }, (_, r) => 1000 - r) }, stored, colours };
}

test('the table is made once per column, stored colours and settings', () => {
    const { column, stored } = info();
    const a = entryTableFor(column, 70, { past: undefined, palette: 'uns', stored });
    assert.equal(entryTableFor(column, 70, { past: undefined, palette: 'uns', stored }), a);
    assert.notEqual(entryTableFor(column, 70, { past: 'repeat', palette: 'uns', stored }), a);
    assert.notEqual(entryTableFor(column, 70, { past: undefined, palette: 'uns', stored: stored.slice() }), a);
    assert.equal(a.choice, 'similar');
    assert.equal(a.entries.length, 64);
    assert.equal(a.entryIndex(3), a.entryIndex(10));      // an identical colour costs nothing
});

test('a rank the table does not list lands in the last entry (other) or repeats (repeat)', () => {
    const { column, stored } = info();
    const other = entryTableFor(column, 70, { palette: 'default', stored: null });
    assert.equal(other.choice, 'other');
    assert.equal(other.entryIndex(5000), 63);
    assert.equal(other.entryIndex(-1), 63);
    const repeat = entryTableFor(column, 70, { past: 'repeat', palette: 'uns', stored });
    assert.equal(repeat.entryIndex(5000), 5000 % 64);
});

test('a column nothing is known of repeats its colours and says so, offering no choice that does nothing', () => {
    const t = entryTableFor(null, 200, { past: 'similar', palette: 'uns', stored: [] });
    assert.equal(t.bare, true);
    assert.equal(t.choice, 'repeat');
    assert.equal(t.entryIndex(130), 130 % 64);
    const tag = entriesStatusTag(t);
    assert.equal(tag.text, 'Colors repeat: 200 categories in 64 colors');
    assert.deepEqual(tag.pop.actions, []);
    assert.equal(tag.drawn, null);
    assert.match(tag.pop.text, /200 categories are drawn in 64 colors/);
    assert.match(tag.pop.text, /Similar colors and Other need the category sizes/);
});

test('the strip says what is drawn, and why a choice was not', () => {
    const { column, stored } = info();
    assert.equal(entriesStatusTag(entryTableFor(column, 70, { palette: 'uns', stored })).text, 'Colors combined: 70 categories in 64');
    const other = entriesStatusTag(entryTableFor(column, 70, { past: 'similar', palette: 'default', stored }));
    assert.equal(other.text, 'Other: 7 categories');
    assert.match(other.pop.text, /Combining needs Dataset colors/);
    assert.equal(entriesStatusTag(entryTableFor({ ...column, used: 5, codes: column.codes.slice(0, 5), counts: column.counts.slice(0, 5) }, 5, { palette: 'uns', stored })), null);
});

test('one trace per entry, the grey of other under the rest, the hover says how a category is drawn', () => {
    const { column } = info();
    const table = entryTableFor(column, 70, { palette: 'default', stored: null });
    const categories = Array.from({ length: 70 }, (_, r) => `k${r}`);
    const bySlot = categories.map((_, i) => [i, i + 100]);
    const slotOf = []; bySlot.forEach((ix, i) => ix.forEach((p) => { slotOf[p] = i; }));
    const made = [];
    const makeTrace = (indices, name, colour) => { const t = { indices, name, marker: { color: colour }, hovertemplate: 'x<extra></extra>' }; made.push(t); return t; };
    const traces = entryTraces({ table, labels: column.labels, categories, slotOf, bySlot, rankOfSlot: (i) => i, ranked: false, groupNames: null, makeTrace });
    assert.equal(traces.length, 64);
    assert.equal(traces[0].legendgroup, 'az-colour-other');
    assert.equal(traces[0].name, 'other (7 categories)');
    assert.equal(traces[0].marker.color, table.entries[63].colour);
    assert.equal(traces[0].legendrank, 64);
    assert.deepEqual(traces[0]._azLabels.slice(0, 2), ['k63', 'k63']);
    assert.equal(traces[0].hovertext[0], '<br>k63 (in other)');
    assert.equal(traces[1].hovertext[0], '<br>k0');
    assert.equal(traces[1].legendgroup, 'az-colour-entry-0');
});

test('the note of an entry: other, several categories, one, repeat', () => {
    assert.equal(entryNote({ kind: 'other', members: [1, 2, 3] }), '(in other)');
    assert.equal(entryNote({ kind: 'blend', members: [1, 2, 3] }), '(drawn with 2 others)');
    assert.equal(entryNote({ kind: 'identical', members: [1, 2] }), '(drawn with 1 other)');
    assert.equal(entryNote({ kind: 'own', members: [1] }), '');
    assert.equal(entryNote({ kind: 'repeat', members: [1, 65] }), '');
});

test('ranked codes (no hover) name entries from the labels of the column\'s ranks, a repeated colour from the given names', () => {
    const { column, stored } = info();
    const rank = (t, groupNames) => entryTraces({ table: t, labels: column.labels, categories: [0, 1, 64, 65], slotOf: [0, 1, 2, 3],
        bySlot: [[0], [1], [2], [3]], rankOfSlot: (i) => [0, 1, 64, 65][i], ranked: true, groupNames, makeTrace: (indices, name, colour) => ({ indices, name, marker: { color: colour } }) });
    const other = rank(entryTable(column, { palette: 'default', stored: null }));
    assert.deepEqual(other.map((t) => t.name), ['other (2 categories)', 'k0', 'k1']);
    assert.ok(other.every((t) => t.hoverinfo === 'none' && t.hovertemplate === ''));
    const names = Array.from({ length: 64 }, (_, g) => `g${g}`);
    const repeat = rank(entryTable(column, { past: 'repeat', palette: 'uns', stored }), names);
    assert.deepEqual(repeat.map((t) => t.name), ['g0', 'g1']);
});

function entryTable(column, settings) { return entryTableFor(column, column.used, settings); }
