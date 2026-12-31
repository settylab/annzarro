/**
 * Descriptor of the Cell Plot (panel type 'cell-plot'): the keys its saved config (getConfig, inside
 * layout.panelConfigs[<tile id>]) can hold, beyond those the shared Plot Options registry declares (look: 'cell-plot').
 * Hand-written; read the code before changing a key (panels/cell-plot.js `_settings`, plot-utilities/*).
 */
import { string, number, boolean, enumOf, list, object, dataRef, panelRef } from './vocabulary.js';
import { Config } from '../../config.js';
import { SCORE_TYPE } from '../../utils/score-source.js';
import { CELL_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { TABLE_TYPE } from '../../utils/grouping-entry.js';
import { COLOR_RANGE_UNITS } from '../../utils/array-stats.js';
import { COLOUR_MODEL } from '../../utils/plot-theme.js';
import { PALETTES } from '../../utils/palettes.js';
import { listAvailableColormaps } from '../plot-utilities/colors.js';
import '../plot-utilities/aesthetics-kinds.js';   // registers the 'cell-plot' kind, so fieldsOf('cell-plot') works

// the built-in cell sources, then the providers that accept a Cell Plot on x, y, z and color (utils/*-source.js, `consumers`)
// 'table' is retyped: utils/cell-table-source.js:31 does not export its TYPE
const CELL_SLOTS = [...CELL_BUILT_IN_TYPES, TABLE_TYPE, cellGroupType(), SCORE_TYPE];
const DEFAULT_SCALE = () => (Config && Config.DEFAULTS && Config.DEFAULTS.COLOR_SCALE) || 'Portland';
const maps = listAvailableColormaps();
const PALETTE_VALUES = ['uns', ...Object.keys(PALETTES), ...maps['Discrete palettes'], ...maps['Continuous palettes'], 'hue'];

const axis = (name, extra = {}) => dataRef(
    `The ${name} axis: a numeric column of the cells, or a coordinate of an embedding or a cell-by-cell matrix. `
    + 'A cell-by-cell matrix (obsp) or a layer is read along the focused cell or gene; `locked: true` with a `column` pins it to that one. '
    + 'The panel also stores a `history` object here (a cache); never write it.',
    CELL_SLOTS, { role: 'axis', extraFields: ['locked'], via: 'axis', filledAtOpen: true, ...extra });

export const descriptor = {
    type: 'cell-plot',
    label: 'Cell Plot',
    summary: 'A scatter of the cells (2D or 3D) with a numeric or categorical coloring, drawn from embeddings, annotation columns, '
        + 'cell-by-cell matrices or gene expression.',
    look: 'cell-plot',
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'cells',
    // which rules make each part of a plot, in the order they apply (rules.js; design-0100-one-source.md 5.2)
    // empty lists are aspects that carry a reference or no rule (design-0100-plot-spec.md section 4)
    aspects: { rows: ['table.filter'], color: ['color.log10'], x: [], y: [], z: [], mask: ['points.drop'], colorScale: ['color.domain'], hover: [], draw: ['draw.order', 'point.auto_size', 'point.auto_opacity', 'large.mode', 'axis.extent', 'colour.categorical'] },
    defaultTitle: 'Cell Plot',
    tileMinHeight: 337,
    largeMode: true,
    notCaptured: [{ what: 'the focused cell or gene behind an unlocked reference', why: 'the view\'s `constants` hold it at capture time; a stored configuration does not' }],
    // the keys the panel starts with (panels/schema/settings.js); the other defaults are what an absent key means
    initial: ['color', 'pointSize', 'pointOpacity', 'autoPointSize', 'autoPointOpacity', 'colorScale', 'categoryPalette', 'colorMin', 'colorMax', 'colorReversed',
        'hoverInfo', 'subsettedCells', 'hideNonSubset', 'lockColorRange', 'highlightFocusedCell'],
    initialLook: ['showGrid', 'flipX', 'flipY', 'exportWidth', 'exportHeight', 'drawMode'],
    keys: {
        title: string('The panel title shown in its header.', { maxLength: 200, plots: 'none', why: 'the title names the panel; nothing is computed from it', label: 'Title' }),
        x: axis('x', { nullable: false, label: 'X' }),
        y: axis('y', { nullable: false, label: 'Y' }),
        z: dataRef('The z axis. Absent (undefined): the panel chooses a third axis, which makes the plot 3D when the embedding has one. '
            + 'null forces a 2D plot.', CELL_SLOTS, { role: 'axis', nullable: true, extraFields: ['locked'], via: 'axis', filledAtOpen: true, label: 'Z' }),
        xaxisTitle: string('A custom x axis title; empty: named after the data.', { plots: 'look', label: 'X axis title' }),
        yaxisTitle: string('A custom y axis title; empty: named after the data.', { plots: 'look', label: 'Y axis title' }),
        zaxisTitle: string('A custom z axis title (3D); empty: named after the data.', { plots: 'look', label: 'Z axis title' }),
        color: dataRef('What colors the points. type "none" (the default) draws neutral points. A numeric source uses colorScale and the color range; '
            + 'a categorical one uses categoryPalette, and `hiddenLevels` lists the levels that are not drawn. `log: true` colors a numeric source on a log scale, with `logFloor` (above 0) as its floor. '
            + 'Left out, the page takes the dataset\'s clustering column where there is one; write type "none" for no color.',
        CELL_SLOTS, { role: 'any', nullable: true, extraFields: ['locked', 'log', 'logFloor', 'hiddenLevels'], via: 'axis', filledAtOpen: true, default: { type: 'none', key: '', column: '' }, label: 'Color by' }),
        pointSize: number('Marker size in px. Used while autoPointSize is false.',
            { followsSwitch: 'autoPointSize', min: 0, default: () => (Config && Config.DEFAULTS && Config.DEFAULTS.POINT_SIZE) || 5, defaultNote: 'Config.DEFAULTS.POINT_SIZE (the site may set it), 5 without one.', plots: 'look', label: 'Point size' }),
        pointOpacity: number('Marker opacity, 0 to 1. Used while autoPointOpacity is false.',
            { followsSwitch: 'autoPointOpacity', min: 0, max: 1, default: () => (Config && Config.DEFAULTS && Config.DEFAULTS.POINT_OPACITY) || 0.7, defaultNote: 'Config.DEFAULTS.POINT_OPACITY (the site may set it), 0.7 without one.', plots: 'look', label: 'Point opacity' }),
        autoPointSize: boolean('Size follows the number of points and the plot area, until a size is set.', { default: true, plots: 'look', rule: 'point.auto_size', param: 'auto', label: 'Auto size' }),
        autoPointOpacity: boolean('Opacity follows the number of points and the plot area, until an opacity is set.', { default: true, plots: 'look', rule: 'point.auto_opacity', param: 'auto', label: 'Auto opacity' }),
        colorScale: enumOf('The continuous color scale of a numeric color.', Config.DEFAULTS.COLOR_SCALES,
            { default: DEFAULT_SCALE, defaultNote: 'Config.DEFAULTS.COLOR_SCALE (the site may set it), Portland without one.', plots: 'look', label: 'Color scale' }),
        categoryPalette: enumOf('The palette of a categorical color. "uns" takes the dataset\'s own colors (or a grouping\'s) when it has them, '
            + 'else the default palette; "hue" spaces hues evenly. A stored "chroma:<name>" is also drawn but is not listed here.',
        PALETTE_VALUES, { default: 'uns', plots: 'look', label: 'Category palette' }),
        colorMin: number('Lower bound of the color range, in data units when colorRangeUnits is "data". null: automatic.', { spellings: true, nullable: true, default: null, plots: 'data', rule: ['color.domain', 'points.drop'], param: 'min', label: 'Range minimum' }),
        colorMax: number('Upper bound of the color range, in data units when colorRangeUnits is "data". null: automatic.', { spellings: true, nullable: true, default: null, plots: 'data', rule: ['color.domain', 'points.drop'], param: 'max', label: 'Range maximum' }),
        colorRangeUnits: enumOf('Marks colorMin and colorMax as in data units (log colors: the values themselves, not their log10). '
            + 'Write "data" whenever you set a range on a log color; without it a range is read as drawn units, the old format.', [COLOR_RANGE_UNITS], { spellings: true, plots: 'data', rule: 'color.domain', param: 'units', label: 'Range units' }),
        colorReversed: boolean('Reverses the color scale.', { default: false, plots: 'look', label: 'Reverse colors' }),
        lockColorRange: boolean('Keeps the color range when the focus or the data change: the panel then sets colorMin and colorMax. The range drawn does not read it.', { default: false, plots: 'none', why: 'the range drawn is that of colorMin and colorMax; the lock only decides what a later change of the color does to them', label: 'Lock color range' }),
        colorLockedLimits: list('A range an older version kept while lockColorRange was on. Not read; never write it.',
            number('A bound.'), { maxItems: 2, transient: true }),
        centeringActive: boolean('Centers the color range on zero, for diverging data: it is drawn from minus to plus the larger of its two limits.', { default: false, plots: 'data', rule: ['color.domain', 'points.drop'], param: 'center', label: 'Center on zero' }),
        signedColourDefault: boolean('Set by the panel when it chose a diverging scale and centering for a signed color on its own. Never write it.', { transient: true }),
        hideNaN: boolean('Drops points whose color value is missing (NaN) from the plot.', { default: false, plots: 'data', rule: 'points.drop', param: 'hide_nan', label: 'Hide NaN' }),
        hideOutliers: boolean('Leaves out the points whose color lies outside the color range drawn (colorMin and colorMax, Center on zero).', { default: false, plots: 'data', rule: 'points.drop', param: 'hide_outliers', label: 'Hide outliers' }),
        sortByColor: boolean('Draws points in order of their color, strongest on top (2D only). false keeps the data order.', { default: true, plots: 'data', rule: 'draw.order', param: 'by_color', label: 'Sort by color' }),
        hoverInfo: list('Columns shown when hovering a point. Entries are annotation columns {type:"obs", key:<column>} or a grouping {type:"' + cellGroupType() + '", key:<panel id>}; '
            + 'the first entry {type:"obs", key:"_index"} is the cell id.',
        dataRef('One hover column.', ['obs', cellGroupType()], { role: 'any', via: 'axis' }), { default: [{ type: 'obs', key: '_index' }], plots: 'data', label: 'Hover columns' }),
        hoverOff: boolean('true turns the hover label off. The panel may also store "auto" itself for a color of very many categories. '
            + 'Absent: on.', { default: false, plots: 'look', label: 'Hover off' }),
        showHoverInfo: boolean('false turns hovering off altogether.', { default: true, plots: 'look', label: 'Show hover' }),
        enableZoom: boolean('false fixes the axes, so the plot cannot be zoomed.', { default: true, plots: 'look', label: 'Enable zoom' }),
        enablePan: boolean('false forbids panning.', { default: true, plots: 'look', label: 'Enable pan' }),
        tableFilter: panelRef('A Cell Table whose passing rows are the only cells drawn in full; "none" draws every cell.', 'cell-table',
            { nullable: true, default: 'none', noneValue: 'none', via: 'filter', label: 'Input table' }),
        removeNonTableEntries: boolean('With a tableFilter: leaves out the cells the table filters out, instead of drawing them gray.', { default: false, plots: 'data', rule: 'table.filter', param: 'remove', label: 'Remove filtered cells' }),
        subsettedCells: list('A stored list of cell ids to show. Kept for old links and null by default; the panel does not draw from it.',
            string('A cell id.'), { nullable: true, default: null, plots: 'none', why: 'kept for old links; the panel does not draw from it', label: 'Cell subset' }),
        hideNonSubset: boolean('Hides the values not in the cell subset. Kept for old links; the panel takes the setting but nothing sets it now.', { default: false, plots: 'none', why: 'old links only; nothing sets it now', label: 'Hide non-subset' }),
        highlightFocusedCell: boolean('Marks the focused cell in the plot.', { default: true, plots: 'look', label: 'Highlight focused cell' }),
        equalAspect: boolean('One unit on x is as long as one on y; in 3D the scene takes the data\'s own proportions. Absent: off, or on when the panel fills both axes itself from one embedding.', { filledAtOpen: true, default: false, plots: 'look', label: 'Equal aspect' }),
        tickDensity: string('Old setting of the tick density. The panel fills "auto"; nothing reads it.', { default: 'auto', transient: true }),
        styleDefault: boolean('true: the look follows the session\'s default look for Cell Plots; any change to the look turns it false.', { plots: 'look', label: 'Default look' }),
        bare: boolean('Old preset flag; the panel removes it on load. Never write it.', { transient: true }),
        colourModel: number('Version marker of the color model (2: an unset color follows the app theme). The panel writes it; never write it.',
            { transient: true, default: COLOUR_MODEL }),
        viewport2D: object('The 2D zoom {xrange: [min, max], yrange: [min, max]}. The panel stores it; never write it.',
            { xrange: list('x limits.', number('A limit.'), { maxItems: 2 }), yrange: list('y limits.', number('A limit.'), { maxItems: 2 }) },
            { zoom: true, transient: true, nullable: true }),
        viewport3D: object('The 3D camera {eye, up, center}, each {x, y, z}. The panel stores it; never write it.',
            { eye: object('Camera position.', { x: number('x'), y: number('y'), z: number('z') }),
                up: object('Up direction.', { x: number('x'), y: number('y'), z: number('z') }),
                center: object('Look-at point.', { x: number('x'), y: number('y'), z: number('z') }) },
            { zoom: true, transient: true, nullable: true }),
        id: string('The panel\'s own id, copied into its config. The panel writes it; never write it.', { transient: true })
    }
};
