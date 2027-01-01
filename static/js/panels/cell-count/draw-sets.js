/**
 * The Venn and UpSet figures of the count plot (V2, CNT-11 to CNT-13, CNT-19 to CNT-21, CNT-23).
 *
 * Pure: `buildFigure(setPlot, theme, options)` returns Plotly's `{ data, layout, config }` and touches no DOM, so Node
 * tests hold the figure. `setPlot` is V1's `setPlotModel` result (utils/set-plot-model.js). The model has already sorted,
 * cut and filtered the regions: this file draws `shown` in the order given and states `hidden`. It never recounts,
 * and it reads only the shown regions, so a paint costs what the bars cost whatever the number of regions (65,535 at
 * 16 sets).
 *
 * Venn (2 or 3 sets; one is drawn too) is circles of equal size with each region's count and share, not area
 * proportional, unless `proportional` is set: then the areas follow the counts (utils/venn-euler.js; exact for two sets, a fit
 * for three), the plot always says under it how well (`fit`), and every region that has cells shows its count: inside it when
 * it fits (`labelFits`: the region's widest inscribed circle against the label's size at the plot's size), else on a leader
 * line beside the diagram, else in the "Not drawn" line when circles cannot draw the region at all. A set's name carries its
 * size.
 * Each circle has its set's colour and a label with the letter and the name (cut short, the whole name in the hover),
 * which `names: false` leaves off. The text is the theme's text colour over the circles' 0.3 fill, which reads on both. UpSet is intersection bars over a dot matrix, with the sets named in full and a bar for each set's size
 * in its colour; the bars are one neutral colour unless the plot is coloured.
 *
 * Both modes ship one trace that carries `customdata` = the region's index in `setPlot.regions`, so a click can
 * offer Save as grouping (CNT-21) without a lookup. Shapes and annotations export to PNG and SVG with the figure.
 */
import { fmtFraction } from '../../utils/csv-format.js';
import { plotlyText } from '../../utils/escape-html.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { scaleKeys, finiteRange } from './colour.js';
import { defaultSetColour } from '../../utils/set-colours.js';
import { eulerLayout, halfExtent, MATCH_AT, APPROX_AT } from '../../utils/venn-euler.js';
import { shareText } from '../cell-grouping/group-rows.js';
import { logTicks } from '../../utils/log-ticks.js';

const VENN_MAX_SETS = 3;
const UPSET_MAX_SETS = 16;
/** Below this width the set-size bars move under the matrix (UX 4.8). */
const NARROW_PX = 560;
const ROW_PX = 22;
const BARS_PX = 240;
const GAP_PX = 28;
const GLYPH_PX = 7;
/** The longest a set's name is written beside its circle: more is cut, and the whole name is in the hover. */
const LABEL_CHARS = 20;
/** The colour of each set of a SetPlot: the one set in the model (`colour`), else the default of its position. */
const coloursOf = (plot) => plot.sets.map((set, s) => set.colour || defaultSetColour(s));

/** Venn geometry: circle centres, radius 1, and where each region's label sits (by the bit code of its key). */
const VENN = Object.freeze({
    1: { centres: [[0, 0]], letters: [[0, 1.15]], labels: { 1: [0, 0] } },
    2: {
        centres: [[-0.55, 0], [0.55, 0]], letters: [[-0.55, 1.15], [0.55, 1.15]],
        labels: { 1: [-1.1, 0], 2: [1.1, 0], 3: [0, 0] }
    },
    3: {
        centres: [[-0.55, 0.32], [0.55, 0.32], [0, -0.62]], letters: [[-0.55, 1.47], [0.55, 1.47], [0, -1.77]],
        labels: { 1: [-1.0, 0.6], 2: [1.0, 0.6], 4: [0, -1.3], 3: [0, 0.85], 5: [-0.62, -0.3], 6: [0.62, -0.3], 7: [0, 0] }
    }
});

/** Text height and width per character of a region's label, in pixels, for `labelFits`. */
const LINE_PX = 16;
/** The width of a character of a leader label (13 px text) and of a set's name (14 px text), and the height of a name, in pixels. */
const LEADER_CHAR_PX = 7.2;
const NAME_CHAR_PX = 7.6;
const NAME_PX = 18;
/** How far the leader labels stand from the diagram, in plot units. */
const LEADER_OFFSET = 0.3;
/** The plot's room, in pixels, when the caller gives no width or height (the panel's usual size). */
const DEFAULT_PX = [720, 540];

