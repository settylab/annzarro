/**
 * An exported image holds the whole legend.
 *
 * On screen Plotly keeps a legend no taller than the plot (half the graph for a legend above or below
 * it): the rest sits in a clipped box that scrolls. An image has no scrolling, so a long legend lost
 * its end. The export takes the clip and the scroll bar off the legend and, where the legend now runs
 * past the image, makes the image taller (the plot keeps its size). A legend above the plot (anchored at its
 * lower edge) grows upwards, any other downwards: neither comes over the plot. A legend that fit is left alone.
 *
 * `extraHeight`, `growsUp` and `translateY` are pure; annzarro/tests/js/legend-export.test.mjs runs them in Node.
 */

/** Px of room left under a legend that was taller than the plot. */
export const LEGEND_PAD = 8;

/** The y of a `translate(x,y)` attribute, 0 when there is none. */
export function translateY(transform) {
    const m = /translate\(\s*(-?[\d.eE+-]+)[ ,]+(-?[\d.eE+-]+)/.exec(String(transform || ''));
    return m ? parseFloat(m[2]) : 0;
}

/** Px the image must grow so a legend at `top` with `height` ends inside it, with a margin; 0 if it already does. */
export function extraHeight(imageHeight, top, height, pad = LEGEND_PAD) {
    const need = Math.ceil(top + height + pad - imageHeight);
    return Number.isFinite(need) && need > 0 ? need : 0;
}

/** Px a legend grows upwards when all of it is shown: 0 for one that is not anchored at its lower edge. */
export function growsUp(lg) {
    return lg.yanchor === 'bottom' ? Math.max(0, lg._height - (lg._effHeight ?? lg._height)) : 0;
}

/** The drawn legends of a layout: `legend`, `legend2`, ... (a legend in columns is one legend per column). */
function legendsOf(fullLayout) {
    const out = [];
    for (let i = 1; fullLayout && fullLayout[i === 1 ? 'legend' : `legend${i}`]; i++) {
        out.push([i === 1 ? 'legend' : `legend${i}`, fullLayout[i === 1 ? 'legend' : `legend${i}`]]);
    }
    return out;
}

/** Whether Plotly shows only part of a legend of a drawn graph. */
export function legendIsClipped(fullLayout) {
    return !!fullLayout && fullLayout.showlegend !== false
        && legendsOf(fullLayout).some(([, lg]) => lg._height > (lg._effHeight ?? lg._height) + 0.5);
}

/**
 * Show the whole legend in an SVG of `fullLayout`'s graph (an element, edited in place).
 * All is reckoned in the drawing's own px, those of the viewBox: Plotly writes one for an SVG file alone, whose width and height it multiplies by the scale.
 * @returns {number} px of the drawing the image grew by (the SVG's height and viewBox are already updated), 0 if nothing changed
 */
export function unclipLegend(svg, fullLayout) {
    if (!svg || !legendIsClipped(fullLayout)) return 0;
    let extra = 0;
    let above = 0;
    const outer = parseFloat(svg.getAttribute('height')) || fullLayout.height;
    const own = (svg.getAttribute('viewBox') || '').split(/[ ,]+/).map(Number);
    const [left, first, width, height] = own.length === 4 && own.every(Number.isFinite) ? own : [0, 0, parseFloat(svg.getAttribute('width')) || fullLayout.width, outer];
    for (const [id, lg] of legendsOf(fullLayout)) {
        const box = svg.querySelector(`g.${id}`);
        if (!box) continue;
        const scroll = box.querySelector('.scrollbox');
        if (scroll) { scroll.removeAttribute('clip-path'); scroll.setAttribute('transform', ''); }
        box.querySelectorAll('.scrollbar').forEach(n => n.remove());
        const bg = box.querySelector('rect.bg');
        if (bg) bg.setAttribute('height', String(lg._height));
        const up = growsUp(lg);
        const top = translateY(box.getAttribute('transform')) - up;
        if (up) {
            box.setAttribute('transform', box.getAttribute('transform').replace(/(translate\([^, ]+[ ,]+)[^)]+/, `$1${top}`));
            above = Math.max(above, extraHeight(0, -top, 0));
        }
        extra = Math.max(extra, extraHeight(height, top, lg._height));
    }
    if (above + extra) {
        const grown = height + above + extra;
        svg.setAttribute('height', String(grown * outer / height));
        svg.setAttribute('viewBox', `${left} ${first - above} ${width} ${grown}`);
        // the white behind the plot grows with it: the snapshot's own rect, or Plotly's, whose fill is in its style
        const back = svg.querySelector(':scope > rect[width][height]');
        if (back && parseFloat(back.getAttribute('height')) === height) { back.setAttribute('height', String(grown)); back.setAttribute('y', String((parseFloat(back.getAttribute('y')) || 0) - above)); }
    }
    return above + extra;
}
