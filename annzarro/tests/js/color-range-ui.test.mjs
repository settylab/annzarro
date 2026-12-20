/**
 * The colour min/max NUMBER BOXES must show the range the plot is drawn with
 * after a restore (deep link / session), not the panel template's defaults.
 *
 * `updateColorSliderUI` never writes the range into settings: a limit nobody set
 * is null there and follows the data (colourRange). It once wrote only the SLIDERS. The boxes kept the template's
 * `value="${settings.colorMin ?? 0}"` / `?? 100`, so a deep link without an
 * explicit range showed "0" and "100" next to a plot coloured over the data's
 * real range.
 *
 * Run:  node --test annzarro/tests/js/color-range-ui.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, getElementById: () => null, createElement: () => ({}) };
globalThis.Plotly = new Proxy({}, { get: () => () => Promise.resolve() });

/** Fake controls keyed by selector; jQuery(container).find(sel) looks them up. */
function makeControls(id, { min = '0', max = '100' } = {}) {
    const mk = (value) => ({ value, attrs: {}, data: {}, props: {} });
    return {
        [`#color-min-${id}`]: mk(min), [`#color-max-${id}`]: mk(max),
        [`#color-min-slider-${id}`]: mk(min), [`#color-max-slider-${id}`]: mk(max),
    };
}
function wrap(el) {
    const w = {
        length: el ? 1 : 0,
        val(v) { if (v === undefined) return el?.value; if (el) el.value = String(v); return w; },
        attr(k, v) {
            if (typeof k === 'object') { if (el) Object.assign(el.attrs, k); return w; }
            if (v === undefined) return el?.attrs[k];
            if (el) el.attrs[k] = v; return w;
        },
        data(k, v) { if (v === undefined) return el?.data[k]; if (el) el.data[k] = v; return w; },
        prop(k, v) { if (v === undefined) return el?.props[k]; if (el) el.props[k] = v; return w; }
    };
    return w;
}
globalThis.jQuery = (container) => ({ find: (sel) => wrap(container[sel]) });

const { DataManager } = await import('../../../static/js/data-manager.js');
void DataManager;
const { updateColorSliderUI, colorSliderValue, colorBoundText } = await import('../../../static/js/panels/plot-utilities/panel-ui-update.js');
const { colourRange } = await import('../../../static/js/panels/plot-utilities/color-bound.js');

/** A number colour's data as a plot holds it: every point placed unless `more` says otherwise. */
const cells = (color, more = {}) => {
    const at = { values: Array.from(color, () => 0) };
    return { colorType: 'numerical', color, x: at, y: at, entities: 'genes', genes: Array.from(color, (_, i) => `g${i}`), ...more };
};
const data = cells([-2.5, 0, 1.25, 7.75, NaN]);

test('with no limit set the boxes show the data range, and the settings stay empty', () => {
    const controls = makeControls('p');
    const settings = { colorMin: null, colorMax: null, lockColorRange: false };
    updateColorSliderUI(controls, data, settings, 'p');
    assert.equal(controls['#color-min-p'].value, '-2.5');
    assert.equal(controls['#color-max-p'].value, '7.75');
    assert.deepEqual([settings.colorMin, settings.colorMax], [null, null], 'nobody set them: they follow the data');
});

test('first load with a restored range shows THAT range', () => {
    const controls = makeControls('q', { min: '0', max: '100' });
    const settings = { colorMin: -1, colorMax: 3.14159, lockColorRange: false };
    updateColorSliderUI(controls, data, settings, 'q');
    assert.equal(controls['#color-min-q'].value, '-1');
    // the box shows the value at the track's decimals: a ten-thousandth of the span 10.25 is 0.001, so 3.142 (it was 3.14)
    assert.equal(controls['#color-max-q'].value, '3.142');
    // the slider is a percentile track: its thumb shows 3.14159 in quantile space
    const scale = controls['#color-max-slider-q'].data.scale;
    assert.ok(Math.abs(scale.fromPos(Number(controls['#color-max-slider-q'].value) / 1000) - 3.14159) < 0.05);
    assert.equal(settings.colorMax, 3.14159, 'the restored value itself is not rounded');
});

test('a locked range is kept and shown when new data arrives', () => {
    const controls = makeControls('r', { min: '', max: '' });
    const settings = { colorMin: 0.5, colorMax: 2, lockColorRange: true };
    updateColorSliderUI(controls, data, settings, 'r');
    assert.equal(controls['#color-min-r'].value, '0.5');
    assert.equal(controls['#color-max-r'].value, '2');
});

