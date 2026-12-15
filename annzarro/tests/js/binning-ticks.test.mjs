/**
 * The tick labels under the bins preview (panels/partition-options/binning-ticks.js): no two drawn labels overlap, the first and the
 * last are kept. Label widths are measured as the strip's font gives them (11px tabular digits, 6.1px a character).
 *
 * Run:  node --test annzarro/tests/js/binning-ticks.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { visibleTicks, TICK_GAP_PX } = await import('../../../static/js/panels/partition-options/binning-ticks.js');

const CHAR_PX = 6.1;
const figure = (x) => String(Number(Number(x).toPrecision(3)));
/** The boxes of `n` equal-width bins over lo..hi on a strip `width` px wide: one label per inner edge. */
function boxesOf(n, lo, hi, width) {
    return Array.from({ length: n - 1 }, (_, i) => {
        const v = lo + ((hi - lo) * (i + 1)) / n;
        return { x: ((v - lo) / (hi - lo)) * width, w: figure(v).length * CHAR_PX };
    });
}
const drawn = (boxes) => boxes.filter((_, i) => visibleTicks(boxes)[i]);
const overlaps = (shown) => shown.some((b, i) => i > 0 && b.x - b.w / 2 < shown[i - 1].x + shown[i - 1].w / 2 + TICK_GAP_PX - 1e-9);

test('12 and 50 bins of total_counts: no two drawn labels overlap, and the first and last stay', () => {
    for (const n of [12, 50]) {
        for (const width of [620, 300, 200]) {
            const boxes = boxesOf(n, 1790, 97200, width);
            const keep = visibleTicks(boxes);
            assert.equal(keep[0], true, `first of ${n} at ${width}`);
            assert.equal(keep.at(-1), true, `last of ${n} at ${width}`);
            assert.equal(overlaps(drawn(boxes)), false, `${n} bins at ${width}px: ${JSON.stringify(drawn(boxes).map((b) => Math.round(b.x)))}`);
        }
    }
});

test('the strip of the docs figure (12 bins, 300 px) drops labels, where every label at full width met the next', () => {
    const boxes = boxesOf(12, 1790, 97200, 300);
    assert.equal(overlaps(boxes), true, 'all eleven would touch');
    const keep = visibleTicks(boxes);
    assert.ok(keep.filter(Boolean).length >= 3 && keep.filter(Boolean).length < boxes.length);
});

test('labels with room are all kept, and an empty or single list is safe', () => {
    assert.deepEqual(visibleTicks(boxesOf(4, 0, 10, 600)), [true, true, true]);
    assert.deepEqual(visibleTicks([]), []);
    assert.deepEqual(visibleTicks([{ x: 5, w: 20 }]), [true]);
});
