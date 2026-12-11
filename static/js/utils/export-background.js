/**
 * The background of an exported image (design-next/transparent-export.md). Pure functions over a layout and over SVG text, so Node
 * tests hold them; utils/plot-export.js applies them on the off-screen copy it draws, never on the live plot.
 *
 * - `opaquePaper`: an export is opaque unless asked otherwise. A layout whose paper is transparent (the Count Plot's own is) would
 *   otherwise give transparent margins in a PNG and black ones in a JPEG.
 * - `transparentLayout`: the paper, the plot area, every 3D scene and every legend transparent.
 * - `stripBackgroundRects`: the background rects Plotly leaves in the SVG, invisible but clutter in a vector editor.
 */

/** A fully transparent colour. */
// export-unused-ok: the Node test holds it
export const TRANSPARENT = 'rgba(0,0,0,0)';

/**
 * Whether 3D plots export transparent. The re-pinned Plotly fork's composite must write correct coverage alpha onto a transparent
 * clear (test 7 of the design); when it does not, this goes false: a plot with a 3D scene then exports opaque and its option is off.
 */
export const TRANSPARENT_3D = true;

/**
 * The alpha (0 to 1) of a CSS colour: `rgba()` and `hsla()` read it, `transparent` is 0, `#rrggbbaa` and `#rgba` read it, anything
 * else (a name, `#rrggbb`, `rgb()`) is opaque. Unknown text is opaque, so nothing is ever painted over on a guess.
 * @param {*} colour
 * @returns {number}
 */
// export-unused-ok: the Node test holds it
export function colourAlpha(colour) {
    if (typeof colour !== 'string') return 1;
    const text = colour.trim().toLowerCase();
    if (text === 'transparent') return 0;
    const fn = /^(?:rgba|hsla)\(([^)]*)\)$/.exec(text);
    if (fn) {
        const parts = fn[1].split(/[\s,/]+/).filter(Boolean);
        if (parts.length < 4) return 1;
        const a = parts[3].endsWith('%') ? parseFloat(parts[3]) / 100 : parseFloat(parts[3]);
        return Number.isFinite(a) ? Math.min(1, Math.max(0, a)) : 1;
    }
    const hex = /^#([0-9a-f]{4}|[0-9a-f]{8})$/.exec(text);
    if (hex) {
        const h = hex[1];
        return h.length === 4 ? parseInt(h[3] + h[3], 16) / 255 : parseInt(h.slice(6), 16) / 255;
    }
    return 1;
}

/**
 * The relative luminance (0 dark, 1 light) of a CSS colour written as `#rgb`, `#rrggbb` or `rgb()`/`rgba()`; null when it cannot be read.
 * @param {*} colour
 * @returns {number|null}
 */
// export-unused-ok: the Node test holds it
export function luminance(colour) {
    if (typeof colour !== 'string') return null;
    const text = colour.trim().toLowerCase();
    let rgb = null;
    const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})(?:[0-9a-f]{2})?$/.exec(text);
    if (hex) {
        const h = hex[1].length === 3 ? hex[1].split('').map((c) => c + c).join('') : hex[1];
        rgb = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
    } else {
        const fn = /^rgba?\(([^)]*)\)$/.exec(text);
        if (fn) rgb = fn[1].split(/[\s,/]+/).filter(Boolean).slice(0, 3).map(Number);
    }
    if (!rgb || rgb.length < 3 || rgb.some((v) => !Number.isFinite(v))) return null;
    const lin = rgb.map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
}

/** Whether a colour is light enough that text of it vanishes on a white page (relative luminance above 0.6). */
export function isLightColour(colour) {
    const l = luminance(colour);
    return l !== null && l > 0.6;
}

/**
 * The layout with an opaque paper: a paper with alpha below 1 becomes `fallback` (the plot theme's background). A layout whose paper is
 * opaque or unset is returned as it is, the same object.
 * @param {Object} layout
 * @param {string} fallback
 * @returns {Object}
 */
