/**
 * What every palette menu lists (utils/palettes.js `paletteOptions`, `paletteNote`; palette unification S4): the first option
 * names what is drawn, the explicit default only beside Dataset or Grouping colors, Colorblind-safe, then More palettes with
 * Classic first; no separate Okabe-Ito entry; a stored id no list has is still the current choice.
 *
 * Run:  node --test annzarro/tests/js/palette-options.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { paletteOptions, paletteNote } = await import('../../../static/js/utils/palettes.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const W = VOCABULARY.palette;
const DISCRETE = ['Set1', 'tab10', 'Dark2'];
const texts = (entries) => entries.map((e) => e.text);
const first = (entries) => entries[0];

test('the first option names what is drawn: Dataset colors, Grouping colors, or Default colors', () => {
    const dataset = paletteOptions({ first: 'dataset', firstValue: 'uns', discrete: DISCRETE, of: { key: 'leiden' } });
    assert.deepEqual([first(dataset).value, first(dataset).text], ['uns', 'Dataset colors']);
    assert.deepEqual(first(dataset).of, { key: 'leiden' }, 'the entry names the column; the flyout says the rest (colour-info.js)');
    assert.equal(first(dataset).title, undefined, 'no native title: the flyout replaces it');
    const grouping = paletteOptions({ first: 'grouping', firstValue: '', discrete: DISCRETE, of: { title: 'Grouping 1' } });
    assert.deepEqual([first(grouping).value, first(grouping).text, first(grouping).of.title], ['', 'Grouping colors', 'Grouping 1']);
    const none = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE });
    assert.deepEqual([first(none).value, first(none).text], ['', 'Default colors']);
    assert.equal(first(none).title, undefined);
});

test('the explicit default is listed only beside Dataset colors or Grouping colors', () => {
    const explicit = (entries) => entries.filter((e) => e.value === 'default');
    assert.equal(explicit(paletteOptions({ first: 'dataset', firstValue: 'uns' })).length, 1);
    assert.equal(explicit(paletteOptions({ first: 'grouping', firstValue: '' })).length, 1);
    assert.equal(explicit(paletteOptions({ first: 'default', firstValue: '' })).length, 0);
    assert.equal(texts(paletteOptions({ first: 'dataset', firstValue: 'uns' })).slice(0, 2).join('|'), 'Dataset colors|Default colors');
});

test('Colorblind-safe lists the Tol sets, then More palettes lists Classic first, then the stock names', () => {
    const entries = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE, continuous: ['viridis'], hue: true });
    const group = (name) => entries.filter((e) => e.group === name).map((e) => e.value);
    assert.deepEqual(group('Colorblind-safe'), ['tol-bright', 'tol-vibrant', 'tol-muted']);
    // U3: Evenly spaced hues and the maps are a last, folded group, "From a color map"
    assert.deepEqual(group('More palettes'), ['classic', 'Set1', 'tab10', 'Dark2']);
    assert.deepEqual(group('From a color map'), ['hue', 'viridis']);
    assert.ok(entries.filter((e) => e.group === 'From a color map').every((e) => e.collapsed === true && e.kind === 'sampled'));
    assert.ok(!entries.some((e) => e.group !== 'From a color map' && e.collapsed), 'no other group folds');
    assert.equal(entries.find((e) => e.value === 'classic').text, 'Classic');
    assert.ok(entries.every((e) => e.title === undefined), 'no entry carries a native title');
    assert.equal(entries.find((e) => e.value === 'hue').text, 'Evenly spaced hues');
});

test('there is no separate Okabe-Ito entry: for up to 7 levels it would equal the default', () => {
    for (const first of ['dataset', 'grouping', 'default']) {
        const all = paletteOptions({ first, firstValue: '', discrete: DISCRETE });
        assert.ok(!all.some((e) => /okabe/i.test(e.text) && e.value !== '' && e.value !== 'default' && e.value !== 'uns'), first);
        assert.ok(!all.some((e) => e.value === 'okabe-ito'));
    }
});

test('a binned factor offers sequential maps, its first option Default colors (Viridis)', () => {
    const entries = paletteOptions({ binned: true, firstValue: '', continuous: ['viridis', 'plasma', 'magma'] });
    assert.deepEqual(entries.map((e) => [e.value, e.text]), [['', 'Default colors (Viridis)'], ['plasma', 'plasma'], ['magma', 'magma']]);
});

test('a stored id no list has is shown as the current choice, with its reason', () => {
    const entries = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE, current: 'from-the-future' });
    const last = entries[entries.length - 1];
    assert.deepEqual([last.value, last.text, last.title], ['from-the-future', 'from-the-future', "Palette 'from-the-future' is not in this version. The default colors are used."]);
    assert.equal(paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE, current: 'Set1' }).filter((e) => e.value === 'Set1').length, 1);
});

test('the notes: past the palette, past the checked colors, past 64', () => {
    assert.equal(paletteNote('', 10, 'Groups'), null);
    assert.equal(paletteNote('default', 10, 'Groups'), null);
    assert.equal(paletteNote('', 24, 'Levels'), null, 'the first 24 are colorblind-checked');
    assert.equal(paletteNote('', 30, 'Levels'), 'The first 24 colors are colorblind-checked. Levels 25 to 30 are not.');
    assert.equal(paletteNote('tol-muted', 9, 'Levels'), null);
    assert.equal(paletteNote('tol-muted', 10, 'Groups'), 'Tol muted has 9 colors. Group 10 takes a generated color, which is not colorblind-checked.');
    assert.equal(paletteNote('tol-muted', 12, 'Groups'), 'Tol muted has 9 colors. Groups 10 to 12 take generated colors, which are not colorblind-checked.');
    assert.equal(paletteNote('classic', 21, 'Levels'), 'Classic has 20 colors. Level 21 takes a generated color.');
    assert.equal(paletteNote('', 25, 'Levels'), 'The first 24 colors are colorblind-checked. Level 25 is not.');
    assert.equal(paletteNote('classic', 25, 'Levels'), 'Classic has 20 colors. Levels 21 to 25 take generated colors.');
    assert.equal(paletteNote('', 70, 'Groups'), 'More than 64 groups: colors repeat every 64.');
    assert.equal(paletteNote('Set1', 5, 'Levels'), null, 'a stock palette has no note of its own');
    assert.equal(W.notes.saved(1), '1 group keeps its saved color.');
    assert.equal(W.notes.saved(3), '3 groups keep their saved colors.');
});

// ------------------------------------------------------------------------------------------------ the strips (design 10)

const { paletteStrip, PALETTES, STRIP_MAX_BLOCKS } = await import('../../../static/js/utils/palettes.js');
const entryOf = (entries, value) => entries.find((e) => e.value === value);
const STOCK = { Set1: ['#e41a1c', '#377eb8', '#4daf4a'] };

test('every entry says what its strip shows: kind', () => {
    const entries = paletteOptions({ first: 'dataset', firstValue: 'uns', discrete: ['Set1'], continuous: ['viridis'], chroma: ['chroma-x'], hue: true, current: 'new-id' });
    const kinds = Object.fromEntries(entries.map((e) => [e.value, e.kind]));
    assert.deepEqual(kinds, { uns: 'dataset', default: 'registry', 'tol-bright': 'registry', 'tol-vibrant': 'registry', 'tol-muted': 'registry',
        classic: 'registry', hue: 'sampled', Set1: 'stock', viridis: 'sampled', 'new-id': 'unknown' });
    // the Chroma.js duplicates are not listed (LIST_CHROMA_PALETTES is off, operator 2026-12-03): 'chroma-x' is offered and does not appear
    assert.equal(paletteOptions({ first: 'grouping', firstValue: '' })[0].kind, 'grouping');
    assert.equal(paletteOptions({ first: 'default', firstValue: '' })[0].kind, 'registry');
    assert.ok(paletteOptions({ binned: true, firstValue: '', continuous: ['plasma'] }).every((e) => e.kind === 'sampled'));
});

test('the default: its 64 colors shown as 20 blocks then "+44", no tail, the shown 20 of 24 checked', () => {
    const entries = paletteOptions({ first: 'default', firstValue: '' });
    const strip = paletteStrip(entries[0]);
    assert.deepEqual(strip.blocks, PALETTES.default.colours.slice(0, STRIP_MAX_BLOCKS));
    assert.equal(strip.blocks.length, STRIP_MAX_BLOCKS);
    assert.deepEqual(strip.tail, []);
    assert.equal(strip.plus, false);
    assert.equal(strip.checked, STRIP_MAX_BLOCKS);   // the underline ends at the 20 blocks shown
    assert.equal(strip.checkedCount, 24);            // the name cites all 24 colorblind-checked
    assert.equal(strip.count, 64);
    assert.equal(strip.more, 44);
    assert.deepEqual(paletteStrip(entryOf(paletteOptions({ first: 'dataset', firstValue: 'uns' }), 'default')), strip);   // the explicit default is the same strip
});

test('the Tol palettes are checked in every block; Classic has 20 colors and none checked, and no tail', () => {
    const entries = paletteOptions({ first: 'default', firstValue: '' });
    for (const [id, n] of [['tol-bright', 6], ['tol-vibrant', 6], ['tol-muted', 9]]) {
        const s = paletteStrip(entryOf(entries, id));
        assert.deepEqual([s.blocks.length, s.count, s.checked, s.tail.length, s.plus], [n, n, n, 0, false], id);
        assert.deepEqual(s.blocks, PALETTES[id].colours);
    }
    const classic = paletteStrip(entryOf(entries, 'classic'));
    assert.deepEqual([classic.blocks.length, classic.count, classic.checked, classic.more, classic.plus], [20, 20, 0, 0, false]);
});

test('Dataset colors and Grouping colors show the colors the plot draws; past 20 the rest is counted', () => {
    const thirty = Array.from({ length: 30 }, (_, i) => `#${(i + 16).toString(16).padStart(2, '0')}0000`);
    const dataset = paletteStrip(paletteOptions({ first: 'dataset', firstValue: 'uns' })[0], { colours: thirty });
    assert.equal(STRIP_MAX_BLOCKS, 20);
    assert.deepEqual([dataset.blocks.length, dataset.more, dataset.count, dataset.checked], [20, 10, 30, 0]);
    assert.deepEqual(dataset.blocks, thirty.slice(0, 20));
    const eight = thirty.slice(0, 8);
    const grouping = paletteStrip(paletteOptions({ first: 'grouping', firstValue: '' })[0], { colours: eight });
    assert.deepEqual([grouping.blocks, grouping.more, grouping.count], [eight, 0, 8]);
});

test('a stock discrete palette shows its own colors; a map with no length has no blocks; an unknown id has no strip', () => {
    const entries = paletteOptions({ first: 'default', firstValue: '', discrete: ['Set1'], continuous: ['viridis'], hue: true, current: 'future' });
    assert.deepEqual(paletteStrip(entryOf(entries, 'Set1'), { stock: (n) => STOCK[n] || null }).blocks, STOCK.Set1);
    for (const id of ['viridis', 'hue']) {
        const s = paletteStrip(entryOf(entries, id));
        assert.deepEqual([s.sampled, s.blocks.length, s.count], [true, 0, 0], id);
    }
    assert.equal(paletteStrip(entryOf(entries, 'future')).unknown, true);
    // DutchField passes the red-green bar in every color: its strip is underlined all along, as a Tol set's is
    const dutch = paletteStrip({ value: 'DutchField', kind: 'stock' }, { stock: () => ['#e60049', '#0bb4ff', '#50e991', '#e6d800', '#9b19f5', '#ffa300', '#dc0ab4', '#b3d4ff', '#00bfa0'] });
    assert.deepEqual([dutch.count, dutch.checked], [9, 9]);
    assert.equal(paletteStrip({ value: 'Set1', kind: 'stock' }, { stock: () => ['#e41a1c', '#377eb8'] }).checked, 0);
    assert.equal(paletteStrip(entryOf(entries, 'Set1')).sampled, true);     // no colors known for it: drawn as a map, not as nothing
});

test('the words of a strip: the count column and the accessible name', () => {
    const entries = paletteOptions({ first: 'default', firstValue: '', discrete: ['Set1'], continuous: ['viridis'], current: 'future' });
    const count = (id, ctx) => W.countText(paletteStrip(entryOf(entries, id), ctx));
    const name = (id, text, ctx) => W.optionName(text, paletteStrip(entryOf(entries, id), ctx));
    assert.equal(count(''), '64');
    assert.equal(count('tol-muted'), '9');
    assert.equal(count('classic'), '20');
    assert.equal(count('viridis'), 'any');
    assert.equal(name('', 'Default colors'), 'Default colors, 64 colors, the first 24 colorblind-checked');
    assert.equal(name('tol-muted', 'Tol muted'), 'Tol muted, 9 colors, colorblind-checked');
    assert.equal(name('classic', 'Classic'), 'Classic, 20 colors');
    assert.equal(name('viridis', 'viridis'), 'viridis, any number of colors');
    assert.equal(name('future', 'future'), 'future');
    assert.equal(W.optionName('Dataset colors', { count: 8, checked: 0, plus: false }), 'Dataset colors, 8 colors');
    assert.equal(W.optionName('One', { count: 1, checked: 0, plus: false }), 'One, 1 color');
    assert.equal(W.moreText(10), '+10');
    assert.equal(W.legend, 'Underlined colors are colorblind-checked.');
});

// ------------------------------------------------------------------------------- the default, however it is stored

const { isDefaultPalette } = await import('../../../static/js/utils/palettes.js');

test('the default stored as nothing, "" or "default" is the top entry of a menu that starts with Default colors: no entry is added', () => {
    for (const model of [{ first: 'default', firstValue: '' }, { first: 'default', firstValue: 'uns' }, { binned: true, firstValue: '', continuous: ['plasma'] }]) {
        const base = paletteOptions(model);
        for (const stored of [undefined, '', 'default']) {
            const entries = paletteOptions({ ...model, current: stored });
            assert.deepEqual(entries.map((e) => e.value), base.map((e) => e.value), `${JSON.stringify(model)} with ${JSON.stringify(stored)}`);
        }
    }
});

test('where the first entry is Dataset or Grouping colors the explicit Default entry is the one "default" selects, and none is added', () => {
    for (const first of ['dataset', 'grouping']) {
        const base = paletteOptions({ first, firstValue: '' }).map((e) => e.value);
        assert.deepEqual(paletteOptions({ first, firstValue: '', current: 'default' }).map((e) => e.value), base);
        assert.equal(base.filter((v) => v === 'default').length, 1);
    }
});

test('a palette no list has is still added as the current choice; isDefaultPalette says which stored values mean the default', () => {
    assert.equal(paletteOptions({ first: 'default', firstValue: '', current: 'from-the-future' }).at(-1).value, 'from-the-future');
    assert.deepEqual([undefined, '', 'default', 'classic', 'uns'].map(isDefaultPalette), [true, true, true, false, false]);
});

// ------------------------------------------------------------------------------------- sampled strips (U2, design 11.2)

test('a sampled entry has the stops it is sampled into, or no strip at all when it cannot be sampled', () => {
    const entries = paletteOptions({ first: 'default', firstValue: '', continuous: ['viridis', 'RdBu'], chroma: ['chroma:Spectral', 'chroma:Gone'], hue: true });
    const sample = (name) => (name === 'chroma:Gone' ? null : Array.from({ length: 17 }, (_, i) => `#${(i + 16).toString(16).padStart(2, '0')}0000`));
    for (const e of entries.filter((x) => x.kind === 'sampled')) {
        const s = paletteStrip(e, { sample });
        if (e.value === 'chroma:Gone') assert.deepEqual([s.unknown, s.stops.length, s.blocks.length], [true, 0, 0], 'a name that cannot be sampled: no strip, never an empty box');
        else assert.deepEqual([s.sampled, s.stops.length, s.blocks.length], [true, 17, 0], e.value);
    }
    assert.deepEqual(paletteStrip(entries.find((e) => e.value === 'viridis')).stops, [], 'without a sampler the model has no stops (it cannot import one)');
});

test('U3: Chroma.js palettes are listed in the folded group while LIST_CHROMA_PALETTES is on; a stored one is the current choice and is drawn when it is not listed', async () => {
    const { LIST_CHROMA_PALETTES } = await import('../../../static/js/utils/palettes.js');
    const model = { first: 'default', firstValue: '', discrete: DISCRETE, continuous: ['viridis'], chroma: ['chroma:OrRd', 'chroma:Spectral'], hue: true };
    const listed = paletteOptions(model).filter((e) => e.value.startsWith('chroma:'));
    assert.equal(listed.length > 0, LIST_CHROMA_PALETTES, 'the one switch decides');
    assert.ok(listed.every((e) => e.group === 'From a color map' && e.collapsed));
    // a link that stores one the list does not have: it is the current choice, as a sampled palette (a strip), not an unknown id
    const current = paletteOptions({ ...model, chroma: [], current: 'chroma:Spectral' }).at(-1);
    assert.deepEqual([current.value, current.kind, current.group], ['chroma:Spectral', 'sampled', null]);
    assert.equal(current.title, undefined, 'it is not the "not in this version" note');
    // a name nobody knows still is the unknown note
    assert.equal(paletteOptions({ ...model, current: 'from-the-future' }).at(-1).kind, 'unknown');
});

test('U3: the default list of a Cell Plot palette menu is short: the folded group counts once as its heading', () => {
    const entries = paletteOptions({ first: 'dataset', firstValue: 'uns', hue: true, discrete: ['Accent', 'Dark2', 'Paired'], continuous: Array.from({ length: 77 }, (_, i) => `map${i}`), chroma: Array.from({ length: 72 }, (_, i) => `chroma:C${i}`) });
    const shown = entries.filter((e) => !e.collapsed).length + 1;      // the folded group is one heading row
    assert.ok(shown <= 35, `${shown} rows`);
});

// --- a factor with a stored start of the default palette (design 12c.4) --------------------------------------------------------------

test('a factor with a start: the first entry says which colour it starts at, and the explicit Default is listed to take it back', () => {
    const plain = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE });
    assert.equal(first(plain).text, 'Default colors');
    assert.equal(plain.some((e) => e.value === 'default'), false, 'no start: no explicit Default');
    const started = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE, start: 6 });
    assert.deepEqual([first(started).value, first(started).text], ['', 'Default colors, from color 7']);
    assert.equal(first(started).start, 6, 'the strip previews the colours from there');
    const explicit = started.find((e) => e.value === 'default');
    assert.deepEqual([explicit.text, explicit.kind], ['Default colors', 'registry']);
    assert.equal(explicit.start, undefined, 'and previews the plain default');
});

test('the strip of the default entry starts at the stored colour', () => {
    const entry = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE, start: 3 })[0];
    const plain = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE })[0];
    return import('../../../static/js/utils/palettes.js').then(({ paletteStrip }) => {
        const a = paletteStrip(plain);
        const b = paletteStrip(entry);
        assert.deepEqual(b.blocks.slice(0, 3), a.blocks.slice(3, 6));
    });
});
