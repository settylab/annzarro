/**
 * Windows desktop app: the window controls (minimise, maximise, close) are drawn by the
 * system over the top right of the header (titleBarOverlay). Their colours are the header's
 * own, from the theme (static/css/theme.css), and follow a change of theme.
 *
 * Only the Windows frame needs this: macOS draws its buttons itself. The preload tells the
 * page which frame it has (<html data-desktop-frame>, see desktop-frame.css).
 */
import { THEME_EVENT } from './theme.js';

/**
 * A computed CSS colour ("rgb(1, 2, 3)", "rgba(1, 2, 3, 1)") as "#rrggbb"; null if it is not
 * an opaque rgb colour (the overlay cannot be transparent).
 * @param {string} css
 */
export function cssColorToHex(css) {
    const m = /^rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})(?:[\s,/]+([\d.]+%?))?\s*\)$/i.exec(String(css || '').trim());
    if (!m) return null;
    if (m[4] !== undefined) {
        const alpha = m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]);
        if (!(alpha >= 1)) return null;
    }
    const channels = [m[1], m[2], m[3]].map(Number);
    if (channels.some((c) => c > 255)) return null;
    return '#' + channels.map((c) => c.toString(16).padStart(2, '0')).join('');
}

/**
 * The overlay's colours from the header's computed style: its background, and its text
 * colour for the buttons' symbols. Null if either is not usable.
 * @param {{backgroundColor: string, color: string}} style
 */
export function overlayColors(style) {
    const color = cssColorToHex(style.backgroundColor);
    const symbolColor = cssColorToHex(style.color);
    return color && symbolColor ? { color, symbolColor } : null;
}

/**
 * Composite the layers that are drawn under one point onto each other: what the window
 * controls sit on. Each layer is {color, opacity}: its computed background colour and its own
 * opacity (a modal's backdrop is a black layer at 0.5). Layers come top first, as
 * document.elementsFromPoint gives them; the walk stops at the first opaque one.
 * @param {{color: string, opacity?: number}[]} layers
 * @returns {string|null} "#rrggbb", or null when no layer is a usable colour
 */
export function compositeLayers(layers) {
    const parse = (css) => {
        const m = /^rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})(?:[\s,/]+([\d.]+%?))?\s*\)$/i.exec(String(css || '').trim());
        if (!m) return null;
        const a = m[4] === undefined ? 1 : (m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]));
        return { rgb: [+m[1], +m[2], +m[3]], a: Math.min(1, Math.max(0, a)) };
    };
    const stack = [];  // top first, until one that hides everything below it
    for (const layer of layers) {
        const c = parse(layer.color);
        if (!c) continue;
        const opacity = layer.opacity === undefined || Number.isNaN(layer.opacity) ? 1 : layer.opacity;
        const alpha = c.a * Math.min(1, Math.max(0, opacity));
        if (alpha <= 0) continue;
        stack.push({ rgb: c.rgb, alpha });
        if (alpha >= 1) break;
    }
    if (!stack.length || stack[stack.length - 1].alpha < 1) return null;
    let out = stack[stack.length - 1].rgb.slice();
    for (let i = stack.length - 2; i >= 0; i--) {
        const { rgb, alpha } = stack[i];
        out = out.map((v, k) => v * (1 - alpha) + rgb[k] * alpha);
    }
    return '#' + out.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');
}

/** A symbol colour that reads on a "#rrggbb" background. */
export function symbolFor(hex) {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
    const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    return lum > 0.5 ? '#212529' : '#e6e9ec';
}

// The window controls are at the top right: the point under them, a little inside.
const PROBE_INSET_PX = 12;
const PROBE_Y_PX = 6;

/**
 * The colours of the window controls: what is drawn under them (the header, or the header
 * under a modal's backdrop), so they never sit in a box of their own. When only the header is
 * under them, its own text colour is the symbols'.
 */
export function controlsColors(win) {
    const doc = win.document;
    const header = doc.getElementById('app-header');
    const own = header ? overlayColors(win.getComputedStyle(header)) : null;
    if (typeof doc.elementsFromPoint !== 'function') return own;
    const x = Math.max(0, (win.innerWidth || 0) - PROBE_INSET_PX);
    const stack = doc.elementsFromPoint(x, PROBE_Y_PX);
    const layers = stack.map((el) => {
        const cs = win.getComputedStyle(el);
        return { color: cs.backgroundColor, opacity: parseFloat(cs.opacity) };
    });
    const color = compositeLayers(layers);
    if (!color) return own;
    if (own && own.color === color) return own;
    return { color, symbolColor: symbolFor(color) };
}

/**
 * Keep the Windows window controls in the colours of what is under them. A no-op elsewhere.
 * It looks again when the theme changes and when a modal, offcanvas or other backdrop is
 * shown, fades or goes (their dimming is a layer over the header that the system-drawn
 * controls cannot be under).
 * @returns {boolean} whether it is active
 */
export function startDesktopFrame(win = window) {
    const root = win.document.documentElement;
    const api = win.api;
    if (root.getAttribute('data-desktop-frame') !== 'win' || !api || typeof api.setTitleBarOverlay !== 'function') {
        return false;
    }
    let last = '';
    const sync = () => {
        const colors = controlsColors(win);
        if (!colors) return;
        const key = colors.color + colors.symbolColor;
        if (key === last) return;
        last = key;
        api.setTitleBarOverlay(colors);
    };
    const later = () => win.requestAnimationFrame(sync);
    sync();
    // The theme attribute changes first; the next frame has the new colours computed.
    win.addEventListener(THEME_EVENT, later);
    const doc = win.document;
    // A backdrop is added to and removed from <body>, and fades in and out (opacity).
    if (typeof win.MutationObserver === 'function' && doc.body) {
        new win.MutationObserver(later).observe(doc.body, { childList: true });
    }
    if (typeof doc.addEventListener === 'function') {
        doc.addEventListener('transitionend', (e) => { if (!e || e.propertyName === 'opacity') later(); }, true);
        for (const type of ['shown.bs.modal', 'hidden.bs.modal', 'shown.bs.offcanvas', 'hidden.bs.offcanvas']) {
            doc.addEventListener(type, later, true);
        }
    }
    return true;
}