const plain = (n) => n.toLocaleString('en-US');

const text = Object.freeze({
    cells: 'Cells in region',
    setSize: 'Cells in set',
    noSet: (n) => `${plain(n)} cells in no ${VOCABULARY.word.set}`,
    hidden: (h) => `${fmtFraction(h.share)} of cells are in ${h.regions.toLocaleString('en-US')} bars not shown`,
    changed: (name) => `${name} (group changed)`,
    deleted: (name) => `${name} (deleted)`
});

function regionLabel(region, labels) {
    if (labels === 'none') return '';
    const count = plain(region.count);
    const share = fmtFraction(region.share);
    if (labels === 'count') return count;
    if (labels === 'share') return share;
    if (labels === 'percent') return shareText(region.share);
    if (labels === 'countPercent') return `${count}<br>${shareText(region.share)}`;
    return `${count}<br>${share}`;
}

function setName(set) {
    if (set.state === 'changed') return text.changed(set.name);
    if (set.state === 'deleted') return text.deleted(set.name);
    return set.name;
}

const F = VOCABULARY.countSets.fit;
/** A share as a percent, one decimal, as the labels, the group list and the hover write it. */
const percent = shareText;
/** "A only", "A and C only", "A, B and C": the sets of a region by their letters. */
function regionName(code, sets) {
    const letters = [];
    for (let s = 0; s < sets.length; s++) if (code & (1 << s)) letters.push(sets[s].letter);
    const who = letters.length < 3 ? letters.join(' and ') : `${letters.slice(0, -1).join(', ')} and ${letters[letters.length - 1]}`;
    return letters.length < sets.length ? `${who} only` : who;
}
/** Regions named one after another: the names hold "and" and a comma themselves, so they are told apart by a semicolon. */
const listOf = (names) => names.join('; ');

/** The sentence under a proportional Venn and what it says of the fit (venn-area-082.md 3.2). */
function fitStatement(layout, sets) {
    if (layout.exact) return { text: F.match, poor: false, notDrawn: [], off: [] };
    const named = (list) => listOf(list.map((r) => regionName(r.code, sets)));
    const off = layout.regions.filter((r) => r.off && r.exists);
    const large = off.filter((r) => r.direction === 'large'), small = off.filter((r) => r.direction === 'small');
    const pct = Math.max(1, Math.ceil(layout.diagError * 100 - 1e-9));
    let said;
    const poor = layout.diagError > APPROX_AT;
    if (poor) said = F.poor(pct);
    else if (layout.diagError <= MATCH_AT && !off.length) said = F.within(pct);
    else said = [F.approximate(pct), large.length ? F.large(named(large)) : '', small.length ? F.small(named(small)) : ''].filter(Boolean).join(' ');
    if (layout.shape === 'ellipses') said = poor || (layout.diagError <= MATCH_AT && !off.length) ? `${said.slice(0, -1)}${F.withEllipses}.` : `${said} ${F.ellipsesNote}`;
    return { text: said, poor, notDrawn: layout.missing, off };
}

/** What pointing at a region says: the sets it is in, the count and the share of the universe. */
function regionHover(region, sets, universe) {
    const names = [];
    for (let s = 0; s < sets.length; s++) if (region.key[s]) names.push(plotlyText(sets[s].name));
    const who = names.join(' and ') + (names.length < sets.length ? ' only' : '');
    return `${who}<br>${plain(region.count)} cells (${fmtFraction(region.share)} of ${plain(universe)} cells shown)`;
}

const codeOf = (key) => key.reduce((a, v, s) => a + (v ? 1 << s : 0), 0);

function themeLayout(theme) {
    return { paper_bgcolor: theme.bgColor, plot_bgcolor: theme.bgColor, font: { color: theme.textColor, size: 12 }, showlegend: false, hovermode: 'closest' };
}

