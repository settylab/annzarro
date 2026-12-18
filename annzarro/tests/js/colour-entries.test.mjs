/**
 * The colour entries of a colour column with more categories than colours (utils/colour-entries.js, design A2.2):
 * one table rank -> entry of at most 64 entries by `similar` (cell-weighted joins in OKLab), `other` or `repeat`.
 *
 * Run:  node --test annzarro/tests/js/colour-entries.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const {
    MAX_ENTRIES, SIMILAR_MAX_USED, readPast, defaultPast, parseColour, colourEntries, entryLegendName, entriesTag
} = await import('../../../static/js/utils/colour-entries.js');
const { categoricalColours } = await import('../../../static/js/utils/categorical-colours.js');
const { groupOf } = await import('../../../static/js/utils/categories.js');
const { oklab, deltaE } = await import('../../../static/js/utils/palettes.js');
const { COLOUR_ENTRY_WORDS } = await import('../../../static/js/utils/vocabulary-colour-entries.js');
const { otherColour, PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');

const GREY = '#808080';
const PALETTE = Array.from({ length: 64 }, (_, i) => `#0000${i.toString(16).padStart(2, '0')}`);
const hex = (r, g, b) => '#' + [r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('');
const hue = (i, n) => {                                  // a distinct saturated colour per slot
    const h = (i / n) * 6, c = 0.55, x = c * (1 - Math.abs((h % 2) - 1)), m = 0.3;
    const [r, g, b] = [[c, x, 0], [x, c, 0], [0, c, x], [0, x, c], [x, 0, c], [c, 0, x]][Math.floor(h) % 6];
    return hex(...[r, g, b].map((v) => Math.round((v + m) * 255)));
};

/** A column of `n` used categories, the stored code of rank r being (n - 1 - r + 5) % n (a permutation, and not the rank). */
function column(n, { colours, counts } = {}) {
    const codes = Array.from({ length: n }, (_, r) => (n - 1 - r + 5) % n);
    const byCode = new Array(n);
    codes.forEach((c, r) => { byCode[c] = colours ? colours[r] : '#000000'; });
    return {
        codes, counts: counts || Array.from({ length: n }, (_, r) => 5000 - r),
        stored: colours ? byCode : null, nCategories: n
    };
}
const run = (col, extra = {}) => colourEntries({
    palette: col.stored ? 'uns' : 'default', stored: col.stored, nCategories: col.nCategories,
    counts: col.counts, codes: col.codes, colours: PALETTE, otherColour: GREY, ...extra
});
const distinct = (n) => Array.from({ length: n }, (_, r) => hue(r, n));

test('up to 64 used categories nothing is combined, whatever the choice', () => {
    for (const past of [undefined, 'similar', 'other', 'repeat']) {
        const col = column(64, { colours: distinct(64) });
        const t = run(col, { past });
        assert.equal(t.choice, 'none');
        assert.equal(t.entries.length, 64);
        assert.deepEqual([...t.entryOf], Array.from({ length: 64 }, (_, r) => r));
        t.entries.forEach((e, r) => { assert.equal(e.kind, 'own'); assert.equal(e.colour, col.stored[col.codes[r]]); });
        assert.equal(entriesTag(t, 64), null);
    }
    // no stored colours: the palette by rank
    const plain = run(column(10));
    assert.deepEqual(plain.entries.map((e) => e.colour), PALETTE.slice(0, 10));
});

test('the table has exactly 64 entries for every choice, each non-empty, each rank in exactly one', () => {
    for (const [n, past, colours] of [[79, 'similar', distinct(79)], [447, 'similar', Array.from({ length: 447 }, (_, r) => hue(r % 60, 60))],
        [200, 'other', null], [100, 'repeat', null], [65, 'similar', distinct(65)], [65, 'other', null]]) {
        const col = column(n, { colours });
        const t = run(col, { past });
        assert.equal(t.entries.length, MAX_ENTRIES, `${past} ${n}`);
        assert.equal(t.choice, past);
        const seen = new Int32Array(n);
        t.entries.forEach((e, i) => {
            assert.ok(e.members.length > 0);
            assert.equal(e.index, i);
            for (const r of e.members) { seen[r]++; assert.equal(t.entryOf[r], i); }
            assert.equal(e.cells, e.members.reduce((a, r) => a + col.counts[r], 0));
        });
        assert.ok([...seen].every((v) => v === 1), `${past} ${n}: every rank in one entry`);
        assert.equal(t.entries.reduce((a, e) => a + e.cells, 0), col.counts.reduce((a, b) => a + b, 0), 'no cell is lost');
        assert.equal(t.kinds.own + t.kinds.identical + t.kinds.blend + t.kinds.other, n);
    }
});

