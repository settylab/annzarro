/**
 * The Cell-Gene Plot's Cluster ▾, Values ▾ and Plot Options (0.8.0 step X5, pop-overs since WP-2; UX 3.1, 3.3, 3.4
 * and 7; CXG-6, CXG-10, CXG-12 to CXG-14, CXG-20 to CXG-26; requirements 5.3, the scanpy extras).
 *
 * TWO HALVES.
 * - What the options SAY to the drawing, pure, so Node tests hold it: `figureExtras(config, ctx)` turns the style fields
 *   into the fields of draw.js's model (color scale, dot sizes, titles, legends, printed values) and of
 *   draw-annotations.js's (brackets, strips, totals, dendrograms, labels); `barSettings(config)` is the color bars'
 *   Min, Max, Center and title, which the drawing and the clustering both read (operator decision 19); `clusterOf`
 *   is the clustering's settings with scanpy's defaults (OD 16).
 * - The menus (`OPTIONS_PART`), three buttons mounted by panels/cell-gene.js in the control grid's Layout group, each
 *   opening a pop-over (ui/popover.js; design note options-ux-080 section 5): Cluster ▾ (scopes, Sort groups, Linkage,
 *   Distance, the Ward note, the two Dendrograms), Values ▾ (map, Reverse, Min, Max, Center, Print values; in dots the
 *   largest dot as a share of its cell, the smallest dot in px, and Size min and max) and Plot Options (dots' outline and opacity, sections, labels, legends,
 *   totals, Export with Download CSV from the CSV's rows, utils/cell-gene-model.js `longRows`; UX 7, CXG-20). A
 *   pop-over never changes the size of the panel. Every change applies live as one undoable step of the panel
 *   (`ctx.set(patch, label)`). Before them, the `3D` toggle (UX 6b, WP-12): `view: '3d'`, disabled with its reason
 *   over the bar cap (`view3dGate`); in 3D, Plot Options' Export greys SVG ("3D exports as an image only").
 *
 * STYLE FIELDS (plan 1.6: additive, default when absent, never frozen): `colorScale`, `reverse`, `limits: [min, max]`, `center`,
 * `printValues`, `heightLimits: [min, max]` (the 3D bars' range), `dotScale` (10 to 1000: the % of its cell the largest dot fills, the slider to 200; absent, 100), `dotSmallest` (px),
 * `dotOpacity` (0.1 to 1; absent, 1), `dotSizes: [smallest, largest]` (px; written before the dots filled their cells, still read: a link that has it draws
 * those px until Largest dot is moved), `dotMin`, `dotMax` (% at the smallest and largest dot), `gap`
 * (0 to 3 cells), `sectionTitles`, `labels: {genes, groups}`, `titles: {plot, color, size}`, `legend: {colorBar,
 * sizeLegend, strips}`, `totals`, `sortGroups`, and `cluster.dendrograms: {genes, groups}` beside the frozen cluster
 * fields (a stored `true` or `false` reads as both). A field at its default is written as absent, so links stay short.
 *
 * COST. The menus repaint from the configuration and the drawing the panel last made; a repaint walks no gene, cell or
 * group. The CSV is built only when it is downloaded.
 */
import { orderSection, orderPush } from '../../ui/order-section.js';
import { SIGNED_SCALE, isSignedStatistic } from '../../utils/signed-colour.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { Config } from '../../config.js';
import { view3dFields } from '../plot-utilities/option-groups.js';
import { scaleOptionLabel, plotlyColorscale, DIVERGING_SCALES } from '../../utils/color-scales.js';
import { defaultLabelMaps, sourceName } from '../../utils/cell-grouping.js';
import { RESERVED } from '../../utils/level-id.js';
import { GAP_COLOUR } from '../../utils/plot-theme.js';
import { limit } from '../../utils/limits.js';
import { longCsv, isDistributionMode } from '../../utils/cell-gene-model.js';
import { paletteColours } from '../../utils/palettes.js';
import { boxCsv } from './draw-box.js';
import { SWARM_FIELDS, SWARM_WORDS, GENE_PALETTES, genesColoured, ticksOf, ownColours, legendOn } from './options-swarm.js';
import { groupingColours, drawnIndexes, levelsDrawn } from '../../utils/grouping-colours.js';
import { createPopover } from '../../ui/popover.js';
import { createMapSays, reverseText } from '../../ui/map-preview.js';
import { createMapPicker } from '../../ui/map-picker.js';
import { registerPanelFields, registerDisabled, drawnIn3d } from '../plot-utilities/options-schema.js';
import { mountPlotOptions } from '../plot-utilities/options-popover.js';
import { createRangeBoxes, drawnRange } from '../../ui/range-boxes.js';
import { createRangeSlider } from '../../ui/range-slider.js';
import { bindGesture, linearTrack, memoByValues } from '../plot-utilities/slider-gesture.js';
import { colorTrackScales, quantileScale } from '../../utils/slider-scales.js';
import { scaleStops, trackGradient } from '../../utils/color-scales.js';
import { drawnColourRange } from './draw.js';
import { mountCenterSlider, mountReferenceLine } from './value-sliders.js';
import { dendrogramBlocks } from './draw-annotations.js';
import { bars3dMax, checkBarCap } from '../../utils/bars-3d.js';

const W = VOCABULARY.cellGene;
const WO = VOCABULARY.cellGene.options;
const VO = VOCABULARY.order;
const W3 = VOCABULARY.cellGene.view3d;

const SCALES = Object.freeze((Config && Config.DEFAULTS && Config.DEFAULTS.COLOR_SCALES) || ['Viridis']);
const DEFAULT_SCALE = 'Reds';
const Z_DEFAULT_SCALE = SIGNED_SCALE;
const Z_SCALINGS = Object.freeze(['z_groups', 'z_pooled']);
/** A signed colour: a z Scale, or a statistic that is signed (z-score mean, mean difference vs. rest): RdBu around 0 unless a map is picked. */
const isSignedColour = (c) => Z_SCALINGS.includes(c.scale) || (!!c.color && isSignedStatistic(c.color.stat));
const DEFAULT_OUTLINE = Object.freeze({ color: '#000', width: 0.5 });
const OUTLINE_MAX = 3;
/** Color strips in Plot Options: one per factor (the default), the Group band of each group's own colour, or none. */
const COLOR_STRIPS = Object.freeze(['factors', 'group', 'none']);
/** Dot opacity: the slider's ends and step; 1 (the default) is opaque. */
const DOT_OPACITY = Object.freeze({ min: 0.1, max: 1, step: 0.05 });
/** The gap between sections, in columns (rows when swapped): none by default; a fraction of a column is fine (0 to GAP_MAX, 0.25 steps in Plot Options). */
const DEFAULT_GAP = 0;
const GAP_MAX = 3;
const GAP_STEP = 0.25;
const DOT_PX = Object.freeze({ min: 1, max: 40, smallest: 3, largest: 20 });
/** Largest dot, in % of its cell: the slider's ends and step; 100 (the default) fills the cell. */
const DOT_SCALE = Object.freeze({ min: 10, max: 200, typedMax: 1000, full: 100, step: 5 });
export const DEFAULT_CLUSTER = Object.freeze({ genes: 'off', groups: 'off', linkage: 'complete', distance: 'correlation',
    dendrograms: Object.freeze({ genes: true, groups: true }) });
export const GENE_SCOPES = Object.freeze(['off', 'sections']);
export const GROUP_SCOPES = Object.freeze(['off', 'all', 'first']);
export const LINKAGES = Object.freeze(['complete', 'average', 'ward']);
export const DISTANCES = Object.freeze(['correlation', 'euclidean']);

const isNumber = (v) => typeof v === 'number' && Number.isFinite(v);
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const text = (v) => (typeof v === 'string' ? v : '');
const pick = (v, list, dflt) => (list.includes(v) ? v : dflt);

// ================================================================================================ the options' values

/**
 * The clustering's settings: the stored ones, scanpy's defaults where absent (complete linkage, Pearson correlation,
 * OD 16), and Ward only with Euclidean distance (CXG-21).
 * @param {Object} config - the plot's configuration
 * Dendrograms are two switches, genes and groups (WP-2); a stored `true` or `false` (before 0.8.0) reads as both.
 * @returns {{genes: string, groups: string, linkage: string, distance: string, dendrograms: {genes: boolean, groups: boolean}}}
 */
function clusterOf(config) {
    const c = isObject(config && config.cluster) ? config.cluster : {};
    const d = c.dendrograms;
    const out = {
        genes: pick(c.genes, GENE_SCOPES, DEFAULT_CLUSTER.genes),
        groups: pick(c.groups, GROUP_SCOPES, DEFAULT_CLUSTER.groups),
        linkage: pick(c.linkage, LINKAGES, DEFAULT_CLUSTER.linkage),
        distance: pick(c.distance, DISTANCES, DEFAULT_CLUSTER.distance),
        dendrograms: isObject(d) ? { genes: d.genes !== false, groups: d.groups !== false } : { genes: d !== false, groups: d !== false }
    };
    if (out.linkage === 'ward') out.distance = 'euclidean';
    return out;
}

/** A [lo, hi] pair of numbers within [min, max], lo < hi, or null. */
function rangeOf(v, min, max) {
    if (!Array.isArray(v) || v.length !== 2 || !isNumber(v[0]) || !isNumber(v[1])) return null;
    const lo = Math.max(min, Math.min(max, v[0]));
    const hi = Math.max(min, Math.min(max, v[1]));
    return lo < hi ? [lo, hi] : null;
}