const HIDDEN_AXIS = Object.freeze({
    autorange: false, fixedrange: true, tickmode: 'linear', tick0: 0, dtick: 1, ticks: '', showticklabels: false, showgrid: false,
    zeroline: false, showline: false
});
const CONFIG = Object.freeze({ responsive: true, displaylogo: false });

/** Whether a label of `chars` characters on `lines` lines fits a region with `room` (the radius of its widest inscribed circle, in plot units). */
function labelFits(room, chars, lines, pxPerUnit) {
    return room > 0 && 2 * room * pxPerUnit >= Math.max(lines * LINE_PX, 0.5 * chars * GLYPH_PX);
}

/** The fixed layout: circles of radius 1 and the places of `VENN`, the same whatever the counts. */
function fixedGeometry(k, geo) {
    return {
        circles: geo.centres.map(([x, y]) => ({ x, y, r: 1 })),
        labelAt: (code) => ({ at: geo.labels[code], room: Infinity }),
        letterAt: (s) => { const [lx, ly] = geo.letters[s]; return { x: lx, y: ly, side: k > 1 && ly > 0 ? (lx < 0 ? -1 : 1) : 0 }; },
        xRange: [-2.4, 2.4], yRange: [-2.0, 1.8], error: null
    };
}

/** The proportional layout (utils/venn-euler.js) with its label places, set letters and the ranges that hold it; null when no set has a cell. */
function proportionalGeometry(plot) {
    const k = plot.sets.length;
    const byCode = new Map(plot.regions.map((r) => [codeOf(r.key), r.count]));
    const layout = eulerLayout(k, (code) => byCode.get(code) || 0);
    if (!layout) return null;
    const { circles } = layout;
    const meanX = circles.reduce((a, c) => a + c.x, 0) / k, meanY = circles.reduce((a, c) => a + c.y, 0) / k;
    const lowest = k === 3 ? circles.reduce((m, c, i) => (c.y < circles[m].y ? i : m), 0) : -1;
    const below = lowest >= 0 && meanY - circles[lowest].y > 0.25;
    const half = circles.map(halfExtent);
    const lo = [circles.reduce((m, c, i) => Math.min(m, c.x - half[i][0]), Infinity), circles.reduce((m, c, i) => Math.min(m, c.y - half[i][1]), Infinity)];
    const hi = [circles.reduce((m, c, i) => Math.max(m, c.x + half[i][0]), -Infinity), circles.reduce((m, c, i) => Math.max(m, c.y + half[i][1]), -Infinity)];
    return {
        circles, layout, lo, hi,
        labelAt: (code) => {
            const r = layout.regions[code - 1];
            return r && r.exists && r.pole ? { at: [r.pole.x, r.pole.y], room: r.room, exists: true } : { at: [0, 0], room: 0, exists: false };
        },
        letterAt: (s) => {
            const c = circles[s];
            if (below && s === lowest) return { x: c.x, y: c.y - half[s][1] - 0.17, side: 0 };
            // two sets on one spot (equal sets) lean apart by their order; else by which side of the middle they are on
            const side = k > 1 ? (c.x < meanX - 1e-9 ? -1 : c.x > meanX + 1e-9 ? 1 : (s === 0 ? -1 : 1)) : 0;
            return { x: c.x, y: c.y + half[s][1] + 0.17, side };
        },
        xRange: [lo[0] - 1.0, hi[0] + 1.0], yRange: [lo[1] - 0.5, hi[1] + 0.5]
    };
}

/**
 * Where the labels that do not fit inside their region stand: on a side of the diagram nearest the region, in a column, sorted
 * along it, each at least its own height from the others, from the set names and from the diagram's other labels, so none overlap.
 * @param {{code: number, at: number[], chars: number, lines: number}[]} items - each region's pole in plot units, and its label's size
 * @param {{lo: number[], hi: number[], px: number, obstacles?: {x0: number, x1: number, y0: number, y1: number}[]}} frame - the diagram's
 *   extent, the pixels per plot unit, and boxes (plot units) that a label must not touch
 * @returns {{code: number, side: -1|1, x: number, y: number, box: {x0: number, x1: number, y0: number, y1: number}}[]}
 */
