/**
 * What a drawn Cell Plot or Gene Plot shows, for the short matplotlib file of "Copy plain Python" and "Save plain Python" (annzarro/headless/plain.py writes it).
 *
 * The page is the one that knows the colors, the point size and the titles it drew. A group the user has hidden is not named: it is counted.
 */
import { countFacts, plainCounts } from './plain-count-facts.js';
import { matrixFacts, plainModels } from './plain-matrix-facts.js';
import { DIVERGING_SCALES } from './color-scales.js';
import { colourTitleText } from './plot-titles.js';
import { NO_FILL } from './focus-style.js';
import { isFocusTrace } from './trace-marks.js';
import { legendMaxOf, LEGEND_ALL } from './legend-length.js';

/**
 * Every setting a Cell Plot can hold, by what the file does with it. tests/js/plain-python-settings.test.mjs fails when the schema
 * holds a setting that is in none of the four.
 *   drawn    the file shows its effect (from what was drawn, or from the setting);
 *   refused  no file is written while it is on, and the page says why;
 *   style    changes how the figure looks, never what it says (fonts, frame, colors of lines, where the legend stands): matplotlib's own;
 *   none     it changes nothing in an exported figure, or only under a setting that is refused.
 */
// export-unused-ok: held by the Node test (plain-python-settings.test.mjs)
export const SETTINGS = Object.freeze({
    drawn: [
        'x', 'y', 'xaxisTitle', 'yaxisTitle', 'color', 'pointSize', 'pointOpacity', 'autoPointSize', 'autoPointOpacity', 'colorScale',
        'categoryPalette', 'colorMin', 'colorMax', 'colorRangeUnits', 'colorReversed', 'lockColorRange', 'colorLockedLimits',
        'centeringActive', 'signedColourDefault', 'hideNaN', 'sortByColor', 'highlightFocusedCell', 'highlightFocusedGene', 'equalAspect', 'viewport2D',
        'showAxisTitles', 'showAxisLines', 'showAxisLabels', 'showTickMarks', 'showZeroLines', 'showGrid', 'flipX', 'flipY',
        'focusedScale', 'focusedOpacity', 'focusedEdgeWidth', 'focusedColor', 'focusedNoFill', 'focusedEdgeColor', 'showLegend',
        'showLegendTitle', 'colorsPast', 'exportWidth', 'exportHeight', 'scaleExport', 'exportTransparent',
    ],
    refused: [
        'legendMax', 'z', 'zaxisTitle', 'viewport3D', 'flipZ', 'hideOutliers', 'tableFilter', 'showScaleBar', 'scaleBarSize',
        'scaleBarUnit', 'scaleBarCorner',
    ],
    style: [
        'fontFamily', 'fontSize', 'textColor', 'bgColor', 'showBackdrop', 'backdropColor', 'gridColor', 'gridLineWidth', 'axisColor',
        'axisLineWidth', 'zeroLineColor', 'zeroLineWidth', 'tickCount', 'tickDensity', 'showSpikes', 'styleDefault', 'bare',
        'colourModel', 'legendPosition', 'legendTitleSize', 'legendTitleAlign', 'legendTitleGap', 'legendDotSize', 'legendColumns',
        'legendColumnGap', 'colorbarPosition', 'colorbarLength', 'colorbarTicks', 'margins',
    ],
    none: [
        'title', 'id', 'subsettedGenes', 'hoverInfo', 'hoverOff', 'showHoverInfo', 'enableZoom', 'enablePan', 'removeNonTableEntries', 'subsettedCells',
        'hideNonSubset', 'drawMode', 'notInTableScale', 'notInTableOpacity', 'notInTableColor',
    ],
});