/** Size legend dots, spacing and orientation (design cellgene-box-legend-083 B.2); the first of each list is the default. */
const SIZE_COUNT = Object.freeze({ min: 2, max: 10 });
const SIZE_SPACINGS = Object.freeze(['value', 'area', 'round']);
const SIZE_ORIENTATIONS = Object.freeze(['vertical', 'horizontal']);
/** Why the size legend's dots cannot be set now: not drawn in 3D, or the size legend is off; '' when they can. */
const sizeDotsOff = (c, env) => (drawnIn3d(c, env) ? WO.notIn3d
    : c && c.legend && c.legend.sizeLegend === false ? VOCABULARY.plotOptionsWhy.noSizeLegend : '');

/** The most dots an automatic size legend draws (draw.js REFERENCE_DOTS): Size legend dots' placeholder before a draw. */
const REFERENCE_DOTS_AUTO = 5;

/** The style fields as the drawing reads them, defaults filled in. */
function styleOf(config) {
    const c = config || {};
    const legend = isObject(c.legend) ? c.legend : {};
    const labels = isObject(c.labels) ? c.labels : {};
    const titles = isObject(c.titles) ? c.titles : {};
    const gap = isNumber(c.gap) ? Math.round(Math.max(0, Math.min(GAP_MAX, c.gap)) * 100) / 100 : DEFAULT_GAP;
    // A stored map is the user's pick and is kept; with none stored the default follows the scaling (Reds, RdBu under a z-score)
    const picked = SCALES.includes(c.colorScale);
    const zScored = isSignedColour(c);
    const colorScale = picked ? c.colorScale : zScored ? Z_DEFAULT_SCALE : DEFAULT_SCALE;
    const center = isNumber(c.center) && DIVERGING_SCALES.has(colorScale) ? c.center : !picked && !isNumber(c.center) && zScored ? 0 : null;
    const o = isObject(c.outline) ? c.outline : {};
    return {
        colorScale, gap, center, picked,
        reverse: c.reverse === true,
        outline: {
            color: typeof o.color === 'string' && /^#[0-9a-f]{3,8}$/i.test(o.color) ? o.color : DEFAULT_OUTLINE.color,
            width: isNumber(o.width) ? Math.max(0, Math.min(OUTLINE_MAX, o.width)) : DEFAULT_OUTLINE.width
        },
        printValues: c.printValues === true,
        dotOpacity: isNumber(c.dotOpacity) ? Math.max(DOT_OPACITY.min, Math.min(DOT_OPACITY.max, c.dotOpacity)) : DOT_OPACITY.max,
        dotSizes: rangeOf(c.dotSizes, DOT_PX.min, DOT_PX.max),
        dotScale: isNumber(c.dotScale) ? Math.max(DOT_SCALE.min, Math.min(DOT_SCALE.typedMax, c.dotScale)) : null,
        dotSmallest: isNumber(c.dotSmallest) ? Math.max(DOT_PX.min, Math.min(DOT_PX.max, c.dotSmallest)) : null,
        legendDotMin: isNumber(c.legendDotMin) ? Math.max(DOT_PX.min, Math.min(DOT_PX.max, c.legendDotMin)) : null,
        dotMin: isNumber(c.dotMin) ? c.dotMin : null,
        dotMax: isNumber(c.dotMax) ? c.dotMax : null,
        sectionTitles: c.sectionTitles !== false,
        labels: { genes: labels.genes !== false, groups: labels.groups !== false },
        titles: { plot: text(titles.plot), color: text(titles.color), size: text(titles.size), value: text(titles.value) },
        legend: { colorBar: legend.colorBar !== false, sizeLegend: legend.sizeLegend !== false, strips: legend.strips !== false, groups: legend.groups !== false },
        // the size legend's dots (design cellgene-box-legend-083 B.2): a count 2 to 10 (null: automatic), the spacing, the orientation
        sizeDots: {
            // held to 2 to 10 and rounded, as the Plot Options box reads it (options-schema.js clean); not a number: automatic
            count: isNumber(legend.sizeCount) ? Math.max(SIZE_COUNT.min, Math.min(SIZE_COUNT.max, Math.round(legend.sizeCount))) : null,
            spacing: SIZE_SPACINGS.includes(legend.sizeSpacing) ? legend.sizeSpacing : SIZE_SPACINGS[0],
            orientation: SIZE_ORIENTATIONS.includes(legend.sizeOrientation) ? legend.sizeOrientation : SIZE_ORIENTATIONS[0]
        },
        totals: c.totals === true,
        // the colour strips (operator, 2026-11-24): one per factor (the default), the Group band alone, or none; an older
        // link's `groupBand: false` was the band off, which the default now is
        colorStrips: COLOR_STRIPS.includes(c.colorStrips) ? c.colorStrips : COLOR_STRIPS[0],
        sortGroups: c.sortGroups === true
    };
}

/**
 * The color bars' settings the options give: Min and Max (`limits`), a Center for a diverging scale, the color bar's
 * title. The panel passes them to colourBars for the drawing and the clustering alike (operator decision 19).
 * @param {Object} config
 * @returns {{min?: number, max?: number, center?: number, title?: string}}
 */
export function barSettings(config) {
    const s = styleOf(config);
    const limits = Array.isArray(config && config.limits) ? config.limits : [];
    const out = {};
    if (isNumber(limits[0])) out.min = limits[0];
    if (isNumber(limits[1])) out.max = limits[1];
    if (s.center !== null) out.center = s.center;
    if (s.titles.color) out.title = s.titles.color;
    return out;
}

/**
 * The help lines under the scaling (UX 3.3): what every scaling skips, and under z-score against all grouped cells
 * that a one-row section is z-scored across its own groups (it has no pooled moments of its own; accepted ruling).
 * @param {Object} config
 * @returns {string[]}
 */
function scalingNotes(config) {
    const scale = config && config.scale;
    if (!scale || scale === 'none') return [];
    return scale === 'z_pooled' ? [WO.scalingNote, WO.pooledNote] : [WO.scalingNote];
}

// ================================================================================================ Plot Options' fields

const dotsMode = (config) => !config || config.mode === 'dots';
const boxMode = (config) => !!config && isDistributionMode(config.mode), shapeMode = (config) => boxMode(config) && config.mode !== 'swarm';
const violinMode = (config) => !!config && config.mode === 'violin';
const WB = VOCABULARY.cellGene.box.options;
const WV = WB.values;
const WCells = VOCABULARY.cellGene.box.cells;
/** The box color's default: the first color of the default categorical palette (utils/palettes.js). */
const DEFAULT_BOX_COLOR = paletteColours('default', 1)[0];

/**
 * The Cell-Gene Plot's own fields of the shared Plot Options (WP-5a, plot-utilities/options-schema.js), at the keys
 * they always had: the dots' outline, the sections' gap and titles, the gene and group labels (in Axes), the legends'
 * switches and titles (in Legend), the totals (Annotations). The plot title is the common Text section's (`titles.plot`).
 */
