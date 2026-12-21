/** A drawn legend title moved over its labels (utils/legend-options.js works out by how much). */
/**
 * Move the drawn legend title right by `meta.azTitleShift` px (a transform on its text, so its stored text stays the name),
 * as far as the legend has room: Plotly has sized and clipped the legend for the unmoved title, so a title that is the
 * widest thing in it would lose its end.
 */
export function shiftLegendTitles(gd) {
    if (!gd || !gd.layout || typeof gd.querySelectorAll !== 'function') return;
    const meta = gd.layout.meta || {};
    let dx = Number(meta.azTitleShift) || 0;
    const note = meta.azTitleAlign === 'centre' || meta.azTitleAlign === 'right';
    const el = gd.querySelector('g.legend text[class$="titletext"]');
    if (!el) return;
    const width = Number(gd.querySelector('g.legend rect.bg')?.getAttribute('width'));
    const text = width > 0 && el.getBBox ? el.getBBox() : null;
    if (text) dx = Math.max(0, Math.min(dx, width - text.x - text.width));
    if (dx > 0 && !note) el.setAttribute('transform', `translate(${Math.round(dx * 100) / 100},0)`);
    else el.removeAttribute('transform');
}
