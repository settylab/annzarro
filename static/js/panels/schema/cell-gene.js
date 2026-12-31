/**
 * The descriptor of the Cell-Gene Plot (`cell-gene`): the keys of its saved configuration (`layout.panelConfigs[<tile id>]`, the output of
 * the panel's `getConfig()`) that are its own. The look (fonts, legend, labels, titles, dots, outline, box look, sections' gap and titles,
 * color strips, 3D section) is the shared Plot Options registry's: `look: 'cell-gene'` (cell-gene/options.js registers the panel's fields).
 * Values are read from cell-gene/sections.js `normalizeCellGene`, cell-gene/box-config.js, cell-gene/entries.js and cell-gene/options.js
 * (`styleOf`, `clusterOf`); defaults are what those assume when the key is absent.
 */
import { string, number, boolean, enumOf, list, object, dataRef, panelRef } from './vocabulary.js';
import { SCALINGS, MODE_INFO, BOX_ARRANGEMENTS, DEFAULT_BOXES } from '../../utils/cell-gene-model.js';
import { STATISTIC_IDS } from '../../utils/cell-grouping.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { Config } from '../../config.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { ROWS } from '../cell-gene/entries.js';
import { METHODS } from '../../utils/signature-options.js';
import { GENE_SCOPES, GROUP_SCOPES, LINKAGES, DISTANCES, DEFAULT_CLUSTER } from '../cell-gene/options.js';
import { DEFAULT_LAYER, DEFAULT_COLOR, DEFAULT_SIZE } from '../cell-gene/sections.js';
import '../cell-gene/options.js';   // registers the panel's own Plot Options fields, so fieldsOf('cell-gene') works

const MODES = MODE_INFO.map((m) => m.value);
const BOXES = BOX_ARRANGEMENTS.map((b) => b.value);
const SCALES = (Config && Config.DEFAULTS && Config.DEFAULTS.COLOR_SCALES) || ['Viridis'];
/** Size cannot show the sign of a z-score (sections.js CANNOT_HOLD_ZSCORE). */
const SIZE_STATS = STATISTIC_IDS.filter((s) => s !== 'zscore_mean');

const pair = (doc, label, param) => list(`${doc} [min, max]; either end may be null (automatic).`, number('One end of the range.', { nullable: true }), { maxItems: 2, plots: 'data', rule: 'cellgene.range', param, label });

/** A statistic setting `{stat, layer, detect_above?}` (sections.js `cleanStatistic`). */
const statistic = (doc, stats, dflt, label) => object(doc, {
    stat: enumOf('The statistic of the gene (or of the set\'s genes) per group of cells.', stats, { default: dflt.stat, family: 'group' }),
    layer: string('The data layer the statistic reads (not used by "count"); absent is X.', { default: DEFAULT_LAYER, names: 'layer', plots: 'data', rule: ['stat.zscore_mean', 'stat.mean', 'stat.mean_vs_rest', 'stat.fraction_of_cells', 'stat.mean_expressing', 'stat.sum', 'stat.sd'], param: 'layer' }),
    detect_above: number('For fraction of cells and mean expressing: a cell counts as expressing a gene above this value; absent uses the Cell Grouping\'s threshold, else 0.', { plots: 'data', rule: ['stat.fraction_of_cells', 'stat.mean_expressing'], param: 'detect_above' })
}, { open: true, default: dflt, plots: 'data', label });

// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const descriptor = {
    type: 'cell-gene',
    label: 'Cell-Gene Plot',
    summary: 'Shows genes (single genes, or the genes of Gene Signature and Gene Table panels) against groups of cells: a dot plot (color is one statistic, size another), ' +
        'a heatmap, or the distribution of a gene as boxes, violins or swarms; rows and groups can be clustered, and dots and heatmap bars can be drawn in 3D.',
    look: 'cell-gene',
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'cells',
    // which rules make each part of a plot, in the order they apply (rules.js; design-0100-one-source.md 5.2)
    // empty lists are aspects that carry a reference or no rule (design-0100-plot-spec.md section 4)
    aspects: { axis: [], section: [], matrix: [{ family: 'group' }, { family: 'scale' }], set: [{ family: 'rowStep' }], range: ['cellgene.range'], order: ['order.levels', 'cellgene.cluster'], boxes: ['cellgene.boxes', 'swarm.sample'], draw: ['cellgene.dots', 'cellgene.swarm'] },
    defaultTitle: 'Cell-Gene Plot 1',
    tileMinHeight: 306,
    notCaptured: [{ what: 'the focused cell or gene behind an unlocked reference', why: 'the view\'s `constants` hold it at capture time; a stored configuration does not' }],
    keys: {
        version: number('Version of this configuration format; the normalizer always writes 1.', { integer: true, min: 1, default: 1, plots: 'none', why: 'a version marker of the stored format', label: 'Version' }),
        title: string('Panel title shown in the tile header.', { plots: 'none', why: 'the title names the panel; nothing is computed from it', label: 'Title' }),
        mode: enumOf('How the matrix is drawn: dots (color and size), heatmap (color), or box, violin and swarm (the distribution of each gene, its Color statistic is the "Value").', MODES, { default: 'dots', plots: 'data', rule: 'cellgene.boxes', param: 'mode', label: 'Mode' }),
        cellAxis: dataRef('The groups of cells on the other axis: an obs column or a Cell Grouping panel (`{type: \'cell-group\', key: <panel id>}`). ' +
            'Beside type and key it holds the level choice: ticked, unticked (lists of level ids), fixed (true) and, in old links, levels. Absent: no grouping (every cell in one group).',
            ['obs', cellGroupType()], { role: 'cellAxis', nullable: true, via: 'axis', label: 'Cell groups' }),
        sections: list('The rows of the plot, in order: each entry is a Gene Signature or Gene Table panel shown as its genes, as one row for the whole set, or as both; or a single gene.',
            object('One entry: a section {source, rows, title?} or a single gene {gene}.', {
                source: panelRef('A Gene Signature or Gene Table panel whose genes are the section (panel id).', ['gene-signature', 'gene-table'], { via: 'section' }),
                rows: enumOf('How the section is shown: "genes" one row per gene, "set" one row for the whole set, "both" the genes then the set.', ROWS, { default: 'genes' , plots: 'data', follows: { channels: [{ key: 'color.stat' }, { key: 'size.stat', when: { key: 'mode', is: 'dots' } }], standIn: { rule: 'row.downMean', for: ['mean', 'mean_vs_rest'], whenSourceHas: 'down', except: 'genes' } }, rule: ['row.mean', 'row.mean_vs_rest', 'row.mean_expressing', 'row.sum', 'row.sd', 'row.zscore_mean', 'row.fraction_of_cells', 'row.count', 'row.downMean'] }),
                title: string('Section title; absent is the source panel\'s title.', { plots: 'look' }),
                gene: string('A single gene by name, as an entry of its own (no source, rows or title).', { names: 'var', plots: 'data', rule: ['stat.zscore_mean', 'stat.mean', 'stat.mean_vs_rest', 'stat.fraction_of_cells', 'stat.mean_expressing', 'stat.sum', 'stat.sd'], param: 'gene' })
            }, { open: true }), { default: [], plots: 'data', label: 'Sections' }),
        color: statistic('The statistic drawn as the color of a dot or heatmap cell (the "Value" of a box, violin or swarm).', STATISTIC_IDS, DEFAULT_COLOR, 'Color statistic'),
        size: statistic('The statistic drawn as the size of a dot (dots mode only; z-score mean cannot be shown by size).', SIZE_STATS, DEFAULT_SIZE, 'Size statistic'),
        scale: enumOf('Standardization of the color values: per gene across the groups (var), per group across the genes (group), or z-scores against the groups or against all grouped cells. ' +
            'Stored only when not "none"; z-score scalings are refused when Color is z-score mean.', SCALINGS.filter((s) => s !== 'none'), { nullable: true, family: 'scale', label: 'Scaling' }),
        swap: boolean('Swap the axes: genes on the horizontal axis and groups on the vertical axis. Stored only as true.', { default: false, plots: 'look', label: 'Swap axes' }),
        colorScale: enumOf('The continuous color scale of the Color statistic. Absent: Reds, or RdBu when the color is signed (a z-scored scale or a z-score or difference statistic).', SCALES, { plots: 'look', label: 'Color scale' }),
        reverse: boolean('Reverse the color scale.', { default: false, plots: 'look', label: 'Reverse colors' }),
        limits: pair('Fixed range of the color scale (or of the value axis of a box, violin or swarm).', 'Color limits', 'limits'),
        center: number('Midpoint of a diverging color scale (RdBu, Picnic, Bluered); absent is the data\'s (0 for a signed color).', { nullable: true, plots: 'data', rule: 'cellgene.range', param: 'center', label: 'Color center' }),
        printValues: boolean('Heatmap: print each cell\'s value on it.', { default: false, plots: 'look', label: 'Print values' }),
        printMedians: boolean('Box, violin and swarm: print each median.', { default: false, plots: 'look', label: 'Print medians' }),
        valueScale: enumOf('Box and swarm: "log" draws a logarithmic value axis (only when every value is above 0); absent is linear.', ['log'], { plots: 'look', label: 'Value scale' }),
        valueRef: number('Box, violin and swarm: a reference line drawn at this value.', { offSwitch: 'valueRefOff', nullable: true, plots: 'look', label: 'Reference value' }),
        valueRefOff: boolean('Switches the reference line off while keeping its value; written only as true and only beside a valueRef.', { default: false, plots: 'look', label: 'Reference off' }),
        dotMin: number('Dots: the Size statistic value drawn as the smallest dot; absent is the data\'s smallest.', { nullable: true, plots: 'data', rule: 'cellgene.range', param: 'dot_min', label: 'Dot minimum' }),
        dotMax: number('Dots: the Size statistic value drawn as the largest dot; absent is the data\'s largest.', { nullable: true, plots: 'data', rule: 'cellgene.range', param: 'dot_max', label: 'Dot maximum' }),
        dotSizes: list('Legacy (links from before dots filled their cells): [smallest, largest] dot diameter in px, read until Largest dot is moved. Prefer dotSmallest and dotScale.',
            number('A diameter in px.', { min: 1, max: 40 }), { maxItems: 2, nullable: true, plots: 'look', label: 'Dot sizes' }),
        sortGroups: boolean('Order the groups by their size instead of the grouping\'s order.', { default: false, plots: 'data', rule: 'order.levels', param: 'sort_groups', label: VOCABULARY.cellGene.options.sortGroups }),
        cluster: object('Hierarchical clustering of the rows (genes) and the groups; defaults are scanpy\'s.', {
            genes: enumOf('Cluster the genes: "off", or "sections" (within each section).', GENE_SCOPES, { default: DEFAULT_CLUSTER.genes }),
            groups: enumOf('Cluster the groups: "off", "all" (all factors together) or "first" (within the first factor).', GROUP_SCOPES, { default: DEFAULT_CLUSTER.groups }),
            linkage: enumOf('Linkage method; "ward" forces Euclidean distance.', LINKAGES, { default: DEFAULT_CLUSTER.linkage }),
            distance: enumOf('Distance between rows.', DISTANCES, { default: DEFAULT_CLUSTER.distance }),
            dendrograms: object('Which dendrograms are drawn beside the clustered blocks (an old link stored one true or false for both).', {
                genes: boolean('Draw the genes\' dendrogram.', { default: true }),
                groups: boolean('Draw the groups\' dendrogram.', { default: true })
            }, { default: { genes: true, groups: true } })
        }, { open: true, plots: 'data', rule: 'cellgene.cluster', param: 'cluster', label: 'Clustering' }),
        boxes: enumOf('Box, violin and swarm: what one box holds (gene over groups, group over genes, gene over cells, group over cells). Kept while the mode is dots or heatmap.', BOXES, { default: DEFAULT_BOXES, plots: 'data', rule: 'cellgene.boxes', param: 'boxes', label: 'Box contents' }),
        cells: enumOf('Box, violin and swarm of "gene over cells": "groups" splits the cells by the Groups; absent is every cell in one box per gene. Stored only as "groups".', ['groups'], { plots: 'data', rule: 'cellgene.boxes', param: 'cells', label: 'Cells per box' }),
        cellScore: enumOf('Box, violin and swarm over cells: how a section shown as one row is scored in each cell. Stored only when it is not "mean". The old id "detected" is read as fraction_of_genes.', METHODS, { default: 'mean', family: 'score', label: 'Score of a section' }),
        view: enumOf('"3d" draws the plot as a 3D scene of bars; absent is the flat 2D view. Not for box, violin and swarm.', ['3d'], { plots: 'look', label: 'View' }),
        height: statistic('3D only: the statistic that sets the bars\' height; absent is the same as Color.', STATISTIC_IDS, DEFAULT_COLOR, 'Height statistic'),
        heightLimits: pair('3D only: fixed range of the bars\' height.', 'Height limits', 'height_limits'),
        camera: object('The 3D camera as Plotly stores it; saved when the user turns the scene. Not authored.', {
            eye: object('Camera position.', { x: number('x'), y: number('y'), z: number('z') }),
            center: object('Point looked at.', { x: number('x'), y: number('y'), z: number('z') }),
            up: object('Up direction.', { x: number('x'), y: number('y'), z: number('z') })
        }, { transient: true }),
        id: string('The panel\'s own id, copied into the stored configuration by the panel manager; the panel ignores it. Not authored.', { transient: true }),
        styleDefault: boolean('The plot follows the session\'s Default look until one of its look options is changed; set by the chooser, not authored.', { transient: true }),
        fontModel: number('Marks a configuration saved since Open Sans became the default font (value 2); written by the loader, not authored.', { integer: true, transient: true }),
        viewport2D: object('The zoom of a 2D view as Plotly axis ranges; saved by the panel when the user zooms. Not authored.', {}, { open: true, zoom: true, transient: true }),
        controlsVisible: boolean('Whether the panel\'s control strip is shown.', { transient: true })
    },
    normalizer: { name: 'normalizeCellGene', file: 'static/js/panels/cell-gene/sections.js' }
};
