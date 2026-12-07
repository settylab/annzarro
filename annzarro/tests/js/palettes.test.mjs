/**
 * The categorical palettes (utils/palettes.js, design-next palette-unify-083 section 4): the order of the default is
 * pinned, the former default is kept bit for bit as 'classic', the checked prefix of every palette meets the colour-blind
 * bar (Machado 2009 simulation, OKLab distance), and a generated continuation never repeats and never moves.
 *
 * Run:  node --test annzarro/tests/js/palettes.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const P = await import('../../../static/js/utils/palettes.js');
const C = await import('../../../static/js/panels/plot-utilities/colors.js');
const { generateDiscreteColors, groupColours } = C;
const { setColours } = await import('../../../static/js/utils/set-colours.js');
const CLASSIC = JSON.parse(readFileSync(new URL('./fixtures/classic-group-colours.json', import.meta.url), 'utf8'));

// --- the colour-blind check (helpers/cvd.mjs: Machado, Oliveira, Fernandes 2009, severity 1.0, in linear light) ----------------------

const { minimum, adjacent } = await import('./helpers/cvd.mjs');

// --- the default and its order --------------------------------------------------------------------------------------------

test('the default palette is the pinned sequence: Okabe and Ito first, then the former default farthest first', () => {
    assert.deepEqual(P.paletteColours('default', 13), ['#0072b2', '#e69f00', '#009e73', '#cc79a7', '#56b4e9', '#d55e00', '#f0e442',
        '#393b79', '#9edae5', '#8c564b', '#ff9896', '#006d5b', '#9467bd']);
    assert.deepEqual(P.DEFAULT_PALETTE, P.paletteColours('default', 13));
});

test('the default starts with the colours of the Venn and UpSet sets, in their order', () => {
    const sets = setColours(Array.from({ length: 7 }, () => ({})));
    assert.deepEqual(P.paletteColours('default', 7), sets.map((c) => c.toLowerCase()));
});

test('the default, the group colours and an omitted palette are one thing', () => {
    assert.deepEqual(groupColours(20), P.paletteColours('default', 20));
    assert.deepEqual(groupColours(20, 'default'), P.paletteColours('default', 20));
    assert.deepEqual(generateDiscreteColors(20, 'default'), P.paletteColours('default', 20));
});

test('generateDiscreteColors needs a name: no caller falls into another default by omission', () => {
    assert.throws(() => generateDiscreteColors(3), /needs a colormap name/);
    assert.throws(() => generateDiscreteColors(3, ''), /needs a colormap name/);
});

test('the default measures what the design says: the first ten colours are colour-blind-checked', () => {
    const ten = P.paletteColours('default', 10);
    assert.ok(minimum(ten, 'protan') >= 9.5, `protan ${minimum(ten, 'protan')}`);
    assert.ok(minimum(ten, 'deutan') >= 7.5, `deutan ${minimum(ten, 'deutan')}`);
    assert.ok(minimum(ten, 'tritan') >= 8.4, `tritan ${minimum(ten, 'tritan')}`);
    assert.ok(minimum(ten) >= 13.4, `normal ${minimum(ten)}`);
    const thirteen = P.paletteColours('default', 13);
    for (const kind of [undefined, 'protan', 'deutan', 'tritan']) assert.ok(adjacent(thirteen, kind) >= 7.5, `adjacent ${kind}`);
});

test('every palette meets the bar on its first checkedCount colours, and says so truthfully', () => {
    for (const palette of Object.values(P.PALETTES)) {
        const first = P.paletteColours(palette.id, palette.checkedCount);
        if (palette.checkedCount > 1) {
            for (const kind of ['protan', 'deutan']) {
                assert.ok(minimum(first, kind) >= P.CHECKED_MIN_DISTANCE, `${palette.id} under ${kind}: ${minimum(first, kind)}`);
            }
        }
        if (palette.safe) assert.equal(palette.checkedCount, palette.colours.length, `${palette.id} is listed as colour-blind-safe`);
    }
    // the bar is not vacuous: the former default fails it
    assert.ok(minimum(P.paletteColours('classic', 10), 'protan') < P.CHECKED_MIN_DISTANCE);
});

// --- classic: the former default, bit for bit ------------------------------------------------------------------------------

test('classic equals the former default for n = 1, 10, 20, 21, 64, 84', () => {
    for (const [n, colours] of Object.entries(CLASSIC)) {
        assert.deepEqual(P.paletteColours('classic', Number(n)), colours, `n = ${n}`);
        assert.deepEqual(groupColours(Number(n), 'classic'), colours, `groupColours ${n}`);
    }
});

test('a stock palette is underlined as checked exactly when all its colours meet the bar (DutchField)', () => {
    const stock = generateStock();
    for (const [name, colours] of Object.entries(stock)) {
        const passes = minimum(colours, 'protan') >= P.CHECKED_MIN_DISTANCE && minimum(colours, 'deutan') >= P.CHECKED_MIN_DISTANCE;
        assert.equal(P.STOCK_CHECKED[name] || 0, passes ? colours.length : 0, `${name}: protan ${minimum(colours, 'protan').toFixed(1)}, deutan ${minimum(colours, 'deutan').toFixed(1)}`);
    }
    for (const name of Object.keys(P.STOCK_CHECKED)) assert.ok(stock[name], `${name} is no stock palette`);
});

function generateStock() {
    const { discreteColours, listAvailableColormaps } = C;
    return Object.fromEntries(listAvailableColormaps()['Discrete Palettes'].map((n) => [n, discreteColours(n)]));
}

// --- continuation ----------------------------------------------------------------------------------------------------------

test('every palette is prefix-stable and repeats no colour before 64', () => {
    for (const id of Object.keys(P.PALETTES)) {
        const full = P.paletteColours(id, 64);
        assert.equal(new Set(full.map((c) => c.toLowerCase())).size, 64, `${id} has equal colours`);
        for (const n of [1, 5, 9, 13, 20, 21, 40]) assert.deepEqual(P.paletteColours(id, n), full.slice(0, n), `${id} prefix ${n}`);
        assert.deepEqual(P.paletteColours(id, 100).slice(0, 64), full, `${id} grows without moving`);
    }
});

test('generated colours keep their distance from the palette own colours (not classic, which stays as it was)', () => {
    for (const id of ['default', 'tol-bright', 'tol-vibrant', 'tol-muted']) {
        const own = P.PALETTES[id].colours;
        for (const colour of P.paletteColours(id, 64).slice(own.length)) {
            for (const mine of own) assert.ok(P.deltaE(P.oklab(colour), P.oklab(mine)) >= P.CONTINUATION_DELTA_E, `${id}: ${colour} is near ${mine}`);
        }
    }
});

test('an id this build does not know gives the default; a palette id is known by isCategoricalPalette', () => {
    assert.deepEqual(P.paletteColours('no-such', 5), P.paletteColours('default', 5));
    assert.ok(P.isCategoricalPalette('tol-muted') && P.isCategoricalPalette('default') && !P.isCategoricalPalette('Set1'));
    assert.ok(!P.isCategoricalPalette('constructor'));
});

test('the colour-blind simulation reproduces the numbers of the design (the seven Okabe and Ito colours)', () => {
    const seven = P.paletteColours('default', 7);
    const near = (got, want) => assert.ok(Math.abs(got - want) < 0.15, `${got} vs ${want}`);
    near(minimum(seven), 15.6); near(minimum(seven, 'protan'), 9.6); near(minimum(seven, 'deutan'), 7.6); near(minimum(seven, 'tritan'), 8.5);
});
