/**
 * The tick labels under the distribution of a binning (binning-preview.js): which of them are drawn so that none touches another.
 * The first and the last always are; between them a label is dropped when its box would meet the box of the one kept before it, or
 * the last one's. Pure over measured boxes; `fitTicks` measures the spans of the drawn strip and hides the ones dropped.
 */

/** The space kept free between two labels, in px. */
// export-unused-ok: the unit test measures against the same gap
export const TICK_GAP_PX = 6;

/**
 * @param {{x: number, w: number}[]} boxes - each label's centre and width in px, left to right
 * @param {number} [gap] - px kept between two labels
 * @returns {boolean[]} for each label, whether it is drawn
 */
// export-unused-ok: the unit test pins the rule on measured boxes
export function visibleTicks(boxes, gap = TICK_GAP_PX) {
    const n = boxes.length;
    const keep = boxes.map(() => false);
    if (n === 0) return keep;
    const left = (b) => b.x - b.w / 2;
    const right = (b) => b.x + b.w / 2;
    keep[0] = true;
    if (n === 1) return keep;
    keep[n - 1] = right(boxes[0]) + gap <= left(boxes[n - 1]);
    let edge = right(boxes[0]);
    const stop = left(boxes[n - 1]) - gap;
    for (let i = 1; i < n - 1; i++) {
        if (left(boxes[i]) >= edge + gap && right(boxes[i]) <= stop) { keep[i] = true; edge = right(boxes[i]); }
    }
    // the last label is drawn even when the first one reaches it: the range's end says more than the one next to it
    if (!keep[n - 1]) { keep[n - 1] = true; keep[0] = false; }
    return keep;
}

/** Hide the spans of `ticks` whose boxes meet; run once the strip is laid out, and again when it changes width. */
function fitTicks(ticks) {
    const spans = Array.from(ticks.children);
    spans.forEach((s) => { s.hidden = false; });
    const width = ticks.clientWidth;
    if (!(width > 0)) return false;
    const keep = visibleTicks(spans.map((s) => ({ x: (parseFloat(s.style.left) / 100) * width, w: s.offsetWidth })));
    spans.forEach((s, i) => { s.hidden = !keep[i]; });
    return true;
}

/** Fit the labels when the strip first has a width, and whenever its width changes. */
export function keepTicksFit(ticks) {
    if (typeof ResizeObserver === 'function') new ResizeObserver(() => fitTicks(ticks)).observe(ticks);
    else if (typeof requestAnimationFrame === 'function') { const again = () => { if (!fitTicks(ticks)) requestAnimationFrame(again); }; requestAnimationFrame(again); }
}