// export-unused-ok: the leaders' tests hold that no two labels, and no label and a set's name, overlap
export function placeLeaders(items, { lo, hi, px, obstacles = [] }) {
    const mid = (lo[0] + hi[0]) / 2;
    const placed = [...obstacles];
    const hits = (b) => placed.some((o) => b.x0 < o.x1 && o.x0 < b.x1 && b.y0 < o.y1 && o.y0 < b.y1);
    const out = [];
    const order = [...items].sort((p, q) => q.at[1] - p.at[1] || p.code - q.code);
    for (const item of order) {
        const side = item.at[0] >= mid ? 1 : -1;
        const w = (item.chars * LEADER_CHAR_PX) / px, h = (item.lines * LINE_PX + 4) / px;
        const x = side > 0 ? hi[0] + LEADER_OFFSET : lo[0] - LEADER_OFFSET;
        let box = null, y = item.at[1];
        for (let step = 0; step < 400 && !box; step++) {
            const dy = Math.ceil(step / 2) * (step % 2 ? 1 : -1) * (h / 2);
            const yy = item.at[1] + dy;
            const b = { x0: side > 0 ? x : x - w, x1: side > 0 ? x + w : x, y0: yy - h / 2, y1: yy + h / 2 };
            if (!hits(b)) { box = b; y = yy; }
        }
        if (!box) box = { x0: side > 0 ? x : x - w, x1: side > 0 ? x + w : x, y0: y - h / 2, y1: y + h / 2 };
        placed.push(box);
        out.push({ code: item.code, side, x, y, box });
    }
    return out;
}

/** The outline of an ellipse `{x, y, a, b, phi}` as a closed SVG path of points every 2 degrees. */
function ellipsePath(c) {
    const cos = Math.cos(c.phi), sin = Math.sin(c.phi);
    const pts = [];
    for (let d = 0; d < 360; d += 2) {
        const t = (d * Math.PI) / 180, u = c.a * Math.cos(t), v = c.b * Math.sin(t);
        pts.push(`${(c.x + u * cos - v * sin).toFixed(5)},${(c.y + u * sin + v * cos).toFixed(5)}`);
    }
    return `M${pts.join('L')}Z`;
}

