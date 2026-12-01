/**
 * The height of a line of text in a font, measured once per font and size in the page (an SVG text's bounding box, which is how
 * Plotly sizes its annotations), so the 3D labels are placed by the font that is really drawn and not by a table of fonts: a
 * machine whose fallback font differs measures its own. Cached. `null` where there is no page (Node) or the font is not loaded
 * yet (then nothing is cached: the next call measures again).
 */
const cache = new Map();

/**
 * @param {number} fontPx
 * @param {string} family - the CSS font family
 * @returns {number|null}
 */
export function measuredLineHeight(fontPx, family) {
    if (typeof document === 'undefined' || !document.body || typeof document.createElementNS !== 'function') return null;
    const key = `${fontPx}|${family}`;
    if (cache.has(key)) return cache.get(key);
    // a web font still loading would be measured as its fallback
    if (document.fonts && typeof document.fonts.check === 'function' && !document.fonts.check(`${fontPx}px ${family}`)) return null;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('style', 'position:absolute;left:-9999px;top:-9999px;visibility:hidden;pointer-events:none');
    const text = document.createElementNS(ns, 'text');
    text.setAttribute('style', `font-family:${family};font-size:${fontPx}px`);
    text.textContent = 'Hg';
    svg.appendChild(text);
    document.body.appendChild(svg);
    let height;
    try { height = text.getBBox().height; } catch { height = 0; }
    svg.remove();
    if (!(height > 0)) return null;
    cache.set(key, height);
    return height;
}
