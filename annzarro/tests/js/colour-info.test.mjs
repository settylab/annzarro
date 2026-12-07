/**
 * What palettes and color maps say about themselves (static/js/utils/colour-info.js, palette-info-085): every entry the menus
 * offer has a text, none is left over, the shape of the words, and the facts a text claims (colorblind-safe or not, a gray that
 * looks like "no value", the lightness of a map) hold against the colors themselves. No text names a version.
 *
 * Run:  node --test annzarro/tests/js/colour-info.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, statusText: 'offline in test' });   // config.js asks the server
const { Config } = await import('../../../static/js/config.js');
const I = await import('../../../static/js/utils/colour-info.js');
const P = await import('../../../static/js/utils/palettes.js');
const C = await import('../../../static/js/panels/plot-utilities/colors.js');
const { scaleStops, colourAt } = await import('../../../static/js/utils/color-scales.js');
const { NO_COLOUR } = await import('../../../static/js/utils/grouping-colours.js');
const { minimum, dist, lab } = await import('./helpers/cvd.mjs');

const LISTS = C.listAvailableColormaps();
const STOCK = LISTS['Discrete Palettes'];
const SAMPLED = LISTS['Continuous Palettes'];
const MAPS = Config.DEFAULTS.COLOR_SCALES;
const OF = { key: 'leiden', title: 'Grouping 1' };

// the menu models of the app (ui/palette-picker.js callers), as paletteOptions takes them
const MODELS = [
    ['cell plot, dataset first', { first: 'dataset', firstValue: 'uns', discrete: STOCK, continuous: SAMPLED, chroma: [], hue: true, of: OF }],
    ['cell plot, grouping first', { first: 'grouping', firstValue: '', discrete: STOCK, continuous: SAMPLED, hue: true, of: OF }],
    ['cell plot, default first', { first: 'default', firstValue: '', discrete: STOCK, continuous: SAMPLED, hue: true }],
    ['count plot', { first: 'default', firstValue: '', discrete: STOCK }],
    ['factor, categorical', { first: 'dataset', firstValue: '', discrete: STOCK, of: OF }],
    ['factor, binned', { binned: true, firstValue: '', continuous: SAMPLED }],
    ['a stored Chroma.js palette', { first: 'default', firstValue: '', discrete: STOCK, current: 'chroma:OrRd' }],
    ['a stored unknown id', { first: 'default', firstValue: '', discrete: STOCK, current: 'from-the-future' }]
];
const countOf = (e) => P.paletteStrip(e, { stock: C.discreteColours }).count;
const infoOf = (e, binned) => I.paletteInfo(e, { count: countOf(e), binned: !!binned, of: e.of || {} });
const keyOf = (e) => (e.kind === 'registry' ? (e.value === 'classic' || e.value.startsWith('tol-') ? e.value : 'default')
    : e.binned ? 'binned' : e.value === 'hue' ? 'hue' : e.value.startsWith('chroma:') ? 'chroma' : e.kind);

// every text the module holds, with a label: [label, field, text]
function allTexts() {
    const out = [];
    const take = (label, info, ctx = { key: 'k', title: 't', startsWith: 'Portland' }) => {
        for (const f of ['is', 'use', 'note']) {
            const text = typeof info[f] === 'function' ? info[f](ctx) : info[f];
            if (text) out.push([label, f, text]);
        }
    };
    for (const [k, v] of Object.entries(I.PALETTE_INFO)) take(`PALETTE_INFO.${k}`, v);
    for (const [k, v] of Object.entries(I.STOCK_INFO)) take(`STOCK_INFO.${k}`, v);
    for (const [k, v] of Object.entries(I.SAMPLED_FAMILIES)) take(`SAMPLED_FAMILIES.${k}`, v);
    for (const [k, v] of Object.entries(I.SAMPLED_NOTES)) out.push([`SAMPLED_NOTES.${k}`, 'note', v.note]);
    for (const [k, v] of Object.entries(I.MAP_INFO)) take(`MAP_INFO.${k}`, v);
    return out;
}

// ---------------------------------------------------------------------------------------------------------- 1. every entry has info

test('every entry of every palette menu has a text with a name and a first line', () => {
    for (const [model, q] of MODELS) {
        const entries = P.paletteOptions(q);
        assert.ok(entries.length > 3, model);
        for (const e of entries) {
            const info = infoOf(e, q.binned);
            assert.ok(info, `${model}: ${e.value} has no info`);
            assert.equal(info.name, e.text);
            assert.ok(info.lines.length && info.lines[0].text, `${model}: ${e.value} has no first line`);
        }
    }
});

test('every map of the Map menu has a text', () => {
    assert.equal(MAPS.length, 21);
    for (const m of MAPS) {
        const info = I.mapInfo(m);
        assert.ok(info && info.lines[0].text, m);
        assert.equal(info.name, m);
    }
    assert.equal(I.mapInfo('nope'), null);
});

test('the folded heading says what is inside it', () => {
    const info = I.paletteGroupInfo('From a color map');
    assert.equal(info.name, 'From a color map');
    assert.match(info.lines.map((l) => l.text).join(' '), /cut into as many colors as there are categories/);
});

// ---------------------------------------------------------------------------------------------------------- 2. no orphans

test('no text is left over: every key names a palette, a map or an entry some menu reaches', () => {
    assert.deepEqual(Object.keys(I.STOCK_INFO).sort(), [...STOCK].sort());
    assert.deepEqual(Object.keys(I.SAMPLED_FAMILY_OF).sort(), [...SAMPLED].sort());
    for (const name of Object.keys(I.SAMPLED_NOTES)) assert.ok(SAMPLED.includes(name), `a note for ${name}, which is no map`);
    const used = new Set(Object.values(I.SAMPLED_FAMILY_OF));
    for (const family of Object.keys(I.SAMPLED_FAMILIES)) assert.ok(used.has(family), `family ${family} has no map`);
    assert.deepEqual(Object.keys(I.MAP_INFO).sort(), [...MAPS].sort());
    const reached = new Set(['fromMap']);                  // the folded heading, asked for by name
    for (const [, q] of MODELS) for (const e of P.paletteOptions(q)) reached.add(keyOf(e));
    assert.deepEqual(Object.keys(I.PALETTE_INFO).filter((k) => !reached.has(k)), [], 'a text no menu reaches');
});

test('a map name is in one family only', () => {
    const seen = new Map();
    for (const [family, f] of Object.entries(I.SAMPLED_FAMILIES)) for (const m of f.maps.split(' ')) {
        assert.ok(!seen.has(m), `${m} is in ${seen.get(m)} and ${family}`);
        seen.set(m, family);
    }
});

// ---------------------------------------------------------------------------------------------------------- 3. shape

const RESERVED = /^(Default colors|Dataset colors|Grouping colors|Classic|Colorblind-safe|More palettes|Evenly spaced hues)/;

test('every is and use is a whole sentence, an entry is short, spelling is US, no text starts with a menu word', () => {
    const texts = allTexts();
    assert.ok(texts.length > 150);
    for (const [label, field, text] of texts) {
        if (field !== 'note') assert.ok(text.endsWith('.'), `${label}.${field} does not end with a full stop: ${text}`);
        assert.ok(!/colour|grey|centre|neighbour/.test(text), `${label}.${field} is not US spelling: ${text}`);
        assert.ok(!RESERVED.test(text), `${label}.${field} starts with a menu word`);
    }
    const bySource = new Map();
    for (const [label, field, text] of texts) bySource.set(label, (bySource.get(label) || 0) + (field === 'note' ? text.length : text.length));
    for (const [label, n] of bySource) assert.ok(n <= 320, `${label} is ${n} characters`);
});

test('no text a user can read names a version or says "since"', () => {
    const seen = [];
    for (const [, q] of MODELS) for (const e of P.paletteOptions(q)) { const i = infoOf(e, q.binned); if (i) seen.push(...i.lines.map((l) => l.text)); }
    for (const m of MAPS) seen.push(...I.mapInfo(m, { reversed: true, startsWith: 'Portland' }).lines.map((l) => l.text));
    seen.push(...allTexts().map((t) => t[2]));
    for (const text of seen) assert.ok(!/\b\d+\.\d+|\bv\d|\bsince\b/i.test(text), `a version in: ${text}`);
});

test('the guide link points at a section of the user guide', () => {
    for (const url of Object.values(I.GUIDE)) assert.match(url, /^https:\/\/annzarro\.readthedocs\.io\/en\/latest\/user-guide\/[a-z-]+\.html#[a-z-]+$/);
});

// ---------------------------------------------------------------------------------------------------------- 4. facts: palettes

const own = (id) => (P.PALETTES[id] ? P.PALETTES[id].colours : C.discreteColours(id));
const checked = (colours) => minimum(colours, 'protan') >= P.CHECKED_MIN_DISTANCE && minimum(colours, 'deutan') >= P.CHECKED_MIN_DISTANCE;
const textOf = (info) => ['is', 'use', 'note'].map((f) => info[f]).filter((t) => typeof t === 'string').join(' ');
const FIXED = [...['classic', 'tol-bright', 'tol-vibrant', 'tol-muted'].map((id) => [id, I.PALETTE_INFO[id]]), ...Object.entries(I.STOCK_INFO)];

test('rg is "pass" exactly when every color meets the red-green bar, and the words agree with it', () => {
    assert.ok(checked(own('default').slice(0, 10)) && !checked(own('default')), 'the default is checked to its 10th color and no further');
    assert.equal(I.PALETTE_INFO.default.facts.rg, 'part');
    for (const [id, info] of FIXED) {
        const pass = checked(own(id));
        assert.equal(info.facts.rg, pass ? 'pass' : 'fail', `${id}: protan ${minimum(own(id), 'protan').toFixed(1)}, deutan ${minimum(own(id), 'deutan').toFixed(1)}`);
        const words = textOf(info);
        assert.equal(words.includes('Distinct under red-green'), pass, `${id}: "Distinct under red-green" and the colors disagree`);
        assert.equal(/not colorblind-safe/i.test(words), !pass, `${id}: "Not colorblind-safe" and the colors disagree`);
        const tritanOk = minimum(own(id), 'tritan') >= P.CHECKED_MIN_DISTANCE;
        if (pass && words.includes('blue-yellow')) assert.equal(words.includes('and blue-yellow'), tritanOk, `${id}: the blue-yellow claim disagrees with the colors`);
    }
    for (const id of ['dataset', 'grouping', 'binned', 'hue', 'chroma', 'fromMap']) assert.equal(I.PALETTE_INFO[id].facts.rg, null, id);
});

const chroma = (hex) => 100 * Math.hypot(lab(hex)[1], lab(hex)[2]);

test('nearNoValue names the gray within 8 of the gray of cells without a value, and the words say so exactly then', () => {
    for (const [id, info] of [['default', I.PALETTE_INFO.default], ...FIXED]) {
        const near = own(id).map((c) => [c, dist(c, NO_COLOUR)]).filter(([c, d]) => d < 8 && chroma(c) < 3).sort((a, b) => a[1] - b[1]);
        assert.equal(info.facts.nearNoValue, near.length ? near[0][0] : null, `${id}: ${JSON.stringify(near)}`);
        assert.equal(/gray of cells without a value/.test(textOf(info)), near.length > 0, `${id}: the words and the colors disagree`);
    }
    assert.ok(dist(I.STOCK_INFO.Set1.facts.nearNoValue, NO_COLOUR) < 2);
    assert.ok(dist(I.STOCK_INFO.tab20c.facts.nearNoValue, NO_COLOUR) < 0.5);
});

test('Plotly and tab10 are the same ten colors', () => {
    assert.deepEqual(C.discreteColours('Plotly'), C.discreteColours('tab10'));
    assert.match(textOf(I.STOCK_INFO.Plotly), /the same ten as tab10/);
});

test('the sampled maps that share colors say so', () => {
    const same = (a, b) => assert.deepEqual(C.generateDiscreteColors(17, a), C.generateDiscreteColors(17, b), `${a} and ${b}`);
    same('Grays', 'Greys');
    for (const m of ['grey', 'gist_gray', 'gist_grey']) same('gray', m);
    for (const m of ['gist_yarg', 'gist_yerg']) same('binary', m);
    assert.match(I.SAMPLED_NOTES.Grays.note, /The same colors as Greys/);
});

test('a cyclic family member ends on the color it starts with', () => {
    for (const m of I.SAMPLED_FAMILIES.cyclic.maps.split(' ')) {
        const c = C.generateDiscreteColors(17, m);
        assert.ok(P.deltaE(P.oklab(c[0]), P.oklab(c[16])) < 2, m);
    }
});

test('the sampled diverging maps whose ends are hard to tell apart have a note, and the others do not claim it', () => {
    const ends = (m, kind) => { const c = C.generateDiscreteColors(17, m); return dist(c[0], c[16], kind); };
    assert.ok(ends('RdYlGn', 'deutan') < 5 && ends('RdGy', 'protan') < 5);
    for (const m of I.SAMPLED_FAMILIES['brewer-div'].maps.split(' ').filter((x) => !['RdYlGn', 'RdGy', 'BrBG'].includes(x))) {
        assert.ok(ends(m, 'protan') >= 5 && ends(m, 'deutan') >= 5, `${m} ends`);
    }
});

// ---------------------------------------------------------------------------------------------------------- 4b. facts: maps

const SAMPLES = 17;
const toHex = (rgb) => `#${rgb.match(/\d+/g).slice(0, 3).map((x) => Number(x).toString(16).padStart(2, '0')).join('')}`;
const lightnessOf = (map) => {
    const stops = scaleStops(map);
    return Array.from({ length: SAMPLES }, (_, i) => lab(toHex(colourAt(stops, i / (SAMPLES - 1))))[0]);
};
function shape(L, tol = 0.005) {
    const steps = L.slice(1).map((x, i) => x - L[i]);
    const signs = steps.filter((d) => Math.abs(d) > tol).map((d) => Math.sign(d));
    const flips = signs.filter((s, i) => i && s !== signs[i - 1]).length;
    if (flips === 0) return signs[0] > 0 ? 'up' : 'down';
    return flips === 1 && signs[0] > 0 ? 'peak' : 'mixed';
}
const stepCV = (map) => {
    const colours = Array.from({ length: SAMPLES }, (_, i) => toHex(colourAt(scaleStops(map), i / (SAMPLES - 1))));
    const steps = colours.slice(1).map((c, i) => dist(colours[i], c));
    const mean = steps.reduce((a, b) => a + b, 0) / steps.length;
    return Math.sqrt(steps.reduce((a, b) => a + (b - mean) ** 2, 0) / steps.length) / mean;
};

test('a map\'s lightness, as drawn low to high, is what its facts say', () => {
    for (const m of MAPS) assert.equal(shape(lightnessOf(m)), I.MAP_INFO[m].facts.lightness, m);
});

test('the words about grayscale need a lightness that runs one way', () => {
    for (const m of MAPS) {
        const words = textOf(I.MAP_INFO[m]);
        if (/grayscale print|Reads correctly.*grayscale/.test(words)) assert.ok(['up', 'down'].includes(I.MAP_INFO[m].facts.lightness), m);
        if (/the order is lost in grayscale/.test(words)) assert.equal(I.MAP_INFO[m].facts.lightness, 'peak', m);
    }
});

test('Hot is less even than Inferno, as its note says; the uniform maps are even', () => {
    assert.ok(stepCV('Hot') > 2 * stepCV('Inferno'), `${stepCV('Hot')} against ${stepCV('Inferno')}`);
    for (const m of ['Viridis', 'Plasma', 'Cividis']) assert.ok(stepCV(m) < 0.15, m);
    assert.match(I.MAP_INFO.Hot.note, /uneven/);
});

test('RdBu is blue at the low end and red at the high end, the opposite of the sampled RdBu', () => {
    const stops = scaleStops('RdBu');
    const rgb = (c) => c.match(/\d+/g).map(Number);
    assert.ok(rgb(stops[0][1])[2] > rgb(stops[0][1])[0], 'blue low');
    assert.ok(rgb(stops[stops.length - 1][1])[0] > rgb(stops[stops.length - 1][1])[2], 'red high');
    const sampled = C.generateDiscreteColors(17, 'RdBu');
    assert.ok(parseInt(sampled[0].slice(1, 3), 16) > parseInt(sampled[0].slice(5, 7), 16), 'the sampled RdBu starts red');
});

// ---------------------------------------------------------------------------------------------------------- 5. the readers

const joined = (info) => info.lines.map((l) => l.text).join(' ');

test('a palette past its own colors says generated colors follow, and that they are not checked for a checked palette', () => {
    const entries = P.paletteOptions(MODELS[2][1]);
    const at = (v) => infoOf(entries.find((e) => e.value === v));
    assert.match(joined(at('tol-muted')), /Past its 9 colors, generated colors follow, which are not colorblind-checked\./);
    assert.match(joined(at('Set1')), /Past its 9 colors, generated colors follow\./);
    assert.ok(!/Past its 9 colors, generated colors follow, which/.test(joined(at('Set1'))));
    assert.match(joined(at('classic')), /Past its 20 colors, generated colors follow\./);
    assert.ok(!/Past its/.test(joined(infoOf(entries[0]))), 'the default has its own sentence about the smaller blocks');
    assert.match(joined(infoOf(entries[0])), /smaller blocks after the gap/);
});

test('a sampled entry says how it takes its colors, and differently in a binned menu', () => {
    const cat = infoOf(P.paletteOptions(MODELS[2][1]).find((e) => e.value === 'viridis'));
    assert.match(joined(cat), /Each category takes an evenly spaced color along the map, so the colors shift when the number of categories changes\./);
    const binned = P.paletteOptions(MODELS[5][1]);
    assert.match(joined(infoOf(binned.find((e) => e.value === 'plasma'), true)), /Each bin takes an evenly spaced color along the map, in order\./);
    assert.match(joined(infoOf(binned[0], true)), /dark purple for the lowest bin/);
});

test('Dataset and Grouping colors name the column and the grouping, and read without them', () => {
    const [ds] = P.paletteOptions(MODELS[0][1]);
    assert.match(joined(infoOf(ds)), /uns\.leiden_colors/);
    const [gr] = P.paletteOptions(MODELS[1][1]);
    assert.match(joined(infoOf(gr)), /The colors of Grouping 1,/);
    const bare = P.paletteOptions({ first: 'dataset', firstValue: 'uns', discrete: [] })[0];
    assert.match(joined(infoOf(bare)), /^The colors stored with the dataset for this column\./);
});

test('a map says Reverse is on while it is, and Portland says it is the starting map only while it is', () => {
    assert.ok(!/Reverse is on/.test(joined(I.mapInfo('RdBu'))));
    assert.match(joined(I.mapInfo('RdBu', { reversed: true })), /Reverse is on: low and high are swapped\./);
    assert.match(joined(I.mapInfo('Portland', { startsWith: 'Portland' })), /The map a Cell or Gene Plot starts with\./);
    assert.ok(!/starts with/.test(joined(I.mapInfo('Portland', { startsWith: 'Viridis' }))));
    assert.match(joined(I.mapInfo('RdBu')), /Center/);
});

test('an unknown id has its reason as the only line, and a stored Chroma.js palette says it is not listed', () => {
    const unknown = P.paletteOptions(MODELS[7][1]).pop();
    assert.deepEqual(I.paletteInfo(unknown).lines.length, 1);
    assert.match(I.paletteInfo(unknown).lines[0].text, /is not in this version\. The default colors are used\./);
    const chroma = P.paletteOptions(MODELS[6][1]).pop();
    assert.match(joined(I.paletteInfo(chroma)), /No longer listed/);
});
