/**
 * The automatic opacity rule (static/js/utils/auto-opacity.js, design-091-auto-opacity.md): the opacity at which the
 * densest pixels reach a fixed coverage. Values are the comparison sheet's (opacity-sheet/areas.json measured plot
 * areas, build.py's rule at c/D = 0.2).
 *
 * Run:  node --test annzarro/tests/js/auto-opacity.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { autoOpacity, AUTO_OPACITY_FLOOR, AUTO_OPACITY_LEVEL } from '../../../static/js/utils/auto-opacity.js';
import { autoPointStyle, applyAutoPointStyle, autoValue, AUTO_CURVE } from '../../../static/js/utils/point-style.js';

const BASE = { size: 5, opacity: 1 };

// [store window, plot area px^2, is3D, [n, size drawn, opacity]]: measured areas and sizes of the sheet
const SHEET = [
    ['tahoe-cl half', 575751, false, [[1e4, 4.31, 0.46], [1e5, 2.75, 0.14], [5e5, 1.96, 0.058], [1e6, 1.57, 0.046], [5e6, 0.784, 0.037], [95624334, 0.392, 0.02]]],
    ['tahoe-cl full', 1309693, false, [[1e4, 4.71, 0.69], [1e5, 3.53, 0.19], [5e5, 2.35, 0.091], [1e6, 1.96, 0.066], [5e6, 1.18, 0.037], [95624334, 0.392, 0.02]]],
    ['synth-3d half', 640794, true, [[1e4, 2.64, 0.84], [1e5, 1.68, 0.36], [5e5, 1.08, 0.2], [1e6, 0.9, 0.15], [5e6, 0.552, 0.081], [95624334, 0.3922, 0.02]]]
];

test('the sheet: the rule at c/D = 0.2 gives the sheet values, 2D and 3D', () => {
    for (const [label, area, is3D, rows] of SHEET) {
        for (const [n, size, want] of rows) {
            assert.equal(autoOpacity({ n, size, area, is3D, base: 1, level: 0.2 }), want, `${label} n=${n}`);
        }
    }
});

test('the default level is 0.2 and is used when none is given', () => {
    assert.equal(AUTO_OPACITY_LEVEL, 0.2);
    assert.equal(autoOpacity({ n: 1e5, size: 2.75, area: 575751 }), 0.14);
});

test('the design table (800x700, sizes from the curve): 100k 0.14, 1M 0.044', () => {
    // 2D, 800 x 700 = 560000 px^2: size at 100k is 2.75, at 1M 1.57
    assert.equal(autoOpacity({ n: 1e5, size: 2.75, area: 560000 }), 0.14);
    assert.equal(autoOpacity({ n: 1e6, size: 1.57, area: 560000 }), 0.044);
});

test('monotone: fewer points, a smaller size or a larger area are never fainter, between floor and cap', () => {
    const f = (n, size, area) => autoOpacity({ n, size, area });
    for (const size of [0.392, 1, 3]) {
        for (const area of [2e5, 6e5, 1.5e6]) {
            let prev = 2;
            for (let e = 3; e <= 8; e += 0.25) {
                const a = f(10 ** e, size, area);
                assert.ok(a <= prev, `n=1e${e} size=${size} area=${area}`);
                prev = a;
            }
        }
    }
    for (const n of [1e5, 1e6, 1e7]) {
        let prev = 2;
        for (let s = 0.4; s <= 6; s += 0.4) {
            const a = f(n, s, 6e5);
            assert.ok(a <= prev, `size ${s}`);
            prev = a;
        }
        prev = 0;
        for (let area = 1e5; area <= 4e6; area *= 1.5) {
            const a = f(n, 2, area);
            assert.ok(a >= prev, `area ${area}`);
            prev = a;
        }
    }
});

test('floor 0.02 at the largest counts, cap at base for few points, whatever the base', () => {
    assert.equal(AUTO_OPACITY_FLOOR, 0.02);
    assert.equal(autoOpacity({ n: 1e9, size: 0.392, area: 6e5 }), 0.02);
    assert.equal(autoOpacity({ n: 100, size: 5, area: 6e5 }), 1);
    assert.equal(autoOpacity({ n: 100, size: 5, area: 6e5, base: 0.6 }), 0.6);
    // base is the cap, not a multiplier: a dense plot is not scaled by it
    assert.equal(autoOpacity({ n: 1e6, size: 1.57, area: 6e5, base: 0.6 }), autoOpacity({ n: 1e6, size: 1.57, area: 6e5, base: 1 }));
    // a base below the floor is the floor
    assert.equal(autoOpacity({ n: 100, size: 5, area: 6e5, base: 0.001 }), 0.02);
});

test('the level scales the result: doubling it about doubles the opacity of dense plots', () => {
    const lo = autoOpacity({ n: 1e6, size: 1.57, area: 6e5, level: 0.1 });
    const mid = autoOpacity({ n: 1e6, size: 1.57, area: 6e5, level: 0.2 });
    const hi = autoOpacity({ n: 1e6, size: 1.57, area: 6e5, level: 0.4 });
    assert.ok(lo < mid && mid < hi);
    assert.ok(Math.abs(hi / mid - 2) < 0.2 && Math.abs(mid / lo - 2) < 0.2, `${lo} ${mid} ${hi}`);
});

test('3D: 0.9 and more is drawn as 1, below it the value; 2D keeps 0.9 as it is', () => {
    // overdraw 0.0095 => 1 - exp(-21) ~ 1; choose a value just under 0.9 and one above
    const area = 6e5;
    const under = autoOpacity({ n: 1e4, size: 2.64, area, is3D: true });    // 0.84 -> stays
    assert.ok(under < 0.9 && under > 0.8);
    const over = autoOpacity({ n: 5e3, size: 2.64, area, is3D: true });
    assert.equal(over, 1);
    assert.ok(autoOpacity({ n: 5e3, size: 2.64, area, is3D: false }) >= 0.9);
    assert.ok(autoOpacity({ n: 5e3, size: 2.64, area, is3D: false }) <= 1);
});

test('degenerate input gives the cap, not NaN', () => {
    for (const bad of [{ n: 0 }, { n: NaN }, { size: 0 }, { area: 0 }, { area: undefined }, { level: 0 }]) {
        const v = autoOpacity({ n: 1e6, size: 1, area: 6e5, ...bad });
        assert.equal(v, 1, JSON.stringify(bad));
    }
});

test('a manual size changes the result: the opacity follows the size drawn', () => {
    const auto = autoPointStyle(5e5, BASE, false, 1309693);
    const big = autoPointStyle(5e5, BASE, false, 1309693, 6);
    const small = autoPointStyle(5e5, BASE, false, 1309693, 1);
    assert.equal(big.size, auto.size, 'the automatic size itself is unchanged');
    assert.ok(big.opacity < auto.opacity && auto.opacity < small.opacity, `${big.opacity} ${auto.opacity} ${small.opacity}`);
    assert.equal(big.opacity, autoOpacity({ n: 5e5, size: 6, area: 1309693 }));
});

test('applyAutoPointStyle: a size the user set is read live by the automatic opacity; an opacity the user set is not touched', () => {
    const s = { autoPointSize: false, autoPointOpacity: true, pointSize: 3, pointOpacity: 1 };
    applyAutoPointStyle(s, 5e5, BASE, 1309693);
    assert.equal(s.pointSize, 3);
    assert.equal(s.pointOpacity, autoOpacity({ n: 5e5, size: 3, area: 1309693 }));
    s.pointSize = 6;                                  // the slider is dragged
    assert.equal(applyAutoPointStyle(s, 5e5, BASE, 1309693), true);
    assert.equal(s.pointOpacity, autoOpacity({ n: 5e5, size: 6, area: 1309693 }));
    const fixed = { autoPointSize: true, autoPointOpacity: false, pointSize: 1, pointOpacity: 0.5 };
    applyAutoPointStyle(fixed, 5e5, BASE, 1309693);
    assert.equal(fixed.pointOpacity, 0.5);
});

test('the opacity reads the size drawn, the size never reads the opacity', () => {
    for (const base of [{ size: 5, opacity: 1 }, { size: 5, opacity: 0.3 }]) {
        assert.equal(autoPointStyle(1e6, base, false, 575751).size, autoPointStyle(1e6, { size: 5, opacity: 1 }, false, 575751).size);
    }
});

test('site settings: level changes the opacity, sizeScale the size of crowded plots, never above the base', () => {
    const dflt = autoPointStyle(1e6, BASE, false, 575751);
    assert.deepEqual(autoPointStyle(1e6, { ...BASE, level: 0.2, sizeScale: 1 }, false, 575751), dflt);
    assert.ok(autoPointStyle(1e6, { ...BASE, level: 0.4 }, false, 575751).opacity > dflt.opacity);
    const bigger = autoPointStyle(1e6, { ...BASE, sizeScale: 2 }, false, 575751);
    assert.ok(bigger.size > dflt.size);
    // opacity reads the larger size drawn: fainter points, the ink stays about the same
    assert.ok(bigger.opacity < dflt.opacity);
    // few points keep the default size whatever the scale; a scale never takes the size above the base
    assert.equal(autoPointStyle(100, { ...BASE, sizeScale: 4 }, false, 575751).size, autoPointStyle(100, BASE, false, 575751).size);
    assert.equal(autoValue(1e6, 5, AUTO_CURVE.size, 1e6), 5);
    // missing or bad settings fall back to the defaults
    for (const bad of [undefined, 0, -1, NaN]) {
        assert.deepEqual(autoPointStyle(1e6, { ...BASE, level: bad, sizeScale: bad }, false, 575751), dflt);
    }
});

test('the grey points take their opacity from the same rule, for their own count', async () => {
    const { greyMarker } = await import('../../../static/js/utils/point-style.js');
    const g = greyMarker({}, 2e5);
    assert.equal(g.opacity, autoPointStyle(2e5, { size: 5, opacity: 0.7 }, false).opacity);
    assert.ok(g.opacity < 0.7);
});

// the rise allowed where the drawn size steps from s1 to s2 (s2 < s1): the overdraw k goes with s^2, so the opacity of the same
// coverage target 1 - (1 - a) ** ((s1 / s2) ** 2) at most (a little slack for the two-digit rounding)
const rise = (before, s1, s2) => 1 - (1 - before) ** ((s1 / s2) ** 2);

test('N sweep: non-increasing in N at a fixed drawn size; at a size snap the rise is what the overdraw explains', () => {
    for (const area of [575751, 1309693]) {
        let prev = null;
        for (let e = 3; e <= 8; e += 0.05) {
            const n = 10 ** e;
            const st = autoPointStyle(n, BASE, false, area);
            const a = autoOpacity({ n, size: st.size, area });
            assert.equal(a, st.opacity);
            if (prev) {
                if (st.size === prev.size) assert.ok(a <= prev.a + 1e-12, `n=1e${e} area=${area} fixed size ${st.size}`);
                else {
                    assert.ok(st.size < prev.size, 'the size only falls with N');
                    const cap = Math.min(1, rise(prev.a, prev.size, st.size));
                    assert.ok(a <= cap * 1.05 + 0.005, `n=1e${e} area=${area}: ${prev.size} -> ${st.size}, ${prev.a} -> ${a}, allowed ${cap}`);
                }
            }
            prev = { a, size: st.size };
        }
    }
});

test('area sweep: non-decreasing in the area at a fixed drawn size; at a size snap the change is what the overdraw explains', () => {
    for (const n of [1e5, 1e6, 5e6]) {
        let prev = null;
        for (let e = -3; e <= 3; e += 0.1) {
            const area = REF * 2 ** e;
            const st = autoPointStyle(n, BASE, false, area);
            const a = st.opacity;
            if (prev) {
                if (st.size === prev.size) assert.ok(a >= prev.a - 1e-12, `n=${n} area 2^${e} fixed size ${st.size}`);
                else {
                    assert.ok(st.size > prev.size, 'the size only grows with the area');
                    // a larger drawn size s2 > s1 raises the overdraw by (s2/s1)^2 at the same count and area: the opacity may fall by that much
                    // and no more (the area itself raises it)
                    const floorOf = 1 - (1 - prev.a) ** ((prev.size / st.size) ** 2) ;
                    assert.ok(a >= Math.min(prev.a, floorOf) * 0.95 - 0.005, `n=${n} area 2^${e}: ${prev.size} -> ${st.size}, ${prev.a} -> ${a}`);
                }
            }
            prev = { a, size: st.size };
        }
    }
});
const REF = 660 * 332;