test('determinism and stability: the same input gives the same table, and the inputs are not touched', () => {
    const col = column(447, { colours: Array.from({ length: 447 }, (_, r) => hue(r % 90, 90)) });
    const before = JSON.stringify(col);
    const a = run(col), b = run(col), c = run(JSON.parse(before));
    assert.equal(JSON.stringify(col), before);
    assert.deepEqual([...a.entryOf], [...b.entryOf]);
    assert.deepEqual([...a.entryOf], [...c.entryOf]);
    assert.deepEqual(a.entries, b.entries);
    // the table is the column's: it does not take the cells a plot draws, so nothing a panel does can move a colour
    assert.equal(colourEntries.length, 1);
    // leading entries are ordered by their lowest rank
    const leaders = a.entries.map((e) => e.members[0]);
    assert.deepEqual(leaders, [...leaders].sort((x, y) => x - y));
});

test('identical colours join first and cost nothing: the picture does not change', () => {
    // 65 categories, one pair stored identically (ranks 3 and 10), the rest apart: exactly one join, and that pair
    const colours = distinct(65);
    colours[10] = colours[3];
    const col = column(65, { colours });
    const t = run(col);
    assert.equal(t.entries.length, 64);
    const joined = t.entries.filter((e) => e.members.length > 1);
    assert.equal(joined.length, 1);
    assert.deepEqual(joined[0].members, [3, 10]);
    assert.equal(joined[0].kind, 'identical');
    assert.equal(joined[0].colour, colours[3], 'the identical colour, exactly');
    assert.deepEqual(t.kinds, { own: 63, identical: 2, blend: 0, other: 0 });
    // identical means the same colour, however it is written
    const mixed = distinct(65);
    mixed[10] = mixed[3].toUpperCase();
    const t2 = run(column(65, { colours: mixed }));
    assert.deepEqual(t2.entries.find((e) => e.members.length > 1).members, [3, 10]);
});

test('identical colours join before a near pair, whatever the sizes', () => {
    // ranks 0,1 two huge categories one step apart; ranks 40, 41 tiny and identical. 66 -> 64: two joins.
    const colours = distinct(66);
    colours[1] = hex(...parseColour(colours[0]).map((v, i) => (i === 2 ? v + 1 : v)));
    colours[41] = colours[40];
    const counts = Array.from({ length: 66 }, () => 50);
    counts[0] = counts[1] = 1e6; counts[40] = counts[41] = 1;
    const t = run(column(66, { colours, counts }));
    const joins = t.entries.filter((e) => e.members.length > 1).map((e) => e.members);
    assert.equal(joins.length, 2);
    assert.ok(joins.some((m) => m.join() === '40,41'), 'the identical pair joined');
    assert.ok(!joins.some((m) => m.join() === '0,1'), 'the two huge categories one step apart did not');
    // with only ONE join to make, the free one wins even though a pair of huge categories sits one step apart
    const only = run(column(65, { colours: colours.slice(0, 65), counts: counts.slice(0, 65) }));
    assert.deepEqual(only.entries.filter((e) => e.members.length > 1).map((e) => e.members), [[40, 41]]);
});

test('the large-type guard: two large related types are not fused while a tiny category keeps a trace', () => {
    // 65 categories; ranks 0 and 1 are large and close (A, B); rank 2 (C) is large and rank 64 (D) is tiny, near C but farther than A to B.
    const colours = distinct(65);
    colours[0] = '#ff0000'; colours[1] = '#fa0000';
    colours[2] = '#0000ff'; colours[64] = '#0000c0';
    const counts = Array.from({ length: 65 }, () => 100000);
    counts[0] = counts[1] = counts[2] = 1000; counts[64] = 2;
    const dAB = deltaE(oklab(colours[0]), oklab(colours[1])), dCD = deltaE(oklab(colours[2]), oklab(colours[64]));
    assert.ok(dAB < dCD, 'precondition: pure nearest-colour pairing would join A and B');
    const t = run(column(65, { colours, counts }));
    const joined = t.entries.filter((e) => e.members.length > 1);
    assert.equal(joined.length, 1);
    assert.ok(joined[0].members.includes(64), 'the tiny category joined');
    assert.ok(!(joined[0].members.includes(0) && joined[0].members.includes(1)), 'the two large types stayed apart');
});

test('ties are broken by rank', () => {
    // two identical pairs at equal cost; one join: the pair with the lower leader goes first
    const colours = distinct(65);
    colours[9] = colours[2]; colours[6] = colours[5];
    const counts = Array.from({ length: 65 }, () => 10);
    const t = run(column(65, { colours, counts }));
    assert.deepEqual(t.entries.filter((e) => e.members.length > 1).map((e) => e.members), [[2, 9]]);
});