test('a limit the user set holds when new data arrives, unlocked too; the other follows the data', () => {
    const controls = makeControls('s');
    const settings = { colorMin: null, colorMax: 3, lockColorRange: false };
    updateColorSliderUI(controls, data, settings, 's');
    assert.equal(controls['#color-min-s'].value, '-2.5');
    assert.equal(controls['#color-max-s'].value, '3');
    assert.deepEqual([settings.colorMin, settings.colorMax], [null, 3]);
});

test('a small range is shown with its significant digits, not rounded to 0.01', () => {
    // A diffusion-walk row: the colour bar ends at 0.012; toFixed(2) showed "0.01"
    const controls = makeControls('t');
    const settings = { colorMin: null, colorMax: null, lockColorRange: false };
    updateColorSliderUI(controls, cells([0, 0.00042, 0.012345]), settings, 't');
    assert.equal(controls['#color-min-t'].value, '0');
    assert.equal(controls['#color-max-t'].value, '0.0123');
    assert.deepEqual(colourRange(settings, [0, 0.00042, 0.012345]), [0, 0.012345], 'the range itself keeps full precision');
});

test('the sliders are percentile tracks, the boxes and settings keep values', () => {
    const controls = makeControls('u');
    const settings = { colorMin: null, colorMax: null, lockColorRange: false };
    // skewed: one huge value; a linear track would put everything else in its first 1%
    const values = [...Array(99).keys()].map((i) => i / 10).concat([1000]);
    updateColorSliderUI(controls, cells(values), settings, 'u');
    assert.equal(controls['#color-max-u'].value, '1000');
    assert.equal(controls['#color-max-slider-u'].value, '1000');
    assert.equal(controls['#color-min-slider-u'].value, '0');
    const scale = controls['#color-max-slider-u'].data.scale;
    assert.ok(scale.fromPos(0.5) < 6, 'the middle of the track is the median, not 500');
    assert.equal(controls['#color-max-slider-u'].props.disabled, false);
});

test('typed arrays (large-plot mode) feed the sliders as well', () => {
    const controls = makeControls('w');
    const settings = { colorMin: null, colorMax: null, lockColorRange: false };
    updateColorSliderUI(controls, cells(new Float32Array([NaN, 1, 2, 3, 40])), settings, 'w');
    assert.equal(controls['#color-min-w'].value, '1');
    assert.equal(controls['#color-max-w'].value, '40');
});

test('a constant column disables the sliders but keeps the boxes', () => {
    const controls = makeControls('c');
    const settings = { colorMin: null, colorMax: null, lockColorRange: false };
    updateColorSliderUI(controls, cells([4, 4, 4]), settings, 'c');
    assert.equal(controls['#color-min-slider-c'].props.disabled, true);
    assert.equal(controls['#color-max-slider-c'].props.disabled, true);
    assert.equal(controls['#color-min-c'].value, '4');
});

test('centred at 0: symmetric range, min thumb mirrors the max thumb', () => {
    const controls = makeControls('z');
    const settings = { colorMin: null, colorMax: null, lockColorRange: false, centeringActive: true };
    updateColorSliderUI(controls, cells([-3, -1, 0.5, 2, 8]), settings, 'z');
    assert.equal(controls['#color-min-z'].value, '-8');
    assert.equal(controls['#color-max-z'].value, '8');
    assert.deepEqual([settings.colorMin, settings.colorMax], [null, null]);
    assert.equal(controls['#color-min-slider-z'].value, '0');
    assert.equal(controls['#color-max-slider-z'].value, '1000');
    const lo = controls['#color-min-slider-z'].data.scale, hi = controls['#color-max-slider-z'].data.scale;
    for (const p of [0.1, 0.37, 0.8]) assert.ok(Math.abs(lo.fromPos(1 - p) + hi.fromPos(p)) < 1e-12);
});

test('under Log the boxes show data values, the settings log10', () => {
    // data 1 .. 82 on a log scale: the boxes read 1 and 82, not 0 and 1.91
    // (typing 82 used to mean 10^82)
    const controls = makeControls('l');
    const settings = { color: { type: 'obs', key: 'n', log: true }, colorMin: null, colorMax: null, lockColorRange: false };
    updateColorSliderUI(controls, cells([0, 0.5, 1, Math.log10(82)]), settings, 'l');
    assert.equal(controls['#color-min-l'].value, '1');
    assert.equal(controls['#color-max-l'].value, '82');
});

const SIGNED = [-3.9, -1, 0.5, 2, 2.4];

