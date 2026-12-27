/**
 * What a drawn Cell Plot shows, for the short matplotlib file of "Copy plain Python" and "Save plain Python" (annzarro/headless/plain.py writes it).
 *
 * The page is the one that knows the colors, the point size and the titles it drew. A group the user has hidden is not named: it is counted.
 */
import { DIVERGING_SCALES } from './color-scales.js';
import { colourTitleText } from './plot-titles.js';

/** A title as the user reads it: the plot holds it escaped for Plotly (utils/escape-html.js plotlyText). */
const plain = (title) => String((title && title.text !== undefined ? title.text : title) || '')
    .replace(/%\u200b\{/g, '%{').replace(/&lt;/g, '<').replace(/&amp;/g, '&');

/**
 * @param {HTMLElement} gd - the drawn plot
 * @param {object} settings - the panel's settings, as the figure's view records them
 * @param {{width: number, height: number, scale: number}} size - what Export would use
 * @returns {object} the facts the server writes the file from
 */
export function drawnFacts(gd, settings, size) {
    if (gd.__isLarge) throw new Error('No plain Python for this plot: it has too many points.');
    const data = gd.data || [], full = gd._fullData || [], layout = gd._fullLayout || {};
    const shown = (i) => !full[i] || full[i].visible === true;
    const facts = { width: size.width, height: size.height, scale: size.scale,
        xTitle: plain(layout.xaxis && layout.xaxis.title), yTitle: plain(layout.yaxis && layout.yaxis.title),
        equal: !!(layout.yaxis && layout.yaxis.scaleanchor), legend: layout.showlegend !== false,
        threeD: data.some((t) => t.type === 'scatter3d') };
    const groups = data.map((t, i) => [t, i]).filter(([t]) => t._azName !== undefined);
    const points = data.findIndex((t) => t.marker && t.x && t.x.length && t.x[0] !== null);
    if (points < 0) throw new Error('No plain Python for this plot: it shows no points.');
    const marker = (full[points] || data[points]).marker;
    facts.size = data[points].marker.size;
    facts.opacity = data[points].marker.opacity;
    if (groups.length) {
        // the drawn legend title is padded with markup (utils/legend-options.js): only whether there is one is read from it
        const titled = String((layout.legend && layout.legend.title && layout.legend.title.text) || '').replace(/<[^>]*>|\u00a0/g, '').trim() !== '';
        facts.colorTitle = titled ? colourTitleText(settings.color) : '';
        facts.others = groups.filter(([t, i]) => !t._azMissing && !shown(i)).length;
        facts.groups = groups.filter(([, i]) => shown(i)).map(([t]) => ({ name: String(t._azName), color: t.marker.color, missing: !!t._azMissing }));
        return facts;
    }
    const scaled = data.findIndex((t) => t.marker && t.marker.colorscale !== undefined);
    if (scaled < 0) {
        facts.color = data[points].marker.color;
        return facts;
    }
    const m = (full[scaled] || data[scaled]).marker;
    const bar = m.colorbar || marker.colorbar;
    facts.colorTitle = plain(bar && bar.title);
    const strongOnTop = settings.sortByColor !== false;
    facts.numeric = { scale: m.colorscale, min: m.cmin, max: m.cmax,
        order: strongOnTop ? (settings.centeringActive || DIVERGING_SCALES.has(settings.colorScale) ? 'abs' : 'value') : null };
    return facts;
}