function vennFigure(plot, theme, opts) {
    const k = plot.sets.length;
    const geo = VENN[k];
    if (!geo) throw new RangeError(`Venn draws 1 to ${VENN_MAX_SETS} sets, not ${k}`);
    const labels = opts.labels || 'both';
    const names = opts.names !== false;
    const proportional = opts.proportional === true;
    const wanted = proportional ? proportionalGeometry(plot) : null;
    // circles cannot draw these counts at all: the equal circles, with the reason, and the stored option stays on
    const cannot = wanted && wanted.layout.outcome === 'none' ? wanted.layout.reason : '';
    const fitted = wanted && !cannot ? wanted : null;
    const g = fitted || fixedGeometry(k, geo);
    const width = opts.width || DEFAULT_PX[0], height = opts.height || DEFAULT_PX[1];
    const statement = fitted ? fitStatement(fitted.layout, plot.sets) : null;
    const notDrawn = fitted ? fitted.layout.missing.map((code) => plot.regions.find((r) => codeOf(r.key) === code)).filter(Boolean) : [];
    const sentence = proportional && wanted ? (cannot ? F.cannot(cannot) : statement.text) : '';
    const lines = [];
    if (proportional && wanted) {
        // a † stands on every region drawn off scale that has a label; the sentence says what it is only when one is there
        const marked = !cannot && labels !== 'none' && statement.off.length > 0;
        const parts = [...(marked ? [F.markNote(F.mark)] : []), sentence];
        if (notDrawn.length) parts.push(F.notDrawn(notDrawn.map((r) => regionName(codeOf(r.key), plot.sets)).join('; '), notDrawn.reduce((a, r) => a + r.count, 0)));
        const room = Math.max(30, Math.floor((width - 32) / 6.4));
        let line = '';
        for (const sentenceText of parts.join(' ').split(/(?<=\.) /)) {
            if (line && line.length + 1 + sentenceText.length > room) { lines.push(line); line = sentenceText; } else line = line ? `${line} ${sentenceText}` : sentenceText;
        }
        if (line) lines.push(line);
    }
    const bottom = lines.length ? 16 + 17 * lines.length : 16;
    const pxPerUnit = Math.min((width - 32) / (g.xRange[1] - g.xRange[0]), (height - 16 - bottom) / (g.yRange[1] - g.yRange[0]));
    const x = [], y = [], texts = [], hover = [], region = [];
    const leaders = [];
    const mark = F.mark;
    for (const ri of plot.shown) {
        const r = plot.regions[ri];
        const code = codeOf(r.key);
        const { at, room, exists } = g.labelAt(code);
        x.push(at[0]); y.push(at[1]);
        const full = regionLabel(r, labels);
        const fit = fitted ? fitted.layout.regions[code - 1] : null;
        const off = !!(fit && fit.off && fit.exists);
        let shown = full;
        if (proportional && fitted) {
            if (!exists || !full) shown = '';
            else {
                const size = (t) => { const ls = t.split('<br>'); return [ls.reduce((m, l) => Math.max(m, l.length), 0), ls.length]; };
                const [chars, ls] = size(full);
                const countOnly = labels === 'both' || labels === 'countPercent' ? plain(r.count) : null;
                if (labelFits(room, chars, ls, pxPerUnit)) shown = full;
                else if (countOnly && labelFits(room, countOnly.length, 1, pxPerUnit)) shown = countOnly;
                else { shown = ''; leaders.push({ code, at, text: full, chars, lines: ls, off, ri }); }
            }
        }
        texts.push(shown && off ? `${shown.split('<br>')[0]}${mark}${shown.includes('<br>') ? `<br>${shown.split('<br>').slice(1).join('<br>')}` : ''}` : shown);
        let tip = regionHover(r, plot.sets, plot.universe);
        if (fit && !layoutIsExact(fitted)) {
            tip += `<br>${fit.exists ? (off ? F.drawnOfCells(percent(fit.area), percent(fit.counted)) : F.drawnOf(percent(fit.area))) : F.notDrawn(regionName(code, plot.sets), r.count)}`;
        }
        hover.push(tip);
        region.push(ri);
    }
    const colours = coloursOf(plot);
    const shapes = g.circles.map((c, s) => {
        const style = { fillcolor: colours[s], opacity: 0.3, line: { color: colours[s], width: 2 }, layer: 'below' };
        // an ellipse is a path of points every 2 degrees (Plotly's circle has no rotation)
        if (c.a !== undefined && c.a !== c.b) return { type: 'path', xref: 'x', yref: 'y', path: ellipsePath(c), ...style };
        return { type: 'circle', xref: 'x', yref: 'y', x0: c.x - c.r, x1: c.x + c.r, y0: c.y - c.r, y1: c.y + c.r, ...style };
    });
    // the label beside each circle: the letter, the name and the set's size; the two upper ones lean away from each other
    const obstacles = [];
    const annotations = names ? plot.sets.map((set, s) => {
        const { x: lx, y: ly, side } = g.letterAt(s);
        const full = setName(set);
        const cut = full.length > LABEL_CHARS ? `${full.slice(0, LABEL_CHARS - 1)}…` : full;
        const label = F.setSized(set.letter, plotlyText(cut), set.size);
        const w = (`${set.letter} · ${cut} (${plain(set.size)})`.length * NAME_CHAR_PX) / 1;
        const ax = lx + side * 0.15, wu = w / (pxPerUnit || 1), hu = NAME_PX / (pxPerUnit || 1);
        obstacles.push({ x0: side < 0 ? ax - wu : (side > 0 ? ax : ax - wu / 2), x1: side < 0 ? ax : (side > 0 ? ax + wu : ax + wu / 2), y0: ly - hu / 2, y1: ly + hu / 2 });
        return {
            x: ax, y: ly, xref: 'x', yref: 'y', text: label, showarrow: false, captureevents: true,
            xanchor: side < 0 ? 'right' : (side > 0 ? 'left' : 'center'), hovertext: F.setSized(set.letter, plotlyText(full), set.size),
            font: { size: 14, color: theme.textColor }
        };
    }) : [];
    let xRange = g.xRange;
    if (leaders.length) {
        const placed = placeLeaders(leaders, { lo: g.lo, hi: g.hi, px: pxPerUnit, obstacles });
        for (const p of placed) {
            const item = leaders.find((l) => l.code === p.code);
            xRange = [Math.min(xRange[0], p.box.x0 - 0.2), Math.max(xRange[1], p.box.x1 + 0.2)];
            annotations.push({
                x: item.at[0], y: item.at[1], xref: 'x', yref: 'y', axref: 'pixel', ayref: 'pixel', ax: (p.x - item.at[0]) * pxPerUnit, ay: -(p.y - item.at[1]) * pxPerUnit,
                showarrow: true, arrowhead: 4, arrowsize: 0.6, arrowwidth: 1, arrowcolor: theme.textColor, standoff: 0, startstandoff: 2,
                text: item.off ? `${item.text.split('<br>')[0]}${mark}${item.text.includes('<br>') ? `<br>${item.text.split('<br>').slice(1).join('<br>')}` : ''}` : item.text,
                xanchor: p.side > 0 ? 'left' : 'right', yanchor: 'middle', align: p.side > 0 ? 'left' : 'right', font: { size: 13, color: theme.textColor },
                hovertext: hover[region.indexOf(item.ri)]
            });
        }
    }
    annotations.push({
        x: 1, y: 0, xref: 'paper', yref: 'paper', xanchor: 'right', yanchor: 'bottom', showarrow: false,
        text: text.noSet(plot.inNone), font: { size: 12, color: theme.textColor }
    });
    if (lines.length) {
        annotations.push({
            x: 0, y: 0, xref: 'paper', yref: 'paper', xanchor: 'left', yanchor: 'top', yshift: -6, showarrow: false, align: 'left',
            text: lines.map(plotlyText).join('<br>'), font: { size: 12, color: theme.textColor }
        });
    }
    const fit = proportional && wanted ? {
        outcome: cannot ? 'none' : (fitted ? fitted.layout.outcome : 'exact'), reason: cannot, poor: !!(statement && statement.poor),
        diagError: fitted ? fitted.layout.diagError : 0, notDrawn: notDrawn.map((r) => codeOf(r.key)), sentence: lines.join(' ')
    } : null;
    return {
        // Plotly makes no text node for a trace drawn with no text and, redrawn in place with text, still makes none (labels None,
        // then Count, drew nothing): the trace of a figure with no text has a uid of its own, so the next figure is a new trace
        // (a figure with text keeps the uid the page gives every trace)
        data: [{ type: 'scatter', mode: 'text', name: 'regions', ...(texts.every((t) => t === '') ? { uid: 'venn-regions-bare' } : {}), x, y, text: texts, hovertext: hover, hoverinfo: 'text',
            customdata: region, textfont: { color: theme.textColor, size: 13 } }],
        layout: {
            ...themeLayout(theme), shapes, annotations, margin: { l: 16, r: 16, t: 16, b: bottom },
            // the plot size the labels were fitted for (a size that moved draws the Venn again)
            ...(proportional ? { meta: { drawnFor: [width, height] } } : {}),
            // the circles are drawn in these axes' coordinates, so they are pinned: a fixed range, no autorange, and no ticks of any kind
            // (an axis with `visible: false` still has Plotly compute a tick step on some redraws, which made a plot drawn twice differ
            // from one drawn once: tests/browser/test_render_drift.py)
            xaxis: { ...HIDDEN_AXIS, range: xRange },
            yaxis: { ...HIDDEN_AXIS, range: g.yRange, scaleanchor: 'x' }
        },
        config: CONFIG,
        ...(fit ? { fit } : {})
    };
}