test('colourRange: a limit set, else the finite end; centred, [-m, m] for the larger end', () => {
    const values = [-3.9, -1, NaN, Infinity, null, 2.4];
    assert.deepEqual(colourRange({ colorMin: null, colorMax: null }, values), [-3.9, 2.4], 'an infinite value is no value');
    assert.deepEqual(colourRange({ colorMin: -1, colorMax: null }, values), [-1, 2.4]);
    assert.deepEqual(colourRange({ colorMin: null, colorMax: null, centeringActive: true }, values), [-3.9, 3.9]);
    assert.deepEqual(colourRange({ colorMin: 0.5, colorMax: 2, centeringActive: true }, values), [-2, 2]);
    assert.deepEqual(colourRange({ colorMin: 0, colorMax: 0, centeringActive: true }, values), [0, 0], 'nothing to centre');
    assert.ok(colourRange({ colorMin: null, colorMax: null }, [NaN, null]).every(Number.isNaN), 'no value: Plotly takes its own range');
});

test('Center at 0 draws [-m, m] and leaves the limits as set; off, they are drawn again', () => {
    for (const [lo, hi, m] of [[-1, 2, 2], [0.5, 2, 2], [-3, -1, 3]]) {
        const controls = makeControls('k');
        const settings = { colorMin: lo, colorMax: hi, lockColorRange: true, centeringActive: true };
        updateColorSliderUI(controls, cells(SIGNED), settings, 'k');
        assert.deepEqual([settings.colorMin, settings.colorMax], [lo, hi]);
        assert.equal(controls['#color-min-k'].value, String(-m));
        assert.equal(controls['#color-max-k'].value, String(m));
        settings.centeringActive = false;
        updateColorSliderUI(controls, cells(SIGNED), settings, 'k');
        assert.equal(controls['#color-min-k'].value, String(lo));
        assert.equal(controls['#color-max-k'].value, String(hi));
    }
});

test('the range covers the points that have a place on every axis', () => {
    const controls = makeControls('x');
    const settings = { colorMin: null, colorMax: null };
    updateColorSliderUI(controls, cells([1, 50, 2, 3], { x: { values: [0, null, 1, 2] }, y: { values: [0, 1, 1, NaN] } }), settings, 'x');
    assert.equal(controls['#color-min-x'].value, '1');
    assert.equal(controls['#color-max-x'].value, '2');
});

test('the range covers the cells drawn: a table link that removes the others leaves them out of the boxes too', () => {
    const controls = makeControls('t2');
    const settings = { colorMin: null, colorMax: null, tableFilter: 't', removeNonTableEntries: true };
    const d = cells([-4, 1, 2, 9], { tableEntities: new Set(['g1', 'g2']), tableFilterMask: [false, true, true, false] });
    updateColorSliderUI(controls, d, settings, 't2');
    assert.deepEqual([controls['#color-min-t2'].value, controls['#color-max-t2'].value], ['1', '2']);
    updateColorSliderUI(controls, d, { ...settings, centeringActive: true }, 't2');
    assert.deepEqual([controls['#color-min-t2'].value, controls['#color-max-t2'].value], ['-2', '2'], 'centred on the cells drawn');
});

test('after a slider input the box text is the committed value, and a redraw leaves it alone', () => {
    const controls = makeControls('b');
    const settings = { colorMin: null, colorMax: null, lockColorRange: false };
    const values = Array.from({ length: 1000 }, (_, i) => 10000 + Math.sin(i) * 250 + i / 10);
    updateColorSliderUI(controls, cells(values), settings, 'b');
    const slider = controls['#color-min-slider-b'];
    const scale = slider.data.scale;
    for (const t of ['37', '250', '640']) {
        slider.value = t;
        const saved = globalThis.jQuery;
        globalThis.jQuery = () => ({ data: (k) => slider.data[k] });
        let v;
        try { v = colorSliderValue(slider); } finally { globalThis.jQuery = saved; }
        settings.colorMin = v;
        controls['#color-min-b'].value = colorBoundText(settings, v, scale);
        assert.equal(controls['#color-min-b'].value, String(settings.colorMin), `track ${t}`);
        const text = controls['#color-min-b'].value;
        updateColorSliderUI(controls, cells(values), { ...settings, lockColorRange: true }, 'b');
        assert.equal(controls['#color-min-b'].value, text, `a redraw at ${t}`);
    }
});

test('under Log the box holds 10^colorMin in three significant digits', () => {
    const controls = makeControls('m');
    const logged = Array.from({ length: 500 }, (_, i) => 1 + i / 250);       // log10 values 1 .. 3
    const settings = { color: { type: 'obs', key: 'n', log: true }, colorMin: 1.23456, colorMax: null, lockColorRange: true };
    updateColorSliderUI(controls, cells(logged), settings, 'm');
    const scale = controls['#color-min-slider-m'].data.scale;
    assert.equal(controls['#color-min-m'].value, String(Number((10 ** 1.23456).toPrecision(3))));
    assert.equal(controls['#color-min-m'].value, colorBoundText(settings, 1.23456, scale));
    assert.equal(settings.colorMin, 1.23456, 'the stored log10 value is untouched');
});
