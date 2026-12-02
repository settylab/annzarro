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
    assert.equal(first(dataset).title, 'Colors stored with the dataset (uns.leiden_colors)');
    const grouping = paletteOptions({ first: 'grouping', firstValue: '', discrete: DISCRETE, of: { title: 'Grouping 1' } });
    assert.deepEqual([first(grouping).value, first(grouping).text, first(grouping).title], ['', 'Grouping colors', 'The colors of Grouping 1']);
    const none = paletteOptions({ first: 'default', firstValue: '', discrete: DISCRETE });
    assert.deepEqual([first(none).value, first(none).text], ['', 'Default colors']);
    assert.equal(first(none).title, 'Okabe-Ito colors first. The first 10 are colorblind-checked.');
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
    assert.deepEqual(group('More palettes'), ['classic', 'hue', 'Set1', 'tab10', 'Dark2', 'viridis']);
    assert.equal(entries.find((e) => e.value === 'classic').text, 'Classic');
    assert.equal(entries.find((e) => e.value === 'classic').title, "AnnZarro's default colors before 0.8.3");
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
    assert.equal(paletteNote('', 12, 'Levels'), 'The first 10 colors are colorblind-checked. Levels 11 to 12 are not.');
    assert.equal(paletteNote('tol-muted', 9, 'Levels'), null);
    assert.equal(paletteNote('tol-muted', 10, 'Groups'), 'Tol muted has 9 colors. Group 10 takes a generated color, which is not colorblind-checked.');
    assert.equal(paletteNote('tol-muted', 12, 'Groups'), 'Tol muted has 9 colors. Groups 10 to 12 take generated colors, which are not colorblind-checked.');
    assert.equal(paletteNote('classic', 21, 'Levels'), 'Classic has 20 colors. Level 21 takes a generated color.');
    assert.equal(paletteNote('', 11, 'Levels'), 'The first 10 colors are colorblind-checked. Level 11 is not.');
    assert.equal(paletteNote('classic', 25, 'Levels'), 'Classic has 20 colors. Levels 21 to 25 take generated colors.');
    assert.equal(paletteNote('', 70, 'Groups'), 'More than 64 groups: colors repeat every 64.');
    assert.equal(paletteNote('Set1', 5, 'Levels'), null, 'a stock palette has no note of its own');
    assert.equal(W.notes.saved(1), '1 group keeps its saved color.');
    assert.equal(W.notes.saved(3), '3 groups keep their saved colors.');
});
