/**
 * Plot Options as functions of a panel's settings (static/js/panels/plot-utilities/plot-options.js):
 * defaults for links that predate them, ticks, colour bar, scale bar, presets, copying.
 *
 * Run:  node --test annzarro/tests/js/plot-options.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {
    normalizePlotOptions, OPTION_DEFAULTS, DEFAULT_MARGINS, tickMarksOn, tickKeys, axisPaths,
    colorbarPosition, colorbarExtras, linkedMargins, niceLength, formatLength, scaleBar, scaleBarActive,
    replaceScaleBar, SCALE_BAR, presetChanges, applyPreset, pickStyle, adoptStyle, STYLE_KEYS,
    PUBLICATION_FONT, exportOptions, EXPORT_DEFAULTS, defaultLook
} from '../../../static/js/panels/plot-utilities/plot-options.js';

const roundTrip = (o) => JSON.parse(JSON.stringify(o));

test('a plot saved with the old default margins (top 80) follows the default; one the user chose keeps its own', () => {
    assert.equal(DEFAULT_MARGINS.t, 30);
    assert.deepEqual(normalizePlotOptions({ margins: { l: 80, r: 80, t: 80, b: 60, pad: 4 } }).margins, DEFAULT_MARGINS);
    assert.equal(normalizePlotOptions({ margins: { l: 80, r: 80, t: 100, b: 60, pad: 4 } }).margins.t, 100);
    assert.equal(normalizePlotOptions({ margins: { t: 80 } }).margins.t, 80, 'a top the user set alone is theirs');
});

test('a config from before these options gets the defaults', () => {
    const old = roundTrip({ showGrid: true, margins: { l: 80, r: 80, t: 80, b: 60, pad: 4 }, legendPosition: 'right' });
    const s = normalizePlotOptions(old);
    for (const [k, v] of Object.entries(OPTION_DEFAULTS)) assert.deepEqual(s[k], v, k);
    assert.equal(s.showTickMarks, undefined);
});

test('options survive a link: JSON out and back, then normalised, unchanged', () => {
    const set = normalizePlotOptions({ tickCount: 6, showTickMarks: false, marginsUnlinked: true,
        margins: { l: 10, r: 20, t: 30, b: 40, pad: 4 }, colorbarPosition: 'bottom', colorbarLength: 0.5, colorbarTicks: 4,
        showScaleBar: true, equalAspect: true, scaleBarCorner: 'top-left', scaleBarSize: 2, scaleBarUnit: 'µm' });
    const back = normalizePlotOptions(roundTrip(set));
    assert.deepEqual(back, set);
});

test('values that cannot be used fall back', () => {
    const s = normalizePlotOptions({ tickCount: 1, colorbarLength: 5, colorbarPosition: 'middle', scaleBarCorner: 'centre',
        scaleBarSize: -2, scaleBarUnit: '  ', showScaleBar: true, colorbarTicks: 'many', showTickMarks: 'yes' });
    assert.equal(s.tickCount, null);
    assert.equal(s.colorbarLength, 1);
    assert.equal(s.colorbarPosition, 'legend');
    assert.equal(s.scaleBarCorner, 'bottom-right');
    assert.equal(s.scaleBarSize, 1);
    assert.equal(s.scaleBarUnit, '');
    assert.equal(s.showScaleBar, false);          // on without Equal aspect: off
    assert.equal(s.colorbarTicks, null);
    assert.equal(s.showTickMarks, undefined);
});

test('panels do not share one margins object', () => {
    const a = normalizePlotOptions({}), b = normalizePlotOptions({});
    a.margins.t = 5;
    assert.equal(b.margins.t, DEFAULT_MARGINS.t);
});

test('tick marks follow the tick labels until set on their own', () => {
    assert.equal(tickMarksOn({ showAxisLabels: false }), false);
    assert.equal(tickMarksOn({ showAxisLabels: false, showTickMarks: true }), true);
    assert.equal(tickMarksOn({ showAxisLabels: true, showTickMarks: false }), false);
    assert.equal(tickMarksOn({}), true);
});

test('tick keys: marks, labels and count per axis; 2D and 3D axes', () => {
    assert.deepEqual(tickKeys({ showAxisLabels: true, showTickMarks: false, tickCount: 6 }, axisPaths({})), {
        'xaxis.ticks': '', 'xaxis.showticklabels': true, 'xaxis.nticks': 6,
        'yaxis.ticks': '', 'yaxis.showticklabels': true, 'yaxis.nticks': 6 });
    const keys = tickKeys({ showAxisLabels: false, tickCount: null }, axisPaths({ z: { type: 'obsm' } }));
    assert.equal(Object.keys(keys).length, 12);
    assert.equal(keys['scene.zaxis.nticks'], 0);
    // the hover spikes: off unless Plot Options' Hover spikes is ticked (a link without the key opens them off), 3D only
    assert.deepEqual(['x', 'y', 'z'].map((a) => keys[`scene.${a}axis.showspikes`]), [false, false, false]);
    const on = tickKeys({ showSpikes: true }, axisPaths({ z: {} }));
    assert.deepEqual(['x', 'y', 'z'].map((a) => on[`scene.${a}axis.showspikes`]), [true, true, true]);
    assert.equal('xaxis.showspikes' in tickKeys({ showSpikes: true }, axisPaths({})), false);
    for (const n of ['default', 'publication', 'bare']) assert.equal(presetChanges(n).showSpikes, false, n);
    assert.equal(keys['scene.xaxis.showticklabels'], false);
});

test('colour bar: own position or the legend\'s; length and tick count', () => {
    assert.equal(colorbarPosition({ legendPosition: 'left' }), 'left');
    assert.equal(colorbarPosition({ legendPosition: 'left', colorbarPosition: 'legend' }), 'left');
    assert.equal(colorbarPosition({ legendPosition: 'left', colorbarPosition: 'bottom' }), 'bottom');
    assert.equal(colorbarPosition({}), 'right');
    assert.deepEqual(colorbarExtras({ colorbarLength: 0.5, colorbarTicks: 4 }), { len: 0.5, lenmode: 'fraction', nticks: 4 });
    assert.deepEqual(colorbarExtras({ colorbarTicks: null }), { len: 1, lenmode: 'fraction' });
});

test('one margin value sets all four sides and keeps the padding', () => {
    assert.deepEqual(linkedMargins({ margins: { l: 1, r: 2, t: 3, b: 4, pad: 7 } }, 55.4), { l: 55, r: 55, t: 55, b: 55, pad: 7 });
    assert.equal(linkedMargins({ margins: {} }, 999).t, 200);
    assert.equal(linkedMargins({ margins: {} }, -3).l, 0);
});

test('niceLength: 1, 2 or 5 times a power of ten, the nearest', () => {
    const cases = [[1, 1], [1.4, 1], [1.5, 2], [3.1, 2], [3.2, 5], [7, 5], [8, 10], [95, 100], [0.23, 0.2], [0.0069, 0.005], [1234, 1000], [26000, 20000]];
    for (const [t, want] of cases) assert.equal(niceLength(t), want, `target ${t}`);
    assert.equal(niceLength(0), 1);
    assert.equal(niceLength(NaN), 1);
});

test('formatLength has no floating point noise', () => {
    assert.equal(formatLength(0.1 + 0.2), '0.3');
    assert.equal(formatLength(0.5), '0.5');
    assert.equal(formatLength(100), '100');
    assert.equal(formatLength(5 * Math.pow(10, -3)), '0.005');
    assert.equal(formatLength(2e-7), '2e-7');
    assert.equal(formatLength(2e8), '2e8');
});

const SB = { showScaleBar: true, equalAspect: true, scaleBarSize: 1, scaleBarUnit: 'µm', scaleBarCorner: 'bottom-right', textColor: '#111111' };

test('scale bar: about a fifth of the visible width, a round number, label with the unit', () => {
    const bar = scaleBar(SB, [0, 1000]);
    assert.equal(bar.length, 200);
    assert.equal(bar.label, '200 µm');
    const [shape] = bar.shapes;
    assert.equal(shape.name, SCALE_BAR);
    assert.equal(shape.xref, 'paper');                                            // it takes no part in the axis fit
    assert.equal(bar.fraction, 0.2);
    assert.ok(Math.abs((shape.x1 - shape.x0) * 1000 - 200) < 1e-9);               // 200 units of a range 1000 wide
    assert.equal(shape.y0, 0.05);
    assert.equal(bar.annotations[0].text, '200 µm');
});

test('scale bar: the size factor scales the length and the line and label with it', () => {
    const big = scaleBar({ ...SB, scaleBarSize: 2 }, [0, 1000]);                  // a fifth of 2000: 400
    assert.equal(big.length, 500);                                                // the round number nearest 400 is 500
    assert.equal(big.shapes[0].line.width, 6);
    assert.equal(big.annotations[0].font.size, 24);
    const small = scaleBar({ ...SB, scaleBarSize: 0.5 }, [0, 1000]);              // 100
    assert.equal(small.length, 100);
    assert.equal(small.shapes[0].line.width, 1.5);
});

test('scale bar: no unit suffix by default, the number is in coordinate units', () => {
    const bar = scaleBar({ ...SB, scaleBarUnit: '' }, [0, 1000]);
    assert.equal(bar.label, '200');
});

test('scale bar: zooming in shortens it', () => {
    assert.equal(scaleBar(SB, [0, 1000]).length, 200);
    assert.equal(scaleBar(SB, [400, 500]).length, 20);
    assert.equal(scaleBar(SB, [400, 440]).length, 10);
});

test('scale bar: corners, and a reversed axis', () => {
    const at = (corner, range) => scaleBar({ ...SB, scaleBarCorner: corner }, range).shapes[0];
    const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-12, `${a} is not ${b}`);
    const br = at('bottom-right', [0, 1000]);
    near(br.x1, 0.96);                                                            // 4% in from the right edge of the plot area
    near(br.x0, 0.76);
    const bl = at('bottom-left', [0, 1000]);
    near(bl.x0, 0.04);
    near(bl.x1, 0.24);
    const tr = at('top-right', [0, 1000]);
    assert.equal(tr.y0, 0.95);
    assert.equal(scaleBar({ ...SB, scaleBarCorner: 'top-left' }, [0, 1000]).annotations[0].yanchor, 'top');
    // reversed x: paper runs left to right on screen whichever way the axis runs, so the bar sits at the visual right as well
    const rev = at('bottom-right', [1000, 0]);
    near(rev.x1, 0.96);
    near(rev.x0, 0.76);
    // the bar is the same share of the plot at any zoom, and its label (not its width) says how long it is
    assert.equal(scaleBar(SB, [400, 500]).fraction, 0.2);
    assert.equal(scaleBar(SB, [400, 500]).label, '20 µm');
});

test('scale bar needs Equal aspect, a 2D plot and the switch', () => {
    assert.equal(scaleBar({ ...SB, equalAspect: false }, [0, 10]), null);
    assert.equal(scaleBar({ ...SB, z: { type: 'obsm' } }, [0, 10]), null);
    assert.equal(scaleBar({ ...SB, showScaleBar: false }, [0, 10]), null);
    assert.equal(scaleBar(SB, [5, 5]), null);
    assert.equal(scaleBar(SB, null), null);
    assert.equal(scaleBarActive({ ...SB, equalAspect: false }), false);
});

test('replaceScaleBar keeps other shapes and replaces its own', () => {
    const other = { name: 'x', type: 'rect' };
    const ours = scaleBar(SB, [0, 100]).shapes;
    const once = replaceScaleBar([other, { name: SCALE_BAR }], ours);
    assert.deepEqual(once, [other, ...ours]);
    assert.deepEqual(replaceScaleBar(once, []), [other]);
    assert.deepEqual(replaceScaleBar(undefined, []), []);
});

test('presets: default restores the look, publication is white, gridless, sparse and larger', () => {
    const s = normalizePlotOptions({ bgColor: '#000000', showGrid: false, fontSize: 20, tickCount: 9, showTickMarks: false,
        margins: { l: 1, r: 1, t: 1, b: 1, pad: 4 }, marginsUnlinked: true, showScaleBar: true, scaleBarUnit: 'µm',
        notInTableScale: 3, equalAspect: true });
    applyPreset(s, 'default');
    assert.equal('bgColor' in s, false);          // a set colour is released: the plot follows the app theme again
    assert.equal(s.showGrid, true);
    assert.equal(s.fontSize, 12);
    assert.equal(s.tickCount, null);
    assert.equal('showTickMarks' in s, false);
    assert.deepEqual(s.margins, DEFAULT_MARGINS);
    assert.equal(s.marginsUnlinked, false);
    assert.equal(s.showScaleBar, false);
    assert.equal(s.scaleBarUnit, 'µm');           // the unit is data, not look
    assert.equal(s.notInTableScale, 3);
    assert.equal(s.equalAspect, true);

    applyPreset(s, 'publication');
    assert.equal(s.bgColor, '#ffffff');           // pinned light: a figure for a paper in either app theme
    assert.equal(s.textColor, '#000000');
    assert.equal(s.showGrid, false);
    assert.equal(s.tickCount, 5);
    assert.equal(s.showTickMarks, true);
    assert.ok(s.fontSize > 12);
    assert.equal(s.showScaleBar, false);          // the scale bar is not part of the preset
});

test('publication sets the scale bar too (its default: off), like every other option of the look', () => {
    // operator, 2026-11-30: "The presets should set all values, right? Even if they match the defaults"
    assert.equal(presetChanges('publication').showScaleBar, false);
    const s = normalizePlotOptions({ showScaleBar: true, equalAspect: true });
    applyPreset(s, 'publication');
    assert.equal(s.showScaleBar, false);
    assert.deepEqual(presetChanges('nope'), {});
});

test('copying styling takes the look and none of the data choices', () => {
    const src = normalizePlotOptions({ bgColor: '#101010', fontSize: 18, showGrid: false, tickCount: 7, showScaleBar: true,
        color: { type: 'obs', key: 'cell_type' }, x: { type: 'obsm', key: 'X_umap', column: '0' }, subsettedCells: ['a'],
        tableFilter: 't1', pointSize: 9, equalAspect: true, margins: { l: 1, r: 2, t: 3, b: 4, pad: 4 }, notInTableColor: '#ff0000' });
    const style = pickStyle(src);
    for (const k of Object.keys(style)) assert.ok(STYLE_KEYS.includes(k), k);
    for (const k of ['color', 'x', 'y', 'z', 'subsettedCells', 'tableFilter', 'pointSize', 'equalAspect', 'id', 'title']) {
        assert.equal(k in style, false, k);
    }
    const dst = normalizePlotOptions({ color: { type: 'obs', key: 'other' }, tableFilter: 't2', pointSize: 3, notInTableOpacity: 0.2, showTickMarks: true });
    adoptStyle(dst, roundTrip(style));
    assert.equal(dst.bgColor, '#101010');
    assert.equal(dst.fontSize, 18);
    assert.equal(dst.showGrid, false);
    assert.equal(dst.tickCount, 7);
    assert.equal(dst.notInTableColor, '#ff0000');
    assert.equal('notInTableOpacity' in dst, false);    // unset on the source: unset here
    assert.equal('showTickMarks' in dst, false);
    assert.deepEqual(dst.margins, { l: 1, r: 2, t: 3, b: 4, pad: 4 });
    assert.notEqual(dst.margins, src.margins);          // a copy
    assert.deepEqual(dst.color, { type: 'obs', key: 'other' });
    assert.equal(dst.tableFilter, 't2');
    assert.equal(dst.pointSize, 3);
});

test('publication: Arial, a colour bar of three ticks and 40% of the height', () => {
    const c = presetChanges('publication');
    assert.equal(c.fontFamily, 'Arial, Helvetica, sans-serif');
    assert.equal(c.fontFamily, PUBLICATION_FONT);
    assert.equal(c.colorbarTicks, 3);
    assert.equal(c.colorbarLength, 0.4);
    const s = normalizePlotOptions({ fontFamily: "Georgia, serif" });
    applyPreset(s, 'publication');
    assert.equal(s.fontFamily, PUBLICATION_FONT);
    assert.deepEqual(colorbarExtras(s), { len: 0.4, lenmode: 'fraction', nticks: 3 });
    applyPreset(s, 'default');
    assert.equal('fontFamily' in s, false);       // unset again: the app's own font
    assert.equal(s.colorbarTicks, null);
    assert.equal(s.colorbarLength, 1);
});

test('export: twice the size unless a panel says otherwise', () => {
    assert.deepEqual(EXPORT_DEFAULTS, { width: 1200, height: 800, scale: 2 });
    assert.deepEqual(exportOptions({}), { width: 1200, height: 800, scale: 2, transparent: true });
    assert.deepEqual(exportOptions(undefined), { width: 1200, height: 800, scale: 2, transparent: true });
    assert.deepEqual(exportOptions({ scaleExport: true }), { width: 1200, height: 800, scale: 2, transparent: true });
    // transparent unless the panel says false (Transparent background is on by default)
    assert.deepEqual(exportOptions({ exportTransparent: false }), { width: 1200, height: 800, scale: 2 });
    // saved with it off, a panel keeps its pixel size
    assert.deepEqual(exportOptions({ scaleExport: false }), { width: 1200, height: 800, scale: 1, transparent: true });
    // the size the user set is kept as set
    assert.deepEqual(exportOptions({ exportWidth: 1000, exportHeight: 1000 }), { width: 1000, height: 1000, scale: 2, transparent: true });
});

// Operator, 2026-11-30: "The presets should just be a set of options that are all reachable through the plot options." Bare once also set a
// `bare` state that hid every axis, which no control could bring back: ticking Grid did nothing after it.
test('Bare: only the points, through the options Plot Options has; Default undoes it, and the data and colours are not touched', () => {
    const bare = presetChanges('bare');
    assert.deepEqual(bare.margins, { l: 0, r: 0, t: 0, b: 0, pad: 0 });
    assert.equal(bare.showLegend, false);
    assert.equal(bare.showScaleBar, false);
    assert.equal('bare' in bare, false, 'no state of its own that hides the axes');
    for (const k of ['showGrid', 'showZeroLines', 'showAxisTitles', 'showAxisLabels', 'showAxisLines', 'showTickMarks']) assert.equal(bare[k], false, k);
    // every option of the look is set, the default where Bare says nothing (the data, the point size and opacity are not of the look)
    for (const k of ['pointSize', 'pointOpacity', 'color', 'x', 'y']) assert.equal(k in bare, false, k);
    for (const k of Object.keys(defaultLook())) assert.ok(k in bare, `Bare sets ${k}`);
    assert.equal(bare.fontSize, 12);
    assert.equal(bare.showSpikes, false, 'the hover spikes are off, the default');
    const s = { bgColor: '#123456', pointSize: 3, margins: { l: 80, r: 80, t: 80, b: 60, pad: 4 }, showLegend: true };
    applyPreset(s, 'bare');
    assert.equal('bgColor' in s, false, 'the background follows the theme again: the default');
    assert.equal(s.pointSize, 3);
    const keys = tickKeys(s, ['xaxis', 'scene.zaxis']);
    assert.equal('xaxis.visible' in keys, false, 'the axes are never hidden as a whole');
    applyPreset(s, 'default');
    assert.equal('bare' in s, false);
    assert.equal(s.showLegend, true);
    assert.deepEqual(s.margins, DEFAULT_MARGINS);
    // a link made with the old Bare keeps drawing the axes its switches say: the key is dropped
    assert.equal('bare' in normalizePlotOptions({ bare: true }), false);
    assert.ok(!STYLE_KEYS.includes('bare'));
});

test('Minimal: Bare with its legend, through the options Plot Options has', () => {
    const minimal = presetChanges('minimal');
    const bare = presetChanges('bare');
    assert.equal(minimal.showLegend, true);
    assert.equal(minimal.colorbarPosition, 'legend', 'a numeric colour keeps its colour bar, in the legend');
    assert.equal(minimal.showScaleBar, false);
    assert.deepEqual(minimal.margins, { l: 0, r: 0, t: 0, b: 0, pad: 0 });
    assert.equal('bare' in minimal, false, 'no state of its own that hides the axes');
    for (const k of ['showGrid', 'showZeroLines', 'showAxisTitles', 'showAxisLabels', 'showAxisLines', 'showTickMarks']) assert.equal(minimal[k], false, k);
    for (const k of Object.keys(defaultLook())) assert.ok(k in minimal, `Minimal sets ${k}`);
    for (const k of ['pointSize', 'pointOpacity', 'color', 'x', 'y']) assert.equal(k in minimal, false, k);
    // the one difference from Bare is the legend
    assert.deepEqual(Object.keys(minimal).filter((k) => JSON.stringify(minimal[k]) !== JSON.stringify(bare[k])), ['showLegend']);
    assert.equal(minimal.showSpikes, false);
});