const layoutIsExact = (fitted) => !!(fitted && fitted.layout.exact);

/** What pointing at a set's bar says: its cells and their share of the cells shown, and the cells it counts as out for want of a value. */
function setHover(set, universe) {
    const lines = [plotlyText(set.name), `${plain(set.size)} cells (${percent(universe > 0 ? set.size / universe : 0)})`];
    if (set.noValue > 0) lines.push(VOCABULARY.countSets.noValue(set.noValue));
    return lines.join('<br>');
}

/**
 * The range of the set-size axis, with room at the end of the longest bar for its number (beside the matrix the axis runs
 * leftwards, towards the set names): the number's own width on the axis the plot's width leaves, and never under 30%.
 */
function sizeRange(plot, log, narrow, width) {
    const top = plot.sets.reduce((a, s) => Math.max(a, s.size), 1);
    const names = plot.sets.reduce((a, s) => Math.max(a, setName(s).length), 0) * GLYPH_PX;
    const axisPx = Math.max((width - 64 - names) * (narrow ? 1 : 0.3), 1);
    const labelPx = plain(top).length * GLYPH_PX + 10;
    const share = Math.min(labelPx / axisPx, 0.6);      // of the axis, kept free past the longest bar
    const end = log ? Math.log10(top) + Math.max(0.35, (Math.log10(top) * share) / (1 - share)) : top * Math.max(1.3, 1 / (1 - share));
    return { autorange: false, range: narrow ? [0, end] : [end, 0] };
}