test('a lone member keeps its exact stored colour; a blend is the cell-weighted OKLab mean', () => {
    const colours = distinct(65);
    colours[0] = '#AbCdEf';
    colours[30] = '#336699'; colours[31] = '#3a6a99';                // close: the join to make
    const counts = Array.from({ length: 65 }, () => 100000);
    counts[30] = 900; counts[31] = 100;
    const t = run(column(65, { colours, counts }));
    assert.equal(t.entries[0].colour, '#AbCdEf', 'the exact string, not a rewrite');
    const e = t.entries.find((x) => x.members.length > 1);
    assert.deepEqual(e.members, [30, 31]);
    assert.equal(e.kind, 'blend');
    const [a, b] = [oklab(colours[30]), oklab(colours[31])];
    const mean = a.map((v, k) => (v * 900 + b[k] * 100) / 1000);
    const got = oklab(e.colour);
    assert.ok(deltaE(got, mean) < 0.6, `the blend is the weighted mean (off by ${deltaE(got, mean).toFixed(3)})`);
    // weighted toward the larger member
    assert.ok(deltaE(got, a) < deltaE(got, b));
    assert.deepEqual(t.kinds, { own: 63, identical: 0, blend: 2, other: 0 });
});

test('a stored colour is read by the category\'s code, not its rank', () => {
    const colours = distinct(70);
    const col = column(70, { colours });
    const t = run(col, { past: 'other' });
    assert.equal(t.entries[0].colour, colours[0]);
    assert.equal(col.stored[col.codes[0]], colours[0]);
    assert.notEqual(col.codes[0], 0, 'the fixture mixes codes and ranks up');
});

test('other: ranks 0 to 62 alone, the rest one grey entry; the 64 include other', () => {
    const t = run(column(212), { past: 'other' });
    assert.equal(t.choice, 'other');
    assert.equal(t.entries.length, 64);
    for (let r = 0; r < 63; r++) { assert.deepEqual(t.entries[r].members, [r]); assert.equal(t.entries[r].colour, PALETTE[r]); }
    const o = t.entries[63];
    assert.equal(o.kind, 'other'); assert.equal(o.colour, GREY); assert.equal(o.key, 'az-colour-other');
    assert.equal(o.members.length, 212 - 63);
    assert.equal(o.members[0], 63);
    assert.equal(entriesTag(t, 212), 'Other: 149 categories');
    // 65 used: two categories in other, never a single left-over
    assert.equal(run(column(65), { past: 'other' }).entries[63].members.length, 2);
});

test('repeat is today: rank mod 64, the palette by group', () => {
    const t = run(column(300), { past: 'repeat' });
    assert.equal(t.choice, 'repeat');
    for (let r = 0; r < 300; r++) assert.equal(t.entryOf[r], groupOf(r));
    t.entries.forEach((e, g) => { assert.equal(e.colour, PALETTE[g]); assert.equal(e.key, `az-colour-group-${g}`); });
    assert.equal(entriesTag(t, 300), 'Colors repeat: 300 categories in 64 colors');
});

test('the default past the limit follows A2.2', () => {
    const fit = column(100, { colours: distinct(100) });
    assert.equal(defaultPast({ palette: 'uns', stored: fit.stored, nCategories: 100, used: 100 }), 'similar');
    assert.equal(run(fit).choice, 'similar');
    assert.equal(defaultPast({ palette: 'uns', stored: null, nCategories: 100, used: 100 }), 'other');
    assert.equal(defaultPast({ palette: 'default', stored: fit.stored, nCategories: 100, used: 100 }), 'other');
    assert.equal(defaultPast({ palette: 'uns', stored: fit.stored.slice(0, 50), nCategories: 100, used: 100 }), 'other', 'stored colours that do not fit');
    assert.equal(defaultPast({ palette: 'uns', stored: fit.stored, nCategories: 100, used: SIMILAR_MAX_USED + 1 }), 'other');
    assert.equal(run(column(100)).choice, 'other', 'no stored colours: by size into other');
});

test('a stored choice is read, anything else is the default', () => {
    assert.equal(readPast('similar'), 'similar');
    assert.equal(readPast('repeat'), 'repeat');
    assert.equal(readPast('other'), 'other');
    for (const v of [undefined, null, '', 'Similar', 5, {}]) assert.equal(readPast(v), undefined);
    assert.equal(run(column(100, { colours: distinct(100) }), { past: 'nonsense' }).requested, 'similar');
});