const PLOT_OPTION_FIELDS = Object.freeze([...SWARM_FIELDS,
    { id: 'outlineColor', section: 'panel:dots', type: 'color', path: 'outline.color', label: WO.outlineColor, dflt: DEFAULT_OUTLINE.color, when: dotsMode },
    { id: 'outlineWidth', section: 'panel:dots', type: 'number', path: 'outline.width', label: WO.outlineWidth, dflt: DEFAULT_OUTLINE.width,
        min: 0, max: OUTLINE_MAX, step: 0.25, when: dotsMode },
    { id: 'dotOpacity', section: 'panel:dots', type: 'range', path: 'dotOpacity', label: WO.dotOpacity, dflt: DOT_OPACITY.max,
        min: DOT_OPACITY.min, max: DOT_OPACITY.max, step: DOT_OPACITY.step, when: dotsMode },
    // the largest dot as a share of its cell, the smallest in px. Largest dot unset: the dot fills its cell, the slider
    // stands at 100 and the empty box says what is drawn (placeholder): 100, or a link from before's largest dot in px,
    // which it keeps (`dotSizes`) until Largest dot is moved (panels/cell-gene.js commit)
    { id: 'dotScale', section: 'panel:dots', type: 'range', path: 'dotScale', label: WO.largestDotOfCell, dflt: null,
        // the slider to 200 % (dots larger than their cell overlap their neighbours), a typed share to 1000 % (operator,
        // 2026-11-25); the help says where typing stops
        min: DOT_SCALE.min, max: DOT_SCALE.max, typedMax: DOT_SCALE.typedMax, step: DOT_SCALE.step, when: dotsMode, stepFrom: DOT_SCALE.full,
        help: WO.largestDotHelp(DOT_SCALE.max, DOT_SCALE.typedMax),
        placeholder: (c) => { const s = styleOf(c); return s.dotSizes && s.dotScale === null ? WO.largestPx(s.dotSizes[1]) : DOT_SCALE.full; } },
    { id: 'dotSmallest', section: 'panel:dots', type: 'range', path: 'dotSmallest', label: WO.smallestDotPx, dflt: DOT_PX.smallest,
        min: DOT_PX.min, max: DOT_PX.max, step: 1, when: dotsMode },
    // Box and Violin (design A.6): the Boxes section, and Value axis title and Group legend in Axes and Legend
    { id: 'boxWhiskers', section: 'panel:box', type: 'select', path: 'box.whiskers', label: WB.whiskers, dflt: 'tukey', when: shapeMode,
        choices: ['tukey', 'range'].map((v) => [v, WB.whiskersChoice[v]]) },
    { id: 'boxPoints', section: 'panel:box', type: 'select', path: 'box.points', label: WB.points, dflt: 'outliers', when: shapeMode,
        choices: ['outliers', 'all', 'none'].map((v) => [v, WB.pointsChoice[v]]),
        // single cells are not loaded: the outliers the box kept are all there is to draw
        choiceOff: (config, env) => (config && config.boxes === 'gene_cells' ? { all: WB.why.allValuesCells }
            : env && env.serverBoxes ? { all: WB.why.valuesNotLoaded } : {}) },
    { id: 'boxWidth', section: 'panel:box', type: 'range', path: 'box.width', label: WB.width, dflt: 0.7, min: 0.1, max: 1, step: 0.05, when: boxMode },
    { id: 'boxOpacity', section: 'panel:box', type: 'range', path: 'box.opacity', label: WB.opacity, dflt: 0.5, min: 0, max: 1, step: 0.05, when: shapeMode },
    { id: 'boxColor', section: 'panel:box', type: 'color', path: 'box.color', label: WB.color, dflt: DEFAULT_BOX_COLOR, when: boxMode },
    { id: 'boxMean', section: 'panel:box', type: 'check', path: 'box.mean', label: WB.mean, dflt: false, when: boxMode },
    { id: 'boxInner', section: 'panel:box', type: 'check', path: 'box.inner', label: WB.inner, dflt: true, when: violinMode },
    { id: 'valueTitle', section: 'axes', type: 'text', path: 'titles.value', label: WB.valueTitle, dflt: '', copy: false, when: boxMode },
    { id: 'groupLegend', section: 'legend', type: 'check', path: 'legend.groups', label: WB.groupLegend, dflt: { 'cell-gene': (c) => c.boxes === 'group_cells' || c.boxes === 'group_genes' }, when: boxMode },
    { id: 'gap', section: 'panel:sections', type: 'number', path: 'gap', label: `${WO.gap} (${WO.gapUnit})`, dflt: DEFAULT_GAP, min: 0, max: GAP_MAX, step: GAP_STEP, help: WO.gapHelp },
    { id: 'sectionTitles', section: 'panel:sections', type: 'check', path: 'sectionTitles', label: WO.sectionTitles, dflt: true },
    { id: 'geneLabels', section: 'axes', type: 'check', path: 'labels.genes', label: WO.geneLabels, dflt: true },
    { id: 'groupLabels', section: 'axes', type: 'check', path: 'labels.groups', label: WO.groupLabels, dflt: true },
    // the 3D section: the same nine fields in the Count Plot (plot-utilities/option-groups.js); utils/scene-3d.js reads the labels' options,
    // sections.js cleans them, the panel stores Side Fixed's edges from the camera
    ...view3dFields(),
    { id: 'colorBar', section: 'legend', type: 'check', path: 'legend.colorBar', label: WO.colorBar, dflt: true },
    { id: 'sizeLegend', section: 'legend', type: 'check', path: 'legend.sizeLegend', label: WO.sizeLegend, dflt: true, when: dotsMode,
        disabled: (c, env) => (drawnIn3d(c, env) ? WO.notIn3d : '') },
    { id: 'strips', section: 'legend', type: 'check', path: 'legend.strips', label: WO.strips, dflt: true },
    { id: 'colorTitle', section: 'legend', type: 'text', path: 'titles.color', label: WO.colorTitle, dflt: '', copy: false },
    { id: 'legendDotMin', section: 'legend', type: 'number', path: 'legendDotMin', label: WO.legendDotMin, dflt: 4, min: DOT_PX.min, max: DOT_PX.max, step: 1, when: dotsMode, help: WO.legendDotMinHelp,
        // the 3D drawing has bars and a colour bar only: no size legend for the setting to act on
        disabled: (c, env) => (drawnIn3d(c, env) ? WO.notIn3d : '') },
    // the size legend's dots (design cellgene-box-legend-083 B.2): how many, how they are spaced, in a column or a row
    { id: 'sizeCount', section: 'legend', type: 'number', path: 'legend.sizeCount', label: WO.sizeCount, dflt: null,
        min: SIZE_COUNT.min, max: SIZE_COUNT.max, step: 1, when: dotsMode, help: WO.sizeCountHelp,
        // empty is automatic: the box shows the number drawn now (the panel's facts), and its arrows step from it
        placeholder: (c, env) => (env && Number.isInteger(env.sizeDots) ? env.sizeDots : REFERENCE_DOTS_AUTO), stepFrom: true,
        disabled: sizeDotsOff },
    { id: 'sizeSpacing', section: 'legend', type: 'select', path: 'legend.sizeSpacing', label: WO.sizeSpacing, dflt: SIZE_SPACINGS[0],
        choices: SIZE_SPACINGS.map((v) => [v, WO.sizeSpacingChoice[v]]), when: dotsMode, help: WO.sizeSpacingHelp,
        disabled: sizeDotsOff },
    { id: 'sizeOrientation', section: 'legend', type: 'select', path: 'legend.sizeOrientation', label: WO.sizeOrientation, dflt: SIZE_ORIENTATIONS[0],
        choices: SIZE_ORIENTATIONS.map((v) => [v, WO.sizeOrientationChoice[v]]), when: dotsMode,
        disabled: sizeDotsOff },
    { id: 'sizeTitle', section: 'legend', type: 'text', path: 'titles.size', label: WO.sizeTitle, dflt: '', copy: false, when: dotsMode,
        disabled: (c, env) => (drawnIn3d(c, env) ? WO.notIn3d : '') },
    { id: 'totals', section: 'panel:annotations', type: 'check', path: 'totals', label: WO.totals, dflt: false },
    { id: 'colorStrips', section: 'panel:annotations', type: 'select', path: 'colorStrips', label: WO.colorStrips, dflt: COLOR_STRIPS[0],
        choices: COLOR_STRIPS.map((v) => [v, WO.colorStripsChoice[v]]) }
]);
registerPanelFields('cell-gene', PLOT_OPTION_FIELDS);

// ---------------------------------------------------------------- the controls a plot cannot act on say why (VOCABULARY.plotOptionsWhy)

/** What the 3D bars do not draw (the strip says so): the legend column's layout, the sections' titles, strips, totals; in dots, the dots. */
const NOT_IN_3D = new Set(['legendSpace', 'legendColumns', 'legendMax', 'sectionTitles', 'strips', 'totals', 'colorStrips',
    'outlineColor', 'outlineWidth', 'dotOpacity', 'dotScale', 'dotSmallest', 'sizeLegend', 'sizeTitle', 'legendDotMin',
    'sizeCount', 'sizeSpacing', 'sizeOrientation']);

/** The size legend's own controls: with the Size legend off there is nothing for them to act on. */
const SIZE_LEGEND_OWN = new Set(['sizeTitle', 'legendDotMin', 'sizeCount', 'sizeSpacing', 'sizeOrientation']);

/** The strip legend's own controls: with Color strips none, or the Strip legend off, there is no strip legend to lay out or to switch. */
const STRIP_LEGEND = new Set(['legendColumns', 'legendMax']);

/** What Box and Violin do not draw: the color bar, strips, totals and their titles (first version). */
const NOT_IN_BOX = new Set(['colorBar', 'colorTitle', 'strips', 'colorStrips', 'totals']);
const BOX_LEGEND_LAYOUT = new Set(['legendSpace', 'legendColumns', 'legendMax']);

registerDisabled('cell-gene', (field, c, env) => {
    if (boxMode(c)) {
        const why = WB.why;
        const arrangement = c.boxes || 'gene_groups';
        if (NOT_IN_BOX.has(field.id)) return why.notDrawn;
        if (field.id === 'geneLabels' && ticksOf(c) === 'groups') return why.axis.genes;
        if (field.id === 'groupLabels' && ticksOf(c) === 'genes') return arrangement === 'gene_cells' ? why.axis.cells : why.axis.groups;
        if (field.id === 'boxColor' && ownColours(c)) return why.eachColor;
        if (field.id === 'boxPoints' && c.mode === 'violin') return why.violinPoints;
        if (field.id === 'groupLegend' && arrangement !== 'group_genes' && arrangement !== 'group_cells') return why.oneColor;
        if (BOX_LEGEND_LAYOUT.has(field.id) && !legendOn(c)) return why.groupLegendOff;
    }
    if (drawnIn3d(c, env) && NOT_IN_3D.has(field.id)) return VOCABULARY.plotOptionsWhy.notIn3d;
    // in dots the footprint's area is Size
    if (field.id === 'footprint3d' && c.mode === 'dots') return VOCABULARY.view3d.options.footprintInDots;
    const noStrips = c.colorStrips === 'none';
    // Columns lays out the size legend's dots as well (dots mode), so it acts while either legend is drawn
    const sizeDrawn = c.mode === 'dots' && !(c.legend && c.legend.sizeLegend === false);
    if ((noStrips && field.id === 'strips') || ((noStrips || (c.legend && c.legend.strips === false)) && STRIP_LEGEND.has(field.id) && !(field.id === 'legendColumns' && sizeDrawn))) return VOCABULARY.plotOptionsWhy.noStripLegend;
    // a part of the legend column switched off leaves its own settings nothing to act on (Bare switches the whole column off)
    const L = (c.legend && typeof c.legend === 'object') ? c.legend : {};
    const barOff = L.colorBar === false;
    const sizeOff = L.sizeLegend === false || c.mode !== 'dots';
    const stripsOff = L.strips === false || c.colorStrips === 'none';
    if (field.id === 'colorTitle' && barOff) return VOCABULARY.plotOptionsWhy.noColorBar;
    if (SIZE_LEGEND_OWN.has(field.id) && L.sizeLegend === false) return VOCABULARY.plotOptionsWhy.noSizeLegend;
    if (field.id === 'legendSpace' && barOff && sizeOff && stripsOff) return VOCABULARY.plotOptionsWhy.noLegend;
    return '';
});