function upsetFigure(plot, theme, opts) {
    const k = plot.sets.length;
    if (k < 1 || k > UPSET_MAX_SETS) throw new RangeError(`UpSet draws 1 to ${UPSET_MAX_SETS} sets, not ${k}`);
    const width = opts.width || 720;
    const narrow = width < NARROW_PX;
    const labels = opts.labels || 'count';
    const m = plot.shown.length;
    const colored = plot.color !== null && plot.color !== undefined;
    const regions = plot.shown.map(ri => plot.regions[ri]);

    // one label per bar only when each bar's slot is wide enough to carry the longest label
    const barTexts = regions.map(r => regionLabel(r, labels === 'both' ? 'count' : labels));
    const longest = barTexts.reduce((a, t) => Math.max(a, t.length), 0);
    const plotWidth = width * (narrow ? 0.85 : 0.6);
    const roomy = m > 0 && plotWidth / m >= longest * GLYPH_PX + 4;
    const barLabels = roomy ? barTexts : barTexts.map(() => '');

    const cols = regions.map((_, i) => i);
    const hover = regions.map(r => regionHover(r, plot.sets, plot.universe));
    const colourValues = colored ? regions.map(r => (Number.isFinite(r.color) ? r.color : null)) : null;
    const missing = colored ? colourValues.map(v => v === null) : null;
    const bars = {
        type: 'bar', name: 'intersections', xaxis: 'x', yaxis: 'y', x: cols, y: regions.map(r => r.count),
        text: barLabels, textposition: 'outside', cliponaxis: false, hovertext: hover, hoverinfo: 'text', customdata: plot.shown,
        marker: colored
            ? { color: colourValues, ...scaleKeys(opts, 'marker', {}, finiteRange(colourValues)), showscale: true,
                colorbar: { title: { text: plotlyText(plot.color.label), side: 'right' }, ...(plot.color.kind === 'share' ? { exponentformat: 'none' } : {}) } }
            : { color: theme.noneColor }
    };
    const data = [bars];
    if (colored && missing.some(Boolean)) {
        data.push({
            type: 'bar', name: 'no value', xaxis: 'x', yaxis: 'y', x: cols, y: regions.map((r, i) => (missing[i] ? r.count : null)),
            hovertext: hover, hoverinfo: 'text', customdata: plot.shown, marker: { color: theme.notInTableColor }
        });
    }

    // the dot matrix: a grey dot per set a region is out of, a dark one per set it is in, a line across the dark ones
    const inX = [], inY = [], outX = [], outY = [], linkX = [], linkY = [];
    regions.forEach((r, col) => {
        let lo = Infinity, hi = -1;
        for (let s = 0; s < k; s++) {
            if (r.key[s]) { inX.push(col); inY.push(s); lo = Math.min(lo, s); hi = Math.max(hi, s); } else { outX.push(col); outY.push(s); }
        }
        if (hi > lo) linkX.push(col, col, null), linkY.push(lo, hi, null);
    });
    const rows = plot.sets.map((_, s) => s);
    const rowsAxis = narrow ? 'y3' : 'y2';
    data.push(
        { type: 'scatter', mode: 'markers', name: 'out', xaxis: 'x', yaxis: 'y2', x: outX, y: outY, hoverinfo: 'skip', marker: { size: 9, color: theme.gridColor } },
        { type: 'scatter', mode: 'lines', name: 'links', xaxis: 'x', yaxis: 'y2', x: linkX, y: linkY, hoverinfo: 'skip', line: { width: 3, color: theme.textColor } },
        { type: 'scatter', mode: 'markers', name: 'in', xaxis: 'x', yaxis: 'y2', x: inX, y: inY, hoverinfo: 'skip', marker: { size: 9, color: theme.textColor } },
        { type: 'bar', orientation: 'h', name: 'set sizes', xaxis: 'x2', yaxis: rowsAxis, x: plot.sets.map(s => s.size), y: rows,
            text: plot.sets.map(s => plain(s.size)), textposition: 'outside', cliponaxis: false, textfont: { color: theme.textColor },
            hovertext: plot.sets.map(s => setHover(s, plot.universe)), hoverinfo: 'text', marker: { color: coloursOf(plot), opacity: 0.85 } }
    );

    const tickText = plot.sets.map(s => plotlyText(setName(s)));
    const rowsPx = k * ROW_PX;
    const total = BARS_PX + GAP_PX + rowsPx + (narrow ? GAP_PX + rowsPx : 0);
    const frac = (px) => px / total;
    const matrixDomain = [narrow ? frac(rowsPx + GAP_PX) : 0, frac((narrow ? rowsPx + GAP_PX : 0) + rowsPx)];
    const barsDomain = [1 - frac(BARS_PX), 1];
    const rowsAxisBase = (domain) => ({ domain, tickvals: rows, ticktext: tickText, autorange: 'reversed', zeroline: false, showgrid: false, automargin: true, fixedrange: true });
    const countAxis = (title, values, extra) => ({
        title: { text: title }, type: opts.logCounts ? 'log' : 'linear', ...(opts.logCounts ? logTicks(values) : { rangemode: 'tozero' }),
        gridcolor: theme.gridColor, linecolor: theme.axisColor, zerolinecolor: theme.zeroLineColor, ...extra
    });
    const layout = {
        ...themeLayout(theme),
        height: total + 80, margin: { l: 16, r: colored ? 90 : 24, t: 24, b: 56 }, bargap: 0.25, barmode: 'overlay',
        xaxis: { domain: narrow ? [0, 1] : [0.38, 1], anchor: 'y2', visible: false, range: [-0.5, Math.max(m, 1) - 0.5], fixedrange: true },
        yaxis: { ...countAxis(text.cells, regions.map(r => r.count)), domain: barsDomain, anchor: 'x' },
        yaxis2: { ...rowsAxisBase(matrixDomain), anchor: narrow ? 'x' : 'x2' },
        xaxis2: {
            ...countAxis(text.setSize, [1, 2.2 * plot.sets.reduce((a, s) => Math.max(a, s.size), 1)]), domain: narrow ? [0, 1] : [0, 0.3], anchor: rowsAxis, ...sizeRange(plot, opts.logCounts, narrow, width)
        },
        annotations: []
    };
    if (narrow) layout.yaxis3 = { ...rowsAxisBase([0, frac(rowsPx)]), anchor: 'x2' };
    if (plot.hidden && plot.hidden.regions > 0) {
        layout.annotations.push({
            x: 1, y: 1, xref: 'paper', yref: 'paper', xanchor: 'right', yanchor: 'bottom', showarrow: false,
            text: text.hidden(plot.hidden), font: { size: 12, color: theme.textColor }
        });
    }
    return { data, layout, config: CONFIG };
}

/**
 * The figure of a SetPlot. `theme` is a palette of plot-theme.js (the plot's own colours, light or dark).
 * `options`: `labels` ('both' | 'count' | 'share' | 'none'; Venn defaults to both, UpSet to count), a Venn's `names` (false
 * leaves the set names off; default on) and `proportional` (true: areas follow the counts; default off), `logCounts`, `colorscale` and `colour`
 * (the colour map, Reverse and range of an UpSet's coloured bars: colour.js), and the
 * panel's `width` in pixels (UpSet thins its bar labels and moves the set sizes under the matrix when it is small).
 */
// export-unused-ok: C3's draw.js and the panel dispatch to it for the Venn and UpSet modes
export function buildFigure(plot, theme, options = {}) {
    return plot.mode === 'upset' ? upsetFigure(plot, theme, options) : vennFigure(plot, theme, options);
}
