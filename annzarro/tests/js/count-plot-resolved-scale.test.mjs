/**
 * What the Count Plot's Values pop-over previews is what the figure draws (A5 V1, values-popover-sliders-082 section 3.1):
 * `resolvedScale` is the one place the map, its direction and its center are resolved, `scaleKeys` takes them from it, and the figure's
 * own fallback (a z-score's reversed RdBu around 0) is asked from `scaleFallback`, by the builders and the control alike.
 *
 * Run:  node --test annzarro/tests/js/count-plot-resolved-scale.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const C = await import('../../../static/js/panels/cell-count/colour.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const CM = await import('../../../static/js/panels/cell-count/controls-model.js');
const P = await import('../../../static/js/ui/map-preview.js');

const obs = (key) => ({ source: { type: 'obs', key } });
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;
const z = { mode: 'heatmap', x: obs('a'), y: obs('b'), value: { kind: 'measure' }, measure: { stat: 'zscore', source: { type: 'obs', key: 's' } } };

test('resolvedScale: nothing stored is Viridis, not reversed, no center', () => {
    assert.deepEqual(C.resolvedScale({}, {}), { map: 'Viridis', reverse: false, stored: false, center: null });
    assert.deepEqual(C.resolvedScale(undefined), { map: 'Viridis', reverse: false, stored: false, center: null });
});

test('resolvedScale: a diverging measure with no stored map is RdBu, reversed, around 0', () => {
    const r = C.resolvedScale({}, C.scaleFallback(norm(z)));
    assert.deepEqual(r, { map: 'RdBu', reverse: true, stored: false, center: 0 });
});

test('resolvedScale: a stored map wins and is drawn as chosen; Reverse then is the stored flag alone', () => {
    const fb = C.DIVERGING_FALLBACK;
    assert.deepEqual(C.resolvedScale({ colorscale: 'Cividis' }, fb), { map: 'Cividis', reverse: false, stored: true, center: 0 });
    assert.equal(C.resolvedScale({ colorscale: 'Cividis', colour: { reverse: true } }, fb).reverse, true);
    // with no stored map, a stored Reverse undoes the fallback's
    assert.equal(C.resolvedScale({ colour: { reverse: true } }, fb).reverse, false);
    assert.equal(C.resolvedScale({ colour: { center: 2 } }, fb).center, 2);
});

test('scaleKeys is resolvedScale\'s keys: the figure and the control cannot differ', () => {
    const cases = [[{}, {}], [{ colorscale: 'Magma', colour: { reverse: true, min: 1 } }, {}], [{}, C.DIVERGING_FALLBACK],
        [{ colorscale: 'Greys' }, C.DIVERGING_FALLBACK], [{ colour: { reverse: true, center: 1 } }, C.DIVERGING_FALLBACK]];
    for (const [options, fallback] of cases) {
        const r = C.resolvedScale(options, fallback);
        const keys = C.scaleKeys(options, 'z', fallback);
        assert.deepEqual(keys.colorscale, C.scaleKeys({ colorscale: r.map }, 'z').colorscale, JSON.stringify([options, fallback]));
        assert.equal(keys.reversescale === true, r.reverse);
        assert.equal(keys.zmid, r.center === null ? undefined : r.center);
    }
});

test('the fallback is the diverging one for a z-score measure in the modes that draw a heatmap or 3D bars, none elsewhere', () => {
    assert.equal(C.scaleFallback(norm(z)), C.DIVERGING_FALLBACK);
    assert.deepEqual(C.scaleFallback(norm({ ...z, measure: { stat: 'mean', source: { type: 'obs', key: 's' } } })), {});
    assert.equal(C.scaleFallbackOf(norm(z)), C.DIVERGING_FALLBACK);
    assert.deepEqual(C.scaleFallbackOf(norm({ mode: 'density2d', x: obs('a'), y: obs('b') })), {});
    // what the control resolves is what drawOptions gives the figure
    const o = CM.drawOptions(norm(z));
    assert.deepEqual(C.resolvedScale(o, C.scaleFallbackOf(norm(z))), { map: 'RdBu', reverse: true, stored: false, center: 0 });
    const chosen = CM.drawOptions(norm({ ...z, color: { map: 'Cividis' } }));
    assert.deepEqual(C.resolvedScale(chosen, C.scaleFallbackOf(norm(z))).map, 'Cividis');
});

test('legendColours: the colors of the legend entries, in order, a pie\'s slices among them', () => {
    const data = [
        { type: 'bar', name: 'B', marker: { color: '#111111' } },
        { type: 'bar', name: 'T', marker: { color: '#222222' }, showlegend: true },
        { type: 'bar', name: 'hidden', marker: { color: '#333333' }, showlegend: false },
        { type: 'heatmap', z: [[1]] },
        { type: 'scatter', name: 'line', line: { color: '#444444' } },
        { type: 'scatter', name: 'scale', marker: { color: [1, 2, 3] } }
    ];
    assert.deepEqual(C.legendColours(data), ['#111111', '#222222', '#444444']);
    assert.deepEqual(C.legendColours([{ type: 'pie', marker: { colors: ['#aaaaaa', '#bbbbbb'] } }]), ['#aaaaaa', '#bbbbbb']);
    assert.deepEqual(C.legendColours(null), []);
});

test('Reverse says the direction a sequential map is drawn in, and nothing for a diverging one', () => {
    assert.equal(P.reverseText('Reverse', 'Viridis', false), 'Reverse (now dark → light)');
    assert.equal(P.reverseText('Reverse', 'Viridis', true), 'Reverse (now light → dark)');
    assert.equal(P.reverseText('Reverse', 'RdBu', true), 'Reverse');
    assert.equal(P.stripSentence('RdBu', true), 'RdBu, reversed: low values left, high right.');
});

// ---- one limit alone (A5 V2): Plotly takes a color limit only when both are given (`zauto`), so the other is filled with the data's end

test('Max alone gives Min the data\'s smallest value, Min alone gives Max the data\'s largest, in both families', () => {
    const range = [2, 30];
    for (const [family, lo, hi] of [['z', 'zmin', 'zmax'], ['marker', 'cmin', 'cmax']]) {
        assert.deepEqual(pick(C.scaleKeys({ colour: { max: 10 } }, family, {}, range), [lo, hi]), { [lo]: 2, [hi]: 10 }, family);
        assert.deepEqual(pick(C.scaleKeys({ colour: { min: 5 } }, family, {}, range), [lo, hi]), { [lo]: 5, [hi]: 30 }, family);
        assert.deepEqual(pick(C.scaleKeys({ colour: { min: 5, max: 10 } }, family, {}, range), [lo, hi]), { [lo]: 5, [hi]: 10 }, 'both set: as set');
        assert.deepEqual(pick(C.scaleKeys({}, family, {}, range), [lo, hi]), {}, 'neither set: nothing is written, Plotly\'s own range');
    }
});

test('a limit that crosses the data\'s end takes the other with it, so the range is never inverted', () => {
    assert.deepEqual(pick(C.scaleKeys({ colour: { max: 1 } }, 'z', {}, [2, 30]), ['zmin', 'zmax']), { zmin: 1, zmax: 1 });
    assert.deepEqual(pick(C.scaleKeys({ colour: { min: 50 } }, 'z', {}, [2, 30]), ['zmin', 'zmax']), { zmin: 50, zmax: 50 });
});

test('with no range given (or none finite) the keys are what they always were', () => {
    assert.deepEqual(pick(C.scaleKeys({ colour: { max: 10 } }, 'z', {}), ['zmin', 'zmax']), { zmax: 10 });
    assert.deepEqual(pick(C.scaleKeys({ colour: { max: 10 } }, 'z', {}, null), ['zmin', 'zmax']), { zmax: 10 });
    assert.deepEqual(pick(C.scaleKeys({ colour: { max: 10 } }, 'z', {}, [NaN, NaN]), ['zmin', 'zmax']), { zmax: 10 });
});

test('finiteRange: the smallest and largest finite value of a flat or nested list, null when there is none', () => {
    assert.deepEqual(C.finiteRange([3, null, NaN, 1, 9, Infinity]), [1, 9]);
    assert.deepEqual(C.finiteRange([[4, 2], [null, 8]]), [2, 8]);
    assert.deepEqual(C.finiteRange(Float64Array.of(5, 7)), [5, 7]);
    assert.equal(C.finiteRange([null, NaN]), null);
    assert.equal(C.finiteRange(null), null);
});

function pick(keys, names) {
    return Object.fromEntries(names.filter((k) => keys[k] !== undefined).map((k) => [k, keys[k]]));
}
