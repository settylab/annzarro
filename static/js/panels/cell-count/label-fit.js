/**
 * Whether a label fits its slice (the pie of rings): measured text, the plot's real size, and the sector it must lie in.
 *
 * A label is a box, `lines` high and as wide as its widest line, centred on the point the figure puts it at. It fits when the box's
 * corners and edge middles all lie inside the slice (the annular sector of its ring and its arc) with a padding, which is the radial
 * band and the chord at that radius together, and nothing else. Text is measured with the canvas and the plot's font where there is a
 * page, and with a per-character width table of the same font (Open Sans, 12 px) where there is not (Node tests). Sizes are in
 * radii (1 = the pie's radius), so the pie's radius in px is needed: `radiusPx`.
 */
/** The plot's default font size; the plot's own (`look.fontSize`) is passed where it is known. */
const FONT_PX = 12;
/** A line of text takes 1.25 times the font size in height; a label keeps this much clear of its slice's edges. */
const PAD_PX = 3;
// export-unused-ok: the Node test measures the boxes with it
export const lineHeight = (fontPx = FONT_PX) => fontPx * 1.25;

let _ctx;
function context() {
    if (_ctx !== undefined) return _ctx;
    _ctx = null;
    if (typeof document !== 'undefined') {
        const c = document.createElement('canvas').getContext('2d');
        if (c) _ctx = c;
    }
    return _ctx;
}

/** Open Sans' widths at 12 px by kind of character (the table the canvas replaces in Node). */
function tableWidth(text) {
    let w = 0;
    for (const ch of text) {
        if ('il.,;:|!\'`'.includes(ch)) w += 3.4;
        else if ('ftrjI()[]- '.includes(ch)) w += 4.6;
        else if ('mwMW@%'.includes(ch)) w += 10.8;
        else if (ch >= 'A' && ch <= 'Z') w += 8;
        else if (ch >= '0' && ch <= '9') w += 6.9;
        else w += 6.7;
    }
    return w;
}

/** The width in px of a line of text in the plot's font. */
// export-unused-ok: the Node test measures the boxes with it
export function textPx(text, fontPx = FONT_PX) {
    const c = context();
    if (!c) return (tableWidth(text) * fontPx) / FONT_PX;
    c.font = `${fontPx}px "Open Sans", Verdana, Arial, sans-serif`;
    return c.measureText(text).width;
}

/**
 * The pie's radius in px: Plotly's pie fills the plot area (the margins taken off: left 60, right 20, top 20, bottom 50) less the legend
 * beside it, so the radius is half the smaller side. The legend is as wide as its widest entry (a bold heading's 8% wider) and its marker.
 * @param {?number[]} size - the plot's width and height in px; null: a reference plot
 * @param {string[]} legendNames - the legend's entries (tags and all)
 */
export function radiusPx(size, legendNames, fontPx = FONT_PX) {
    if (!Array.isArray(size) || !(size[0] > 0) || !(size[1] > 0)) return 180;
    const legend = legendNames.reduce((w, n) => Math.max(w, textPx(n.replace(/<[^>]+>/g, ''), fontPx) * (/<b>/.test(n) ? 1.08 : 1)), 0) + 58;
    return Math.max(40, Math.min(size[0] - 80 - legend, size[1] - 70) / 2);
}

/**
 * Whether a box lies inside an annular sector, with a padding. The sector is `[inner, outer]` radii and `[a0, a1]` radians clockwise from
 * 12 o'clock (a whole turn has no boundary lines); the box is centred at `(x, y)` in radii, `w` by `h`.
 */
function boxInSector({ x, y, w, h }, { inner, outer, a0, a1 }, pad) {
    const whole = a1 - a0 >= 2 * Math.PI - 1e-9;
    for (const [sx, sy] of [[-1, -1], [1, -1], [-1, 1], [1, 1], [0, -1], [0, 1], [-1, 0], [1, 0]]) {
        const px = x + (sx * w) / 2;
        const py = y + (sy * h) / 2;
        const r = Math.hypot(px, py);
        if (r < inner + pad || r > outer - pad) return false;
        if (whole) continue;
        const turn = (Math.atan2(px, py) + 2 * Math.PI) % (2 * Math.PI);
        const rel = (((turn - a0) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI);
        const span = a1 - a0;
        if (rel > span) return false;
        const d = Math.min(rel, span - rel);
        if (d < Math.PI / 2 && r * Math.sin(d) < pad) return false;
    }
    return true;
}

/**
 * The text a node's label may take, the fullest that fits its slice. In order of preference: the name and the number on two lines, then
 * the name alone, then the number alone; a name is cut with an ellipsis (down to four characters) before the number is dropped.
 * @param {{name: string, number: string, thin: boolean}} text - `thin`: the ring's band takes one line only
 * @param {{x: number, y: number}} at - where the label is centred, in radii
 * @param {{inner: number, outer: number, a0: number, a1: number}} sector
 * @param {number} rpx - the pie's radius in px
 * @param {number} [fontPx]
 * @returns {{lines: ?string[], cost: number}} the lines (null: none fits) and how far down the preference list they are (the cost of a dropped label is large)
 */
export function fitLines({ name, number, thin }, at, sector, rpx, fontPx = FONT_PX) {
    const cuts = (full) => {
        const out = [full];
        for (let n = full.length - 1; n >= 4; n--) out.push(`${full.slice(0, n - 1)}…`);
        return out;
    };
    const candidates = [];
    if (name && number && !thin) for (const c of cuts(name)) candidates.push([c, number]);
    if (name) for (const c of cuts(name)) candidates.push([c]);
    if (number) candidates.push([number]);
    for (let k = 0; k < candidates.length; k++) {
        const lines = candidates[k];
        const box = { x: at.x, y: at.y, w: lines.reduce((w, t) => Math.max(w, textPx(t, fontPx)), 0) / rpx, h: (lines.length * lineHeight(fontPx)) / rpx };
        if (boxInSector(box, sector, PAD_PX / rpx)) return { lines, cost: k };
    }
    return { lines: null, cost: 1000 };
}