// ================================================================================================ strips and trees

/**
 * One strip per factor of the cell axis (CXG-14): each drawn group's level, colored as the factor colors its levels
 * (utils/grouping-colours.js: the column's own colors, a palette, an override), and the legend of the strip, the factor's
 * levels in level order. The collected small group takes the gap color and no level.
 * @param {Object} reply - the cell axis's reply
 * @param {Object} recipe - the grouping recipe the reply is of
 * @param {Int32Array} groupOrder - the reply's group at each drawn position
 * @param {(source: Object) => (string|undefined)} titleOf
 * @param {Map<string, string>[]} [colors] - each factor's colors as the recipe has them now (group-sources.js `coloursOf`);
 *   left out, the recipe's own
 * @param {{colours: string[], names: string[]}|null} [groups] - each group of the reply: its colour (coloursOf `groups`,
 *   a group's own colour first, decision 38) and its name as shown, for the Group band
 * @param {string} [shown] - Color strips: 'factors' (one strip per factor), 'group' (the Group band alone) or 'none'
 * @returns {{title: string, colours: string[], levels: string[], legend: {label: string, colour: string}[]}[]}
 */
function groupStrips(reply, recipe, groupOrder, titleOf, colors, groups = null, shown = COLOR_STRIPS[0]) {
    const parts = recipe && Array.isArray(recipe.partitionings) ? recipe.partitionings : [];
    if (shown === 'none') return [];
    if (!reply || !Array.isArray(reply.groups) || !Array.isArray(reply.partitionings) || reply.partitionings.length !== parts.length) return [];
    if (shown === 'group') {
        if (!groups || !Array.isArray(groups.colours)) return [];
        const nameOf = (g) => (groups.names && groups.names[g]) || '';
        const colourOf = (g) => groups.colours[g] || GAP_COLOUR;
        return [{ title: WO.groupBand, colours: Array.from(groupOrder, colourOf), levels: Array.from(groupOrder, nameOf),
            legend: drawnIndexes(reply.groups.length, groupOrder).map((g) => ({ label: nameOf(g), colour: colourOf(g) })) }];
    }
    const maps = defaultLabelMaps(recipe, reply, titleOf);
    const factors = colors || groupingColours(recipe, reply).factors;
    return parts.map((p, i) => {
        const info = reply.partitionings[i] || {};
        const levels = Array.isArray(info.levels) ? info.levels : [];
        const label = (id) => (p.labels && p.labels[id]) || maps[i].get(id) || id;
        const colour = (id) => (factors[i] && factors[i].get(id)) || GAP_COLOUR;
        const colours = [];
        const names = [];
        for (const g of groupOrder) {
            const key = reply.groups[g] ? reply.groups[g].key : null;
            if (!key || (key.length === 1 && key[0] === RESERVED.small) || key[i] === undefined) {
                colours.push(GAP_COLOUR);
                names.push('');
            } else {
                colours.push(colour(key[i]));
                names.push(label(key[i]));
            }
        }
        return { title: sourceName(p.source, titleOf), colours, levels: names, legend: levelsDrawn(reply, groupOrder, i, levels).map((id) => ({ label: label(id), colour: colour(id) })) };
    });
}

/** The dendrograms of the clustered blocks, each when its Dendrograms switch is on (CXG-24, WP-2). */
function dendrogramsOf(cluster, order) {
    if (!order) return {};
    const out = {};
    if (cluster.dendrograms.genes && cluster.genes !== 'off' && order.rowBlocks && order.rowBlocks.length) out.genes = dendrogramBlocks(order.rowBlocks, order.rows);
    if (cluster.dendrograms.groups && cluster.groups !== 'off' && order.groupBlocks && order.groupBlocks.length) out.groups = dendrogramBlocks(order.groupBlocks, order.groups);
    return out;
}

/**
 * What the options add to the drawing model of draw.js and draw-annotations.js, and what the panel orders by.
 * @param {Object} config - the plot's configuration
 * @param {{reply?: Object, recipe?: Object, order?: Object, titleOf?: Function, colors?: Map[]}} [ctx] - the cell axis's reply
 *   and its recipe, each factor's colors, cell-gene-order.js's answer for the matrix, and the title of a panel behind a source; without them no
 *   strip and no tree
 * @returns {{color: Object, size: Object, legend: Object, plotTitle: (string|undefined), annotations: Object,
 *   gap: number, sortBySize: boolean, cluster: Object}}
 */
export function figureExtras(config, { reply, recipe, order, titleOf, colors, groups } = {}) {
    const s = styleOf(config);
    const cluster = clusterOf(config);
    const color = { colorscale: plotlyColorscale(s.colorScale) };
    if (s.reverse) color.reversescale = true;
    if (config && config.mode === 'heatmap' && s.printValues) color.printValues = true;
    const size = {};
    // the largest dot fills a share of its cell (draw.js), unless a link from before gives it in px and Largest dot
    // was not moved since
    if (s.dotSizes) [size.smallest, size.largest] = s.dotSizes;
    if (s.dotScale !== null) { delete size.largest; size.scale = s.dotScale / 100; }
    if (s.dotSmallest !== null) size.smallest = s.dotSmallest;
    if (s.legendDotMin !== null) size.legendMin = s.legendDotMin;
    // only what differs from the default reaches the drawing, so an unset legend draws exactly as before
    if (s.sizeDots.count !== null) size.legendCount = s.sizeDots.count;
    if (s.sizeDots.spacing !== SIZE_SPACINGS[0]) size.legendSpacing = s.sizeDots.spacing;
    if (s.sizeDots.orientation !== SIZE_ORIENTATIONS[0]) size.legendOrientation = s.sizeDots.orientation;
    if (s.dotMin !== null) size.dotMin = s.dotMin;
    if (s.dotMax !== null) size.dotMax = s.dotMax;
    if (s.titles.size) size.title = s.titles.size;
    // the 3D bars' height range (`heightLimits`): the heights are drawn between the two (draw.js figure3d)
    const height = {};
    const hl = Array.isArray(config && config.heightLimits) ? config.heightLimits : [];
    if (isNumber(hl[0])) height.min = hl[0];
    if (isNumber(hl[1])) height.max = hl[1];
    const outline = s.outline.width > 0 ? { color: s.outline.color, width: s.outline.width } : null;
    return {
        color, size, height, outline, dotOpacity: s.dotOpacity, legend: s.legend, plotTitle: s.titles.plot || undefined, gap: s.gap, sortBySize: s.sortGroups, cluster,
        // the 3D labels' options, as stored (sections.js cleans them; draw.js labelOptions3d reads them)
        labels3d: isObject(config && config.labels3d) ? config.labels3d : undefined,
        annotations: {
            brackets: { titles: s.sectionTitles },
            totals: s.totals,
            labels: s.labels,
            strips: order ? groupStrips(reply, recipe, order.groups, titleOf, colors, groups, s.colorStrips) : [],
            dendrograms: dendrogramsOf(cluster, order)
        }
    };
}

// ================================================================================================ 3D

/**
 * Whether the matrix may be drawn in 3D (UX 6b): one bar per row and group, at most the cap. Refused with the matrix's
 * words ("Use fewer genes or groups.").
 * @param {{rows: number, groups: number, max?: number}} shape
 * @returns {{ok: boolean, count: number, max: number, text: string}}
 */
export function view3dGate({ rows, groups, max = bars3dMax() }) {
    return checkBarCap(rows * groups, { max, hint: 'matrix' });
}

// ================================================================================================ the table

/**
 * The drawing as the CSV's table (CXG-20): one column for Color as computed, one as displayed when a scaling is on, one
 * for Size in dots; a one-row section with a quantity of its own gets its own column, named with the section, filled
 * on its row only. In 3D a Height of its own gets a column, after the rest (UX 6b); "Same as Color" is the Color column.
 * Rows and groups in the drawn order.
 * @param {Object} model - the drawing model the panel last drew (draw.js)
 * @returns {Parameters<typeof import('../../utils/cell-gene-model.js').longRows>[0]}
 */
