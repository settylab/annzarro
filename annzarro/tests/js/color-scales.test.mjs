/**
 * The Map picker says which way each sequential map runs (utils/color-scales.js).
 *
 * Plotly's Blues runs dark to light, so "pale for little" needs Reverse; the
 * picker read just "Blues". The ends themselves are checked against the loaded
 * Plotly in annzarro/tests/browser/test_colour_scale_direction.py.
 *
 * Run:  node --test annzarro/tests/js/color-scales.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { SEQUENTIAL_LOW_END, scaleDirection, scaleOptionLabel, scaleGradient } from '../../../static/js/utils/color-scales.js';

globalThis.fetch = async () => ({ ok: false, statusText: 'offline in test' });   // config.js asks the server
const { Config } = await import('../../../static/js/config.js');

test('sequential maps are labelled low to high, Reverse included', () => {
    assert.equal(scaleOptionLabel('Blues'), 'Blues (dark → light)');
    assert.equal(scaleOptionLabel('Reds'), 'Reds (light → dark)');
    assert.equal(scaleDirection('Blues', true), 'light → dark');
    assert.equal(scaleDirection('Viridis'), 'dark → light');
});

test('diverging and rainbow maps, the default among them, are not labelled', () => {
    for (const s of ['Portland', 'RdBu', 'Bluered', 'Picnic', 'Jet', 'Rainbow']) {
        assert.equal(scaleOptionLabel(s), s);
        assert.equal(scaleDirection(s, true), null);
    }
    assert.equal(Config.DEFAULTS.COLOR_SCALE, 'Portland');
});

test('every labelled map is one the picker offers', () => {
    for (const s of Object.keys(SEQUENTIAL_LOW_END)) assert.ok(Config.DEFAULTS.COLOR_SCALES.includes(s), s);
});

test('the swatch gradient runs low to high, reversed end for end', () => {
    const stops = [[0, 'rgb(5,10,172)'], [0.35, 'rgb(40,60,190)'], [1, 'rgb(220,220,220)']];
    assert.equal(scaleGradient(stops), 'linear-gradient(to right, rgb(5,10,172) 0%, rgb(40,60,190) 35%, rgb(220,220,220) 100%)');
    assert.equal(scaleGradient(stops, true), 'linear-gradient(to right, rgb(220,220,220) 0%, rgb(40,60,190) 65%, rgb(5,10,172) 100%)');
});

// ---- scaleStops, colourPosition, trackGradient (Values pop-over, 0.8.2) ----
import { scaleStops, colourPosition, colourAt, trackGradient, EXTRA_SCALES } from '../../../static/js/utils/color-scales.js';
import { PLOTLY_SCALE_STOPS } from '../../../static/js/utils/color-scale-stops.js';
import { VOCABULARY as V } from '../../../static/js/utils/vocabulary.js';

test('scaleStops returns stops for every map the app offers, and null for an unknown name', () => {
    const names = Config.DEFAULTS.COLOR_SCALES;
    assert.ok(names.length > 10);
    for (const name of names) {
        const stops = scaleStops(name);
        assert.ok(Array.isArray(stops) && stops.length >= 2, name);
        assert.equal(stops[0][0], 0, name);
        assert.equal(stops[stops.length - 1][0], 1, name);
    }
    assert.equal(scaleStops('Inferno'), EXTRA_SCALES.Inferno);
    assert.equal(scaleStops('RdBu'), PLOTLY_SCALE_STOPS.RdBu);
    assert.equal(scaleStops('toString'), null);
    assert.equal(scaleStops('NoSuchMap'), null);
});

test('colourPosition clamps to the bar', () => {
    assert.equal(colourPosition(5, 0, 10), 0.5);
    assert.equal(colourPosition(-3, 0, 10), 0);
    assert.equal(colourPosition(30, 0, 10), 1);
    assert.equal(colourPosition(1, 1, 1), 0.5);
    assert.equal(colourPosition(0, 1, 1), 0);
    assert.equal(colourPosition(2, 1, 1), 1);
    assert.ok(Number.isNaN(colourPosition(NaN, 0, 1)));
});

test('colourAt blends between stops', () => {
    const stops = [[0, '#000000'], [1, 'rgb(200,100,50)']];
    assert.equal(colourAt(stops, 0), 'rgb(0, 0, 0)');
    assert.equal(colourAt(stops, 0.5), 'rgb(100, 50, 25)');
    assert.equal(colourAt(stops, 1), 'rgb(200, 100, 50)');
});

const linear = { min: 0, max: 100, fromPos: (p) => 100 * p };
const greys = scaleStops('Greys');
const stopColours = (g) => [...g.matchAll(/rgb\((\d+), (\d+), (\d+)\) ([\d.]+)%/g)].map((m) => ({ r: +m[1], at: +m[4] }));

test('trackGradient: low end left of Min, high end right of Max, flipped by Reverse', () => {
    const g = stopColours(trackGradient({ scale: linear, stops: greys, min: 25, max: 75 }));
    assert.equal(g.length, 24);
    assert.equal(g[0].at, 0);
    assert.equal(g[23].at, 100);
    const left = g.filter((s) => s.at <= 25);
    const right = g.filter((s) => s.at >= 75);
    assert.ok(left.every((s) => s.r === 0), 'left of Min is the low end (black)');
    assert.ok(right.every((s) => s.r === 255), 'right of Max is the high end (white)');
    const r = stopColours(trackGradient({ scale: linear, stops: greys, min: 25, max: 75, reversed: true }));
    assert.ok(r.filter((s) => s.at <= 25).every((s) => s.r === 255));
    assert.ok(r.filter((s) => s.at >= 75).every((s) => s.r === 0));
    for (let i = 1; i < g.length; i++) assert.ok(g[i].r >= g[i - 1].r, 'monotone');
});

test('trackGradient: null limits are the data\'s ends; a center makes the range symmetric', () => {
    const auto = stopColours(trackGradient({ scale: linear, stops: greys }));
    assert.equal(auto[0].r, 0);
    assert.equal(auto[23].r, 255);
    // data 0..100, center 20: half = 80, range -60..100; the track's left end is 60/160 along, not 0
    const c = stopColours(trackGradient({ scale: linear, stops: greys, center: 20 }));
    assert.ok(Math.abs(c[0].r - 255 * 60 / 160) <= 1, String(c[0].r));
    assert.equal(c[23].r, 255);
});

test('the Values, range-slider and map-menu words exist, in US spelling', () => {
    assert.equal(V.rangeSlider.colorMax, 'Color maximum');
    assert.equal(V.rangeSlider.settle, 'Updates when you pause.');
    assert.equal(V.rangeSlider.canceled, 'Change canceled.');
    assert.equal(V.values.stripLabel('RdBu', true), 'RdBu, reversed: low values left, high right.');
    assert.equal(V.values.levelColorsShown(12, 31), '12 of 31 level colors shown.');
    assert.equal(V.values.reverseNow('light → dark'), 'Reverse (now light → dark)');
    assert.equal(V.mapPicker.buttonName('RdBu', true), 'Color map: RdBu, reversed');
    assert.equal(V.mapPicker.buttonName('RdBu', false), 'Color map: RdBu');
    for (const block of [V.values, V.rangeSlider, V.mapPicker]) {
        for (const v of Object.values(block)) {
            const text = typeof v === 'function' ? v('a', 'b') : v;
            assert.ok(!/colour|centre|grey/i.test(String(text)), text);
        }
    }
});