test('the 2,048 boundary: 2,048 used categories combine, 2,049 fall to other', () => {
    const at = column(2048, { colours: Array.from({ length: 2048 }, (_, r) => hue(r % 200, 200)) });
    const t0 = Date.now();
    const t = run(at);
    const ms = Date.now() - t0;
    assert.equal(t.choice, 'similar');
    assert.equal(t.entries.length, 64);
    assert.equal(t.reason, null);
    assert.ok(ms < 20000, `2,048 categories took ${ms} ms`);
    const over = column(2049, { colours: Array.from({ length: 2049 }, (_, r) => hue(r % 200, 200)) });
    const o = run(over, { past: 'similar' });
    assert.equal(o.choice, 'other');
    assert.equal(o.reason, 'too-many');
    assert.equal(o.requested, 'similar');
    assert.equal(o.entries.length, 64);
    assert.equal(run(over).choice, 'other', 'and it is not the default either');
});

test('a similar choice that cannot apply draws as other and says why', () => {
    const noStored = run(column(100), { past: 'similar', palette: 'uns' });
    assert.deepEqual([noStored.choice, noStored.reason], ['other', 'no-stored']);
    const col = column(100, { colours: distinct(100) });
    assert.deepEqual([run(col, { past: 'similar', palette: 'default' }).choice, run(col, { past: 'similar', palette: 'default' }).reason], ['other', 'palette']);
    assert.equal(run(col, { past: 'similar', counts: null }).reason, 'no-counts');
    const named = distinct(100); named[5] = 'rebeccapurple';
    assert.equal(run(column(100, { colours: named }), { past: 'similar' }).reason, 'unparseable');
    for (const reason of ['no-stored', 'palette', 'too-many', 'no-counts', 'unparseable']) assert.ok(COLOUR_ENTRY_WORDS.fellBack[reason]);
});

test('the words: legend names, the tag, the grey, the hover', () => {
    const t = run(column(100, { colours: distinct(100) }));
    assert.equal(entriesTag(t, 100), `Colors combined: 100 categories in ${t.entries.length}`);
    const joined = t.entries.find((e) => e.members.length > 1);
    assert.equal(entryLegendName(joined, ['A', 'B', 'C', 'D', 'E'], 5), 'A, B, C +2 more');
    assert.equal(entryLegendName(joined, ['A', 'B'], 2), 'A, B');
    const o = run(column(212), { past: 'other' }).entries[63];
    assert.equal(entryLegendName(o, [], 212), 'other (212 categories)');
    assert.equal(COLOUR_ENTRY_WORDS.other(1), 'other (1 category)');
    assert.equal(COLOUR_ENTRY_WORDS.drawnWith(3), '(drawn with 3 others)');
    assert.equal(COLOUR_ENTRY_WORDS.inOther, '(in other)');
});

test('colours parse as hex or rgb(); anything else does not', () => {
    assert.deepEqual(parseColour('#fff'), [255, 255, 255]);
    assert.deepEqual(parseColour('#336699'), [51, 102, 153]);
    assert.deepEqual(parseColour('#33669980'), [51, 102, 153]);
    assert.deepEqual(parseColour('rgb(1, 2, 3)'), [1, 2, 3]);
    assert.deepEqual(parseColour('rgba(1,2,3,0.5)'), [1, 2, 3]);
    assert.equal(parseColour('red'), null);
    assert.equal(parseColour('hsl(1, 2%, 3%)'), null);
});

test('other is the theme grey, darker than the no-value and not-in-table greys', () => {
    assert.equal(otherColour('light'), PLOT_PALETTES.light.otherColor);
    assert.equal(otherColour('dark'), PLOT_PALETTES.dark.otherColor);
    const L = (h) => oklab(h)[0];
    assert.ok(L(otherColour('light')) < L(PLOT_PALETTES.light.notInTableColor));
    assert.ok(L(otherColour('light')) < L('#c8c8c8'));
});

test('categoricalColours takes the entries when the column is many, and keeps Dataset colors on offer', () => {
    const col = column(100, { colours: distinct(100) });
    const entries = run(col);
    const c = categoricalColours({ palette: 'uns', n: 100, stored: col.stored, many: true, entries });
    assert.deepEqual(c.colours, entries.entries.map((e) => e.colour));
    assert.equal(c.colours.length, 64);
    assert.equal(c.source, 'stored');
    assert.deepEqual(c.available, col.stored);
    assert.equal(c.why, null);
    // without entries it is today's: the palette's 64 colours and no stored colours on offer
    const old = categoricalColours({ palette: 'uns', n: 100, stored: col.stored, many: true });
    assert.equal(old.available, null);
    assert.equal(old.why, 'many');
});