// export-unused-ok: X6 compares the CSV of a link with the oracle
export function tableOf(model) {
    const G = model.groups.length;
    const R = model.rows.length;
    const columns = [];
    const add = (which, spec, valuesOf, scaling) => {
        const main = { stat: spec.stat, layer: spec.layer, detectAbove: spec.detectAbove, scaling, values: new Float64Array(R * G).fill(NaN) };
        const own = new Map();
        model.rows.forEach((row, r) => {
            const mine = row.own && row.own[which];
            let column = main;
            if (mine && mine.id !== spec.id) {
                if (!own.has(mine.id)) own.set(mine.id, { label: mine.label, section: row.section.title, scaling, values: new Float64Array(R * G).fill(NaN) });
                column = own.get(mine.id);
            }
            const from = valuesOf();
            for (let g = 0; g < G; g++) column.values[r * G + g] = from[r * G + g];
        });
        if (which === 'color' && spec.noExpressing && scaling === 'none') main.noExpressing = spec.noExpressing;
        return [main, ...own.values()];
    };
    const color = model.color;
    columns.push(...add('color', color, () => color.raw || color.values, 'none'));
    if (color.scaling && color.scaling !== 'none') columns.push(...add('color', color, () => color.values, color.scaling));
    if (model.mode === 'dots' && model.size && model.size.values) columns.push(...add('size', model.size, () => model.size.values, 'none'));
    const h = model.view === '3d' ? model.height : null;
    // the header leads with "Height" where a section's own column leads with its section: "Height · Sum · counts · not scaled"
    if (h && !h.same) columns.push({ section: W3.height, stat: h.stat, layer: h.layer, detectAbove: h.detectAbove, scaling: 'none', values: h.values });
    return {
        groups: model.groups.map((g) => ({ label: g.label, n: g.n })),
        rows: model.rows.map((row) => {
            const out = { section: row.section ? row.section.title : '', label: row.label };
            // a one-row section's gene step per channel (decision 40); the column header is the cell step
            const combined = row.own ? Object.fromEntries(['color', 'size'].filter((w) => row.own[w] && row.own[w].how).map((w) => [w, row.own[w].how])) : {};
            if (Object.keys(combined).length) out.combined = combined;
            return out;
        }),
        columns
    };
}

// ================================================================================================ the menus

/** The clustering's sentences for the drawing (CXG-24, CXG-25): rows and groups left out, blocks too large. */
function clusterNotes(drawn) {
    if (!drawn || !drawn.order) return [];
    const { order, model } = drawn;
    const out = [];
    for (const block of order.rowBlocks || []) {
        if (block.state !== 'too_many') continue;
        const row = model.rows[block.start];
        out.push(WO.tooMany(row && row.section ? row.section.title : '', block.count, limit('dendrogram_rows')));
    }
    if (order.rowsLeftOut) out.push(WO.leftOut(order.rowsLeftOut, 'row'));
    if (order.groupsLeftOut) out.push(WO.leftOut(order.groupsLeftOut, VOCABULARY.word.group));
    return out;
}


/** A file name from the plot's title. */
const fileName = (title) => `${String(title || 'cell-gene').replace(/[^\w.-]+/g, '_') || 'cell-gene'}.csv`;

/** The fields Values ▾'s Reset clears: the map, its direction and range, and the dots' sizes. */
const COLOR_FIELDS = Object.freeze(['colorScale', 'reverse', 'limits', 'center', 'printValues', 'dotMin', 'dotMax', 'heightLimits', 'valueScale', 'valueRef', 'valueRefOff', 'printMedians']);

/**
 * Mount the menus: three buttons in `slot`, each opening a pop-over (ui/popover.js) that is filled with the same
 * controls on every open and repainted from the configuration on every change.
 * @param {HTMLElement} slot - the control grid's Layout slot
 * @param {{panelId: string, D: Object, config: () => Object, set: (patch: Object, label: string) => void, undo: () => boolean,
 *   drawn: () => ({model: Object, order: Object}|null), recipe: () => (Object|null), titleOf: Function, title: () => string,
 *   shape?: () => ({rows: number, groups: number}|null), exportImage?: (format: string) => void}} ctx - `recipe` is the
 *   grouping recipe the cell axis's groups are of; `shape` the matrix's rows and groups (the 3D cap); `exportImage`
 *   saves the plot as an image
 * @returns {{update: () => void, destroy: () => void}}
 */
