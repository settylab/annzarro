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

test('the default palette is the 64 pinned colours in order (color k: hue k mod 8, shade k div 8)', () => {
    assert.deepEqual(P.paletteColours('default', 64), [
        '#0072b2', '#e69f00', '#009e73', '#cc79a7', '#56b4e9', '#d55e00', '#f0e442', '#393b79',
        '#5389ee', '#f8c495', '#84bb8e', '#781a4e', '#67e6ec', '#945353', '#4f5017', '#6d39a7',
        '#a1c1f5', '#b07c55', '#8efabc', '#ab449b', '#1f5f75', '#a02533', '#c5c663', '#7765d8',
        '#607db6', '#896424', '#4bbf60', '#93356e', '#45a2ba', '#bd5650', '#aa9937', '#918eda',
        '#0e3896', '#cea462', '#63e59f', '#f176bd', '#4bcbdf', '#f59b98', '#8f842d', '#9f72dc',
        '#3061c8', '#6c4b31', '#64a671', '#e5a9d8', '#6ab0c3', '#df7a7c', '#e8d47a', '#5d4889',
        '#70a0f0', '#ddb982', '#2f5a46', '#c65f9f', '#86d4f0', '#752112', '#767742', '#b69edb',
        '#45628c', '#f4b146', '#44825f', '#6a3861', '#339196', '#f2774b', '#d2d94e', '#6153b2']);
    assert.equal(P.paletteColours('default', 64).length, 64);
    assert.deepEqual(P.DEFAULT_PALETTE, P.paletteColours('default', 64));
    // the first 8 are unchanged: the seven Okabe-Ito colours and the indigo
    assert.deepEqual(P.paletteColours('default', 8),
        ['#0072b2', '#e69f00', '#009e73', '#cc79a7', '#56b4e9', '#d55e00', '#f0e442', '#393b79']);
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

test('the default measures what the design says: prefix minima, checkedCount 24 not 25, and family shades', () => {
    const all = P.paletteColours('default', 64);
    // prefix minima at n = 8, 16, 24, 32, 64: normal / protan / deutan / tritan
    const bar = { 8: [15.6, 9.6, 7.6, 8.5], 16: [11.8, 6.9, 6.8, 4.5], 24: [8.7, 5.4, 5.3, 4.5], 32: [7.9, 4.4, 4.4, 3.5], 64: [5.3, 2.8, 2.8, 2.4] };
    for (const n of Object.keys(bar).map(Number)) {
        const cs = all.slice(0, n);
        const [nm, pr, de, tr] = bar[n];
        assert.ok(minimum(cs) >= nm - 0.1, `n=${n} normal ${minimum(cs)} < ${nm}`);
        assert.ok(minimum(cs, 'protan') >= pr - 0.1, `n=${n} protan ${minimum(cs, 'protan')} < ${pr}`);
        assert.ok(minimum(cs, 'deutan') >= de - 0.1, `n=${n} deutan ${minimum(cs, 'deutan')} < ${de}`);
        assert.ok(minimum(cs, 'tritan') >= tr - 0.1, `n=${n} tritan ${minimum(cs, 'tritan')} < ${tr}`);
    }
    // the first ten by themselves (n=8 says nothing of the 9th and 10th): normal / protan / deutan / tritan
    const ten = all.slice(0, 10);
    assert.ok(minimum(ten) >= 11.9, `first10 normal ${minimum(ten)}`);
    assert.ok(minimum(ten, 'protan') >= 9.5, `first10 protan ${minimum(ten, 'protan')}`);
    assert.ok(minimum(ten, 'deutan') >= 7.5, `first10 deutan ${minimum(ten, 'deutan')}`);
    assert.ok(minimum(ten, 'tritan') >= 4.4, `first10 tritan ${minimum(ten, 'tritan')}`);
    // the app's own bar of CHECKED_MIN_DISTANCE under protan and deutan: the first 24 pass, 25 do not
    const underBar = (cs) => Math.min(minimum(cs, 'protan'), minimum(cs, 'deutan'));
    assert.ok(underBar(all.slice(0, 24)) >= P.CHECKED_MIN_DISTANCE, `checkedCount 24 under bar ${underBar(all.slice(0, 24))}`);
    assert.ok(underBar(all.slice(0, 25)) < P.CHECKED_MIN_DISTANCE, `25 would be over bar ${underBar(all.slice(0, 25))}`);
    // within a family (one hue, k mod 8), the first m shades keep the design's distances (worst family)
    const famBar = { 2: [11.8, 8.4, 8.9, 9.6], 3: [8.7, 8.4, 5.3, 9.1], 4: [7.9, 4.4, 5.1, 4.0], 5: [6.1, 3.6, 4.6, 4.0], 8: [5.3, 3.6, 3.2, 2.6] };
    for (let h = 0; h < 8; h++) {
        const fam = [];
        for (let k = h; k < 64; k += 8) fam.push(all[k]);
        for (const m of Object.keys(famBar).map(Number)) {
            const cs = fam.slice(0, m);
            const [nm, pr, de, tr] = famBar[m];
            assert.ok(minimum(cs) >= nm - 0.1, `family ${h} m=${m} normal ${minimum(cs)} < ${nm}`);
            assert.ok(minimum(cs, 'protan') >= pr - 0.1, `family ${h} m=${m} protan ${minimum(cs, 'protan')} < ${pr}`);
            assert.ok(minimum(cs, 'deutan') >= de - 0.1, `family ${h} m=${m} deutan ${minimum(cs, 'deutan')} < ${de}`);
            assert.ok(minimum(cs, 'tritan') >= tr - 0.1, `family ${h} m=${m} tritan ${minimum(cs, 'tritan')} < ${tr}`);
        }
    }
    // neighbors in the list of all 64 keep the design's distances; nearer than before in normal, protan and deutan vision, farther in tritan
    assert.ok(adjacent(all) >= 9.2 - 0.1, `neighbors normal ${adjacent(all)}`);
    assert.ok(adjacent(all, 'protan') >= 3.8 - 0.1, `neighbors protan ${adjacent(all, 'protan')}`);
    assert.ok(adjacent(all, 'deutan') >= 5.5 - 0.1, `neighbors deutan ${adjacent(all, 'deutan')}`);
    assert.ok(adjacent(all, 'tritan') >= 4.2 - 0.1, `neighbors tritan ${adjacent(all, 'tritan')}`);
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
    return Object.fromEntries(listAvailableColormaps()['Discrete palettes'].map((n) => [n, discreteColours(n)]));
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