export function opaquePaper(layout, fallback) {
    if (!layout || layout.paper_bgcolor === undefined || colourAlpha(layout.paper_bgcolor) >= 1) return layout;
    return { ...layout, paper_bgcolor: fallback };
}

const SCENE = /^scene\d*$/;
const LEGEND = /^legend\d*$/;

/**
 * A copy of the layout with a transparent background: `paper_bgcolor`, `plot_bgcolor`, the `bgcolor` of every scene (`scene`,
 * `scene2`, ...) and of every legend present. Everything else, the scene axes' own `backgroundcolor` and annotations included, is as
 * it was. The input is not changed.
 * @param {Object} layout
 * @returns {Object}
 */
export function transparentLayout(layout) {
    const out = { ...(layout || {}), paper_bgcolor: TRANSPARENT, plot_bgcolor: TRANSPARENT };
    for (const [key, value] of Object.entries(out)) {
        if ((SCENE.test(key) || LEGEND.test(key)) && value && typeof value === 'object') out[key] = { ...value, bgcolor: TRANSPARENT };
    }
    return out;
}

/** Whether a layout has a 3D scene. */
export function hasScene(layout) {
    return Object.keys(layout || {}).some((key) => SCENE.test(key));
}

/** Whether an element's fill is fully transparent: `fill-opacity` 0, or a fill of alpha 0. */
function clear(el) {
    const opacity = el.getAttribute('fill-opacity');
    if (opacity !== null && parseFloat(opacity) === 0) return true;
    const style = el.getAttribute('style') || '';
    if (/fill-opacity:\s*0(?![.\d])/.test(style)) return true;
    const fill = el.getAttribute('fill');
    return fill !== null && colourAlpha(fill) === 0;
}

/**
 * The SVG text without its background rects: the paper rect (a `rect` that is a direct child of the root) and every `rect.bg`, when
 * their fill is fully transparent. An SVG with none such is returned unchanged, byte for byte; an opaque rect is never removed.
 * @param {string} svg
 * @returns {string}
 */
export function stripBackgroundRects(svg) {
    const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
    const root = doc.documentElement;
    if (!root || root.nodeName !== 'svg' || doc.querySelector('parsererror')) return svg;
    const drop = [];
    for (const el of root.querySelectorAll('rect')) {
        const bg = el.parentNode === root || (el.getAttribute('class') || '').split(/\s+/).includes('bg');
        if (bg && clear(el)) drop.push(el);
    }
    if (!drop.length) return svg;
    for (const el of drop) el.remove();
    return new XMLSerializer().serializeToString(root);
}

/** The order the root element's attributes are written in; any other follows in the order it came. */
const ROOT_ORDER = ['xmlns', 'xmlns:xlink', 'width', 'height', 'style', 'viewBox'];

/**
 * The SVG text with the attributes of its root element in one fixed order. Plotly's toSVG adds `style`, `width`, `height` and `viewBox`
 * as the page's drawing has left the root (a violin over cells came out with `style` before `viewBox` in three exports of four, after it in
 * the fourth), so the same figure was two files. Only the order of the root's attributes changes, never a value.
 * @param {string} svg
 * @returns {string}
 */
export function orderRootAttributes(svg) {
    const match = /^(\s*<svg\b)((?:\s+[^\s=>/]+="[^"]*")*)(\s*\/?>)/.exec(svg);
    if (!match) return svg;
    const attrs = [...match[2].matchAll(/\s+([^\s=>/]+)="([^"]*)"/g)].map((m) => [m[1], m[0]]);
    const rank = (name) => { const i = ROOT_ORDER.indexOf(name); return i < 0 ? ROOT_ORDER.length : i; };
    const sorted = attrs.map((a, i) => [a, i]).sort((p, q) => rank(p[0][0]) - rank(q[0][0]) || p[1] - q[1]).map(([a]) => a[1]);
    return match[1] + sorted.join('') + match[3] + svg.slice(match[0].length);
}