function mount(slot, ctx) {
    const { el } = ctx.D;
    const id = ctx.panelId;
    let wardAfter = null;          // the configuration Ward's switch made, while its sentence and Undo show

    const config = () => ctx.config();
    const setCluster = (patch, label) => ctx.set({ cluster: { ...clusterOf(config()), ...patch } }, label);

    const controls = {};
    // the pop-over body standard (popover.css): a field is its label left and its control right, a check is a plain checkbox
    const field = (label, control) => el('label', { class: 'az-pop-field az-pop-field--select' },
        el('span', { class: 'az-pop-field__label', text: label }), el('span', { class: 'az-pop-field__control' }, control));
    const check = (name, label, onChange) => {
        controls[name] = el('input', { type: 'checkbox', class: 'form-check-input', data: { option: name }, on: { change: (e) => onChange(e.target.checked) } });
        controls[`${name}Text`] = el('span', { text: ` ${label}` });
        return el('div', { class: 'az-pop-field az-pop-field--check' }, el('label', { class: 'cgene-opt az-pop-check' }, controls[name], controls[`${name}Text`]));
    };
    const select = (name, label, entries, onChange) => {
        const s = el('select', { class: 'form-select form-select-sm', data: { option: name }, aria: { label }, on: { change: () => onChange(s.value) } },
            entries.map(([v, t]) => el('option', { value: v, text: t })));
        controls[name] = s;
        return field(label, s);
    };
    const section = (heading, ...children) => el('details', { class: 'az-pop-section', open: true },
        el('summary', { class: 'az-pop-section__title', text: heading }), el('div', { class: 'az-pop-section__body' }, ...children));
    const flat = (key, value, dflt, label) => ctx.set({ [key]: value === dflt ? undefined : value }, label);
    const onOff = (on, label) => `${on ? '' : 'no '}${label.toLowerCase()}`;
    const button = (cls, label) => el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary ${cls}` }, label);

    // ---------------------------------------------------------------- 3D (UX 6b, WP-12): a view, one undoable step
    const view3dBtn = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgene-3d-btn', aria: { pressed: 'false' },
        on: { click: () => {
            const on = config().view === '3d';
            ctx.set({ view: on ? undefined : '3d' }, on ? 'show in 2D' : 'show in 3D');
        } } }, W3.button);

    // ---------------------------------------------------------------- Cluster ▾ (UX 3.4; WP-2: the clustering's every field)
    const clusterBtn = button('cgene-cluster-btn', WO.cluster);
    const scopeRow = (scope, label) => el('div', { class: 'cgene-cluster-scope az-pop-field az-pop-field--block', role: 'radiogroup', aria: { label }, data: { scope } },
        el('span', { class: 'az-pop-field__label', text: label }), el('span', { class: 'az-pop-field__control az-pop-field__control--stack' }));
    const genesRow = scopeRow('genes', WO.clusterGenes);
    const groupsRow = scopeRow('groups', WO.clusterGroups);
    const sortGroups = check('sortGroups', WO.sortGroups, (on) => flat('sortGroups', on, false, onOff(on, WO.sortGroups)));
    sortGroups.classList.add('cgene-sort-groups');
    const summary = el('p', { class: 'cgene-cluster-summary az-pop-help' });
    const wardText = el('span', { class: 'cgene-ward-note__text', text: WO.wardSwitched });
    const wardUndo = el('button', { type: 'button', class: 'btn btn-sm btn-link cgene-ward-undo', on: { click: () => { wardAfter = null; ctx.undo(); } } }, WO.undo);
    const wardNote = el('div', { class: 'cgene-ward-note az-pop-help', role: 'status', hidden: true }, wardText, ' ', wardUndo);
    const dendroRow = section(WO.dendrograms,
        check('dendroGenes', WO.dendrogramGenes, (on) => setCluster({ dendrograms: { ...clusterOf(config()).dendrograms, genes: on } },
            onOff(on, `${WO.dendrogramGenes} ${WO.dendrograms}`))),
        check('dendroGroups', WO.dendrogramGroups, (on) => setCluster({ dendrograms: { ...clusterOf(config()).dendrograms, groups: on } },
            onOff(on, `${WO.dendrogramGroups} ${WO.dendrograms}`))));
    dendroRow.classList.add('cgene-dendrograms');
    // the order of the groups (UX 4.4): between Clustering and Dendrograms, when the Groups row holds a grouping
    const orderHost = el('div', { class: 'cgene-order-host' });
    const clusterBody = el('div', { class: 'az-pop-options cgene-cluster-menu', role: 'group', aria: { label: WO.heading.clustering } },
        section(WO.heading.clustering,
            genesRow, groupsRow, sortGroups,
            select('linkage', WO.linkageLabel, LINKAGES.map((l) => [l, WO.linkage[l]]), setLinkage),
            select('distance', WO.distanceLabel, DISTANCES.map((d) => [d, WO.distance[d]]),
                (v) => setCluster({ distance: v }, `distance ${WO.distance[v]}`)),
            wardNote, summary),
        orderHost,
        dendroRow);

    /** A scope's radios, made again only when its entries change (a factor more or less), so focus stays put. */
    function radios(row, scope, entries, value) {
        const sig = JSON.stringify(entries);
        if (row.dataset.entries !== sig) {
            row.dataset.entries = sig;
            const name = `cgene-cluster-${scope}-${id}`;
            const holder = row.querySelector('.az-pop-field__control');
            holder.textContent = '';
            for (const [v, label] of entries) {
                holder.appendChild(el('label', { class: 'cgene-radio az-pop-check' },
                    el('input', { type: 'radio', name, value: v,
                        on: { change: (e) => { if (e.target.checked) setCluster({ [scope]: v }, `cluster ${scope} ${label.toLowerCase()}`); } } }),
                    ` ${label}`));
            }
        }
        for (const input of row.querySelectorAll('input')) input.checked = input.value === value;
    }

    function setLinkage(v) {
        const c = clusterOf(config());
        if (v === 'ward' && c.distance !== 'euclidean') {
            // Q2: Ward needs Euclidean distance; the switch is made, said, and undone in one step
            setCluster({ linkage: 'ward', distance: 'euclidean' }, `linkage ${WO.linkageName.ward}, distance ${WO.distance.euclidean}`);
            wardAfter = JSON.stringify(config());
            paint();
            return;
        }
        setCluster({ linkage: v }, `linkage ${WO.linkageName[v]}`);
    }

    // ---------------------------------------------------------------- Values ▾ (WP-2, decision g: how the values are shown)
    const colorBtn = button('cgene-color-btn', WO.colorMenu);
    const scalingNote = el('p', { class: 'cgene-scaling-note az-pop-help' });
    const limit = (k) => (v) => {
        const now = Array.isArray(config().limits) ? [...config().limits] : [null, null];
        now[k] = v;
        ctx.set({ limits: isNumber(now[0]) || isNumber(now[1]) ? [isNumber(now[0]) ? now[0] : null, isNumber(now[1]) ? now[1] : null] : undefined },
            boxMode(config()) ? (k === 0 ? WV.undoMin : WV.undoMax) : (k === 0 ? 'color minimum' : 'color maximum'));
    };
    const pairOf = (v) => [isNumber(v && v[0]) ? v[0] : null, isNumber(v && v[1]) ? v[1] : null];
    // ---- the slider lines of the ranges (A5 V2): a drag is one transaction of the panel, drawn live or on a pause, the surface hidden but the line
    let valuesCtl = null;                                   // the ctl of the Values pop-over while it is open
    const sliders = [];
    const patchOf = (cfg, patch) => {
        const out = { ...cfg, ...patch };
        for (const k of Object.keys(patch)) if (out[k] === undefined) delete out[k];
        return out;
    };
    /** A slider over `boxes`: thumbs `[{key, label, side}]`, `label(key)` the undo step, `next(key, value, config)` the configuration. */
    function rangeSlider({ thumbs, label, next, boxes, emptyText }) {
        const gesture = bindGesture({ transaction: (l, o) => ctx.transaction(l, o), label, next, ctl: () => valuesCtl,
            plot: () => (ctx.plot ? ctx.plot() : null), settle: () => config().view === '3d' });
        const slider = createRangeSlider({ el, thumbs, emptyText, ...gesture.handlers,
            onPreview: (key, value) => { gesture.handlers.onPreview(key, value); boxes.preview(thumbs.findIndex((t) => t.key === key), value); } });
        gesture.attach(slider);
        sliders.push(slider);
        return slider;
    }
    const RS = VOCABULARY.rangeSlider;
    const colorScalesOf = memoByValues((values, center) => colorTrackScales(values, center));
    const sizeScaleOf = memoByValues((values) => quantileScale(values));
    const heightScaleOf = memoByValues((values) => quantileScale(values));
    // Color: Min, Max (`limits`) and Center (`center`), auto with the drawn value, ↺ back to auto in one step
    const colorRange = createRangeBoxes({ el, what: WO.rangeWhat.color, group: 'colorRange',
        ends: [{ label: WO.min, option: 'min', side: 'low' }, { label: WO.max, option: 'max', side: 'high' }, { label: WO.center, option: 'center', hint: false, side: 'low' }], stepScale: (i) => (i === 2 ? center.scaleOf() : colorSlider.scaleOf(i)), stepFrom: (i) => (i === 2 ? center.stepFrom() : null),
        onCommit: (k, v) => (k === 2 ? flat('center', v, null, 'color center') : limit(k)(v)),
        onReset: () => ctx.set(boxMode(config()) ? { limits: undefined } : { limits: undefined, center: undefined }, boxMode(config()) ? WV.undoRange : 'color range to auto') });
    controls.min = colorRange.fields[0];
    controls.max = colorRange.fields[1];
    controls.center = colorRange.fields[2];
    const colorSlider = rangeSlider({ boxes: colorRange, thumbs: [{ key: 'min', label: RS.colorMin, side: 'low' }, { key: 'max', label: RS.colorMax, side: 'high' }],
        label: (key) => (boxMode(config()) ? (key === 'min' ? WV.undoMin : WV.undoMax) : (key === 'min' ? 'color minimum' : 'color maximum')),
        next: (key, value, cfg) => {
            const now = pairOf(cfg.limits);
            now[key === 'min' ? 0 : 1] = value;
            return patchOf(cfg, { limits: now[0] !== null || now[1] !== null ? now : undefined });
        } });
    const center = mountCenterSlider({ rangeSlider, colorRange, patchOf, scaleOf: memoByValues((values) => quantileScale(values)) });
    // the 3D bars' height range: heights are drawn between Min and Max (stored as `heightLimits`)
    const heightRange = createRangeBoxes({ el, what: WO.rangeWhat.height, group: 'heightRange',
        ends: [{ label: `${W3.height} ${WO.min.toLowerCase()}`, option: 'heightMin', side: 'low' }, { label: `${W3.height} ${WO.max.toLowerCase()}`, option: 'heightMax', side: 'high' }], stepScale: (i) => heightSlider.scaleOf(i),
        onCommit: (k, v) => {
            const now = pairOf(config().heightLimits);
            now[k] = v;
            ctx.set({ heightLimits: now[0] !== null || now[1] !== null ? now : undefined }, k === 0 ? 'height minimum' : 'height maximum');
        },
        onReset: () => ctx.set({ heightLimits: undefined }, 'height range to auto') });
    const heightSlider = rangeSlider({ boxes: heightRange, thumbs: [{ key: 'min', label: RS.heightMin, side: 'low' }, { key: 'max', label: RS.heightMax, side: 'high' }],
        label: (key) => (key === 'min' ? 'height minimum' : 'height maximum'),
        next: (key, value, cfg) => {
            const now = pairOf(cfg.heightLimits);
            now[key === 'min' ? 0 : 1] = value;
            return patchOf(cfg, { heightLimits: now[0] !== null || now[1] !== null ? now : undefined });
        } });
    const heightSection = section(W3.height, heightSlider.element, heightRange.element);
    // the size statistic's own range: the values at the smallest and the largest dot (stored as `dotMin`, `dotMax`);
    // named by the statistic, which need not be a percentage
    const sizeRange = createRangeBoxes({ el, what: WO.rangeWhat.size, group: 'sizeRange',
        ends: [{ label: WO.sizeMin, option: 'dotMin', side: 'low' }, { label: WO.sizeMax, option: 'dotMax', side: 'high' }], stepScale: (i) => sizeSlider.scaleOf(i),
        onCommit: (k, v) => flat(k === 0 ? 'dotMin' : 'dotMax', v, null, k === 0 ? 'size minimum' : 'size maximum'),
        onReset: () => ctx.set({ dotMin: undefined, dotMax: undefined }, 'size range to auto') });
    controls.dotMin = sizeRange.fields[0];
    controls.dotMax = sizeRange.fields[1];
    const sizeSlider = rangeSlider({ boxes: sizeRange, thumbs: [{ key: 'min', label: RS.sizeMin, side: 'low' }, { key: 'max', label: RS.sizeMax, side: 'high' }],
        label: (key) => (key === 'min' ? 'size minimum' : 'size maximum'),
        next: (key, value, cfg) => patchOf(cfg, { [key === 'min' ? 'dotMin' : 'dotMax']: value === null ? undefined : value }) });
    // Largest dot and Smallest dot are Plot Options ▸ Dots fields (PLOT_OPTION_FIELDS); Values ▾ keeps the size's range
    const dotSizes = section(WO.heading.dotSizeRange, sizeSlider.element, sizeRange.element);
    const printSection = section(WO.heading.printValues, check('printValues', WO.printValues, (on) => flat('printValues', on, false, onOff(on, WO.printValues))));
    const resetColor = el('button', { type: 'button', class: 'btn btn-sm btn-link az-pop-reset cgene-color-reset', title: WO.resetColorHelp,
        on: { click: () => ctx.set(Object.fromEntries(COLOR_FIELDS.map((k) => [k, undefined])), 'reset colors') } }, WO.resetColor);
    // the strip under Map is the map the figure draws (`styleOf`: Reds, or RdBu for a signed color), in the direction it draws it
    const mapSays = createMapSays({ el, id: `cgene-map-says-${ctx.panelId}` });
    const colorMapSection = section(WO.heading.colorMap,
        select('colorScale', WO.colorScale, SCALES.map((s) => [s, scaleOptionLabel(s)]),
            (v) => flat('colorScale', v, isSignedColour(config()) ? null : DEFAULT_SCALE, `color scale ${v}`)),
        mapSays.sentence,
        check('reverse', WO.reverse, (on) => flat('reverse', on, false, onOff(on, `${WO.reverse} colors`))));
    // Box and Violin: this section is the value axis's (its range, and a log scale for a box); the words follow the mode
    const logCheck = check('valueLog', WV.log, (on) => ctx.set({ valueScale: on ? 'log' : undefined }, WV.undoLog(on)));
    const logWhy = el('div', { class: 'az-pop-note cgene-log-why', role: 'note' });
    // a reference line at a value, and the medians as text (Box and Violin)
    const ref = mountReferenceLine({ el, ctx, rangeSlider, patchOf });
    controls.valueRef = ref.box;
    const refNote = el('small', { class: 'az-pop-help cgene-ref-note', text: SWARM_WORDS.refHelp });
    const medianCheck = check('printMedians', WV.printMedians, (on) => ctx.set({ printMedians: on ? true : undefined }, WV.undoMedians(on)));
    const geneColors = select('geneColors', SWARM_WORDS.geneColors, GENE_PALETTES, (id) => ctx.set({ box: { ...(config().box || {}), palette: id === (config().boxes === 'gene_cells' ? 'default' : 'one') ? undefined : id } }, SWARM_WORDS.undoGeneColors(id)));
    const distributionOnly = el('div', { class: 'cgene-value-extras' }, ref.element, refNote, medianCheck, geneColors);
    const colorRangeSection = section(WO.heading.colorRange, colorSlider.element, colorRange.element, logCheck, logWhy, distributionOnly, scalingNote);
    // the Map menu is the picker (ui/map-picker.js), inline, in the select's place; the select stays as its value holder
    const mapButtonId = `cgene-colour-map-button-${ctx.panelId}`;
    const mapMenu = createMapPicker({ el: controls.colorScale.parentElement, maps: SCALES, value: SCALES[0], select: controls.colorScale, mode: 'inline',
        id: mapButtonId, name: `cgene-map-${ctx.panelId}` });
    const mapLabel = colorMapSection.querySelector('label');
    if (mapLabel) mapLabel.setAttribute('for', mapButtonId);
    mapMenu.describedBy(mapSays.sentence.id);
    const colorBody = el('div', { class: 'az-pop-options cgene-color-menu' },
        // the Count Plot's Values pop-over has the same two leading sections (A5 M7a): the panel's own follow
        colorMapSection,
        colorRangeSection,
        printSection,
        dotSizes,
        heightSection,
        el('div', { class: 'az-pop-section__foot' }, resetColor));

    // ---------------------------------------------------------------- Plot Options: the shared pop-over (WP-5a)
    const optionsBtn = button('cgene-options-btn', WO.plotOptions);

    // the shared plot toolbar (ui/plot-toolbar.js) when the panel gives one: 3D an action, Cluster and Color its menus,
    // Plot Options last
    if (ctx.toolbar) ctx.toolbar.add({ actions: [view3dBtn], menus: [clusterBtn, colorBtn], options: optionsBtn });
    else slot.append(view3dBtn, clusterBtn, colorBtn, optionsBtn);

    // ---------------------------------------------------------------- the pop-overs (ui/popover.js)
    const popover = (anchor, name, title, body, { onOpen = null, onClose = null } = {}) => createPopover({
        anchor, name, title,
        render: (host, ctl) => {
            host.appendChild(body);
            if (onOpen) onOpen(ctl);
            paint();
            return onClose;
        }
    });
    const pops = [
        popover(clusterBtn, 'cluster', WO.popoverTitle.cluster, clusterBody),
        popover(colorBtn, 'color', WO.popoverTitle.color, colorBody, {
            onOpen: (ctl) => { valuesCtl = ctl; },
            onClose: () => { for (const s of sliders) s.finish(); valuesCtl = null; }
        })
    ];
    const options = mountPlotOptions({
        anchor: optionsBtn, kind: 'cell-gene', panelId: id, config,
        commit: ctx.commit || ((next, label) => ctx.set(next, label)), transaction: ctx.transaction, replace: ctx.replace || ((next) => ctx.set(next, '')),
        sections: { 'panel:dots': { title: WO.heading.dots, when: dotsMode },
            'panel:box': { get title() { return config().mode === 'violin' ? WB.heading.violin : config().mode === 'swarm' ? SWARM_WORDS.heading : WB.heading.box; }, when: boxMode },
            'panel:sections': { title: WO.heading.sections },
            'panel:annotations': { title: WO.heading.totals } },
        exportImage: ctx.exportImage, copyImage: ctx.copyImage, plotSize: ctx.plotSize, plot: ctx.plot, exportFigure: ctx.exportFigure, csv: downloadCsv, canExport: () => !!ctx.drawn(),
        exportOff: ctx.exportOff, facts: ctx.facts,
        classes: { export: 'cgene-export', exportBtn: 'cgene-export-btn', csv: 'cgene-csv-btn' }
    });

    function downloadCsv() {
        const drawn = ctx.drawn();
        if (!drawn) return;
        const text = drawn.model.boxView ? boxCsv(drawn.model.boxView.items, drawn.model.mode === 'swarm') : longCsv(tableOf(drawn.model));
        const url = URL.createObjectURL(new Blob([text], { type: 'text/csv' }));
        const a = el('a', { href: url, download: fileName(ctx.title()) });
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 0);
    }

    // ---------------------------------------------------------------- the order of the groups (UX 4.3, 4.4)
    /** What "This plot" says of the groups' order: the clustering wins over Sort groups by size, which wins over the grouping's own. */
    function plotLine(cl, s, factors, title) {
        const V = VO.plotValue;
        if (cl.groups === 'all') return { text: V.clustered, wins: VO.clusterWins };
        if (cl.groups === 'first' && factors.length >= 2) return { text: V.clusteredWithin(factors[0]), wins: VO.clusterWins };
        if (s.sortGroups) return { text: V.size, wins: VO.plotWins };
        return { text: VO.follows(title), wins: null };
    }
    let orderSig = null;
    let pushTimer = 0;
    let pushNote = null;            // what "Use this order in the grouping" said, with the Undo of the grouping's step
    /** The push: the grouping keeps the order drawn now; the section says so, with Undo, until the next change. */
    function runPush() {
        const done = ctx.pushOrder ? ctx.pushOrder() : null;
        if (!done) return;
        pushNote = done.refused ? { text: done.refused, undo: null } : { text: VO.push.strip(done.title), undo: done.undo };
        orderSig = null;
        paint();
        clearTimeout(pushTimer);
        pushTimer = setTimeout(() => { pushNote = null; orderSig = null; paint(); }, 6000);
    }
    function paintOrder(c, s, cl, factors) {
        const g = ctx.grouping ? ctx.grouping() : null;
        if (!g) {
            // a column on the Groups row: Edit names and order… makes a grouping of it (UX 4.4 step 2)
            const column = ctx.groupsColumn ? ctx.groupsColumn() : null;
            const colSig = column ? JSON.stringify(['column', column]) : null;
            if (colSig !== orderSig) {
                orderSig = colSig;
                orderHost.textContent = '';
                if (column) {
                    const edit = el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary az-pop-order__edit cgene-make-grouping',
                        on: { click: () => { pops[0].close('button'); ctx.makeGrouping(); } } }, VO.edit);
                    orderHost.appendChild(el('details', { class: 'az-pop-section az-pop-order', open: true },
                        el('summary', { class: 'az-pop-section__title', text: VO.sectionGene }),
                        el('div', { class: 'az-pop-section__body' }, el('p', { class: 'az-pop-help', text: VO.columnHelp }), edit,
                            el('p', { class: 'az-pop-help', text: VO.makes(column, WO.groupsRow || 'Groups') }))));
                }
            }
            if (ctx.tag) ctx.tag('cgene-order', null);
            return;
        }
        const plot = plotLine(cl, s, factors, g.title);
        const pushed = g.shown ? orderPush({ title: g.title, status: g.status, differs: g.shown.differs, run: () => runPush() }) : null;
        const sig = JSON.stringify([g.id, g.title, g.status, plot, pushed && [pushed.enabled, pushed.help], pushNote && pushNote.text]);
        if (sig !== orderSig) {
            orderSig = sig;
            orderHost.textContent = '';
            orderHost.appendChild(orderSection(document, { title: VO.sectionGene, grouping: g.title, plot, status: g.status, push: pushed,
                onEdit: () => { pops[0].close('button'); ctx.openGrouping(g.id); } }));
            if (pushNote) {
                const undo = pushNote.undo ? el('button', { type: 'button', class: 'btn btn-sm btn-link cgene-push-undo', on: { click: () => { const f = pushNote.undo; pushNote = null; f(); paint(); } } }, WO.undo) : '';
                orderHost.appendChild(el('div', { class: 'cgene-push-note az-pop-help', role: 'status' }, el('span', { class: 'cgene-push-note__text', text: pushNote.text }), ' ', undo));
            }
        }
        // the strip: what orders the groups here
        const T = VO.tagGene;
        const text = cl.groups === 'all' ? T.clustered : cl.groups === 'first' && factors.length >= 2 ? T.clusteredWithin(factors[0]) : s.sortGroups ? T.size : T.grouping(g.title);
        if (ctx.tag) ctx.tag('cgene-order', { text, title: plot.wins || VO.follows(g.title) });
    }

    // ---------------------------------------------------------------- paint
    function paint() {
        const c = config();
        const s = styleOf(c);
        const cl = clusterOf(c);
        const recipe = ctx.recipe();
        const factors = recipe && Array.isArray(recipe.partitionings) ? recipe.partitionings.map((p) => sourceName(p.source, ctx.titleOf)) : [];
        const dotsMode = c.mode === 'dots';

        // Cluster ▾
        radios(genesRow, 'genes', [['off', WO.off], ['sections', WO.withinSections]], cl.genes);
        radios(groupsRow, 'groups', [['off', WO.off], ['all', WO.all], ...(factors.length >= 2 ? [['first', WO.within(factors[0])]] : [])],
            cl.groups === 'first' && factors.length < 2 ? 'off' : cl.groups);
        controls.sortGroups.checked = s.sortGroups;
        // sorting by size is the order of groups that are not clustered
        sortGroups.hidden = cl.groups !== 'off';
        // Gene, over cells: a box holds single cells, so there are no groups to cluster; the settings are kept and apply again with another entry
        const overCells = (isDistributionMode(c.mode) && (c.boxes === 'gene_cells' || c.boxes === 'group_cells')) || !!(ctx.facts && ctx.facts().serverBoxes);
        for (const input of clusterBody.querySelectorAll('input, select')) {
            input.disabled = overCells;
            if (overCells) { input.title = WCells.cluster; input.dataset.cells = '1'; } else if (input.dataset.cells) { input.removeAttribute('title'); delete input.dataset.cells; }
        }
        summary.textContent = WO.summary(WO.linkageName[cl.linkage], WO.distance[cl.distance]);
        controls.linkage.value = cl.linkage;
        controls.distance.value = cl.distance;
        const corr = controls.distance.querySelector('option[value="correlation"]');
        corr.disabled = cl.linkage === 'ward';
        if (corr.disabled) corr.title = WO.wardOnly; else corr.removeAttribute('title');
        if (wardAfter !== null && wardAfter !== JSON.stringify(c)) wardAfter = null;
        wardNote.hidden = wardAfter === null;
        controls.dendroGenes.checked = cl.dendrograms.genes;
        controls.dendroGroups.checked = cl.dendrograms.groups;

        // Values ▾
        mapMenu.set({ value: s.colorScale, reversed: !!s.reverse });
        controls.colorScale.setAttribute('aria-describedby', mapSays.sentence.id);
        controls.reverse.checked = s.reverse;
        controls.reverseText.textContent = ` ${reverseText(WO.reverse, s.colorScale, s.reverse)}`;
        mapSays.set(s.colorScale, s.reverse);
        const limits = Array.isArray(c.limits) ? c.limits : [];
        // the boxes say "auto" with the value drawn now; only while the pop-over is open
        const shownModel = ctx.drawn() ? ctx.drawn().model : null;
        if (colorBody.isConnected) {
            // the boxes and the thumbs of an automatic limit stand at the limit the plot is drawn with (a Center makes it symmetric)
            const drawnColour = drawnColourRange(shownModel);
            colorRange.set({ limits: [...pairOf(limits), s.center], drawn: drawnColour });
            const colourScales = shownModel ? colorScalesOf(shownModel.color.values, s.center) : null;
            const stops = scaleStops(s.colorScale);
            colorSlider.set({ scales: colourScales ? [colourScales.min, colourScales.max] : [], values: pairOf(limits), auto: drawnColour || [],
                gradient: colourScales && stops ? trackGradient({ scale: colourScales.max, stops, reversed: s.reverse, min: pairOf(limits)[0], max: pairOf(limits)[1], center: s.center }) : '',
                tick: s.center });
            center.paint({ hidden: isDistributionMode(c.mode), diverging: DIVERGING_SCALES.has(s.colorScale), center: s.center, values: shownModel && shownModel.color ? shownModel.color.values : null, drawn: drawnColour });
            const sized = shownModel && shownModel.size && shownModel.size.values ? shownModel.size : null;
            const unit = sized && W.statistic[sized.stat] ? ` (${W.statistic[sized.stat]})` : '';
            sizeRange.set({ limits: [s.dotMin, s.dotMax], drawn: drawnRange(sized && sized.values), labels: [`${WO.sizeMin}${unit}`, `${WO.sizeMax}${unit}`] });
            // a fraction's own domain is 0 to 1; any other statistic's track is the percentiles of the sizes drawn
            const sizeScale = !sized ? null : sized.stat === 'fraction_of_cells' ? linearTrack(0, 1) : sizeScaleOf(sized.values);
            sizeSlider.set({ scales: sizeScale ? [sizeScale] : [], values: [s.dotMin, s.dotMax], auto: drawnRange(sized && sized.values) || [] });
            const h = shownModel && shownModel.view === '3d' ? shownModel.height : null;
            heightRange.set({ limits: pairOf(c.heightLimits), drawn: drawnRange(h && h.values) });
            const heightScale = h ? heightScaleOf(h.values) : null;
            heightSlider.set({ scales: heightScale ? [heightScale] : [], values: pairOf(c.heightLimits), auto: drawnRange(h && h.values) || [] });
        }
        // Box and Violin: Values ▾ is the value axis only: its Min and Max, and a log scale for a box (above 0 only)
        const distributionNow = isDistributionMode(c.mode);
        colorRangeSection.querySelector('summary').textContent = distributionNow ? WV.heading : WO.heading.colorRange;
        const rangeLabels = distributionNow ? [WV.min, WV.max] : [RS.colorMin, RS.colorMax];
        colorSlider.element.querySelectorAll('input[data-thumb]').forEach((input, i) => input.setAttribute('aria-label', rangeLabels[i]));
        const resetWhat = distributionNow ? WV.what : WO.rangeWhat.color;
        colorRange.reset.title = VOCABULARY.range.resetHelp(resetWhat);
        colorRange.reset.setAttribute('aria-label', VOCABULARY.range.resetHelp(resetWhat));
        resetColor.textContent = distributionNow ? WV.reset : WO.resetColor;
        resetColor.title = distributionNow ? WV.resetHelp : WO.resetColorHelp;
        logCheck.hidden = !distributionNow; geneColors.hidden = !genesColoured(c); controls.geneColors.value = (c.box && c.box.palette) || (c.boxes === 'gene_cells' ? 'default' : 'one'); for (const o of controls.geneColors.options) o.hidden = o.value === 'one' && c.boxes === 'gene_cells';
        distributionOnly.hidden = !distributionNow;
        controls.printMedians.checked = c.printMedians === true;
        logWhy.hidden = true;
        if (distributionNow) {
            const lowest = shownModel && Number.isFinite(shownModel.valueLowest) ? shownModel.valueLowest : null;
            const why = c.mode === 'violin' ? WV.logNotViolin : (lowest !== null && !(lowest > 0) ? WV.logNeedsPositive(lowest) : '');
            ref.paint({ value: Number.isFinite(c.valueRef) ? c.valueRef : null, off: c.valueRefOff === true, drawn: drawnColourRange(shownModel), log: c.valueScale === 'log' && !why, lowest });
            // a stored log scale that cannot be drawn stays stored (it returns when the data allows) and is shown as off
            controls.valueLog.checked = c.valueScale === 'log' && !why;
            controls.valueLog.disabled = !!why;
            const ignored = !why && c.valueScale === 'log' && isNumber(pairOf(limits)[0]) && pairOf(limits)[0] <= 0;
            logWhy.textContent = why || (ignored ? WV.logMinIgnored : '');
            logWhy.hidden = !logWhy.textContent;
        }
        colorMapSection.hidden = isDistributionMode(c.mode);
        heightSection.hidden = !(c.view === '3d') || isDistributionMode(c.mode);
        controls.printValues.checked = s.printValues;
        printSection.hidden = c.mode !== 'heatmap';
        scalingNote.textContent = scalingNotes(c).join(' ');
        scalingNote.hidden = !scalingNote.textContent;
        dotSizes.hidden = !dotsMode;
        resetColor.disabled = !COLOR_FIELDS.some((k) => c[k] !== undefined);

        paintOrder(c, s, cl, factors);

        const drawn = ctx.drawn();
        // rows or groups the clustering left out: a tag of the plot's status strip, not a line that wraps in the control
        // grid (it grew the panel, and with it the row, as the plot drew)
        const notes = clusterNotes(drawn);
        if (ctx.tag) ctx.tag('cgene-cluster', notes.length ? { text: WO.notClusteredTag, title: notes.join(' '), severity: 'notice', pop: { text: notes.join(' ') } } : null);

        // 3D: pressed while stored; over the cap it cannot be turned on, and says why (a stored 3D can always be turned off)
        const in3d = c.view === '3d';
        const shape = ctx.shape ? ctx.shape() : null;
        const gate = shape ? view3dGate(shape) : { ok: true, text: '' };
        view3dBtn.setAttribute('aria-pressed', in3d ? 'true' : 'false');
        view3dBtn.classList.toggle('active', in3d);
        // Box and Violin are drawn in 2D: a stored 3D is kept and not drawn (A.3)
        const distribution = isDistributionMode(c.mode);
        view3dBtn.disabled = distribution || (!gate.ok && !in3d);
        view3dBtn.title = distribution ? VOCABULARY.cellGene.box.notIn3d : !gate.ok ? gate.text : in3d ? W3.buttonOnHelp : W3.buttonHelp;
        options.update();
    }

    paint();
    return {
        update: paint,
        destroy() {
            for (const pop of pops.splice(0)) pop.destroy();
            options.destroy();
            slot.textContent = '';
        }
    };
}

/** What `PARTS.options` of panels/cell-gene.js is. */
export const OPTIONS_PART = Object.freeze({ mount });