/** A title as the user reads it: the plot holds it escaped for Plotly (utils/escape-html.js plotlyText). */
const plain = (title) => String((title && title.text !== undefined ? title.text : title) || '')
    .replace(/%\u200b\{/g, '%{').replace(/&lt;/g, '<').replace(/&amp;/g, '&');

/**
 * What the file of the plot `panelId` names: always the columns, genes and groups ('shown'), whatever the picture shows of them; the
 * focused cell or gene where it is ringed; the cell whose values a Gene Plot reads. The line beside the buttons says them, and the
 * server writes no file that names more than the line said.
 */
export const saidBeside = new WeakMap();     // the plot's element: the names its line said when it was last painted
export const namesHeld = (panelId, config, ringed) => ['shown', ...(ringed ? ['focused'] : []),
    ...(panelId.startsWith('gene') && [config.x, config.y, config.color].some((r) => r && r.type === 'layer') ? ['values'] : [])];
export function heldWords(panelId, held) {
    const focused = held.includes('focused') ? `the focused ${panelId.startsWith('gene') ? 'gene' : 'cell'}` : '';
    const values = held.includes('values') ? 'the cell whose values it shows' : '';
    const more = focused && values ? `, and the names of ${focused} and of ${values}` : focused || values ? `, and the name of ${focused || values}` : '';
    // genes, groups and columns are said whatever the picture shows of them (a legend or titles switched off)
    return `, the columns it reads and the names of the genes and groups shown${more}`;
}

/** The trace that rings the focused cell or gene (panels/plot-utilities/plot-update.js), or nothing. */
export const focusRing = (gd) => (gd.data || []).find((t) => isFocusTrace(t) && t.x && t.x.length) || null;

/**
 * @param {HTMLElement} gd - the drawn plot
 * @param {object} settings - the panel's settings, as the figure's view records them
 * @param {{width: number, height: number, scale: number}} size - what Export would use
 * @returns {object} the facts the server writes the file from
 */
export function drawnFacts(gd, settings, size) {
    if (plainCounts.has(gd)) return countFacts(gd, plainCounts.get(gd)(), size);      // a Cell Count Plot's bars, histogram or heatmap
    if (plainModels.has(gd)) return matrixFacts(gd, plainModels.get(gd)(), size);      // a Cell-Gene Plot's dots or heatmap
    if (gd.__isLarge) throw new Error('No plain Python for this plot: it has too many points.');
    if (settings.showScaleBar) throw new Error('No plain Python for this plot: it has a scale bar.');
    if ((gd.data || []).some((t) => t._azJoined)) throw new Error('No plain Python for this plot: it has more than 64 groups.');
    const data = gd.data || [], full = gd._fullData || [], layout = gd._fullLayout || {};
    const shown = (i) => !full[i] || full[i].visible === true;
    const facts = { width: size.width, height: size.height, scale: size.scale,
        xTitle: plain(layout.xaxis && layout.xaxis.title), yTitle: plain(layout.yaxis && layout.yaxis.title),
        equal: !!(layout.yaxis && layout.yaxis.scaleanchor), legend: layout.showlegend !== false,
        threeD: data.some((t) => t.type === 'scatter3d'), grid: settings.showGrid !== false, transparent: !!size.transparent,
        flipX: settings.flipX === true, flipY: settings.flipY === true, ranges: gd.__azSavedRanges ? gd.__azSavedRanges() : null,     // the zoom as Export draws it, a stale one dropped
        axisLines: !(layout.xaxis && layout.xaxis.showline === false), tickLabels: !(layout.xaxis && layout.xaxis.showticklabels === false),
        tickMarks: !(layout.xaxis && layout.xaxis.ticks === ''), zeroLines: settings.showZeroLines === true };
    const ring = focusRing(gd);
    if (ring) {
        const m = ring.marker;
        facts.ring = { size: m.size, color: m.color === NO_FILL ? null : m.color, edge: m.line.color, width: m.line.width, opacity: m.opacity };
    }
    const groups = data.map((t, i) => [t, i]).filter(([t]) => t._azName !== undefined);
    const points = data.findIndex((t) => t !== focusRing(gd) && t.marker && t.x && t.x.length && t.x[0] !== null);
    if (points < 0) throw new Error('No plain Python for this plot: it shows no points.');
    const marker = (full[points] || data[points]).marker;
    facts.size = data[points].marker.size;
    facts.opacity = data[points].marker.opacity;
    if (groups.length) {
        const most = legendMaxOf(settings);      // the page then lists the first names and says how many more there are
        if (facts.legend && most !== LEGEND_ALL && groups.filter(([, i]) => shown(i)).length > most) {
            throw new Error('No plain Python for this plot: the legend is shortened.');
        }
        // the drawn legend title is padded with markup (utils/legend-options.js): only whether there is one is read from it
        const titled = String((layout.legend && layout.legend.title && layout.legend.title.text) || '').replace(/<[^>]*>|\u00a0/g, '').trim() !== '';
        facts.colorTitle = titled ? colourTitleText(settings.color) : '';
        facts.others = groups.filter(([t, i]) => !t._azMissing && !shown(i)).length;
        facts.someHidden = groups.some(([, i]) => !shown(i));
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
    // Plotly takes a reversed scale as a switch beside the stops; matplotlib gets the stops turned round
    const scale = m.reversescale ? m.colorscale.map(([at, color]) => [1 - at, color]).reverse() : m.colorscale;
    facts.colorbar = m.showscale !== false;      // layout.showlegend is about the legend: false where no trace has an entry
    facts.numeric = { scale, min: m.cmin, max: m.cmax,
        // a log color scale: the bar's ticks as the page labels them, in original units
        ticks: settings.color.log && bar && bar.tickvals ? Array.from(bar.tickvals, (at, i) => [at, String(bar.ticktext[i])]) : null,
        order: strongOnTop ? (settings.centeringActive || DIVERGING_SCALES.has(settings.colorScale) ? 'abs' : 'value') : null };
    return facts;
}
