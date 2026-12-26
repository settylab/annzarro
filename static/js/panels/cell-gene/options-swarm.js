/**
 * Plot options ▸ Swarms (0.9.1 swarm design 1.6): the fields of a Swarm, at the keys `box.swarm`, `box.pointSize`, `box.pointOpacity`
 * and `box.median` (panels/cell-gene/box-config.js cleans them; each is written only off its default). The Box fields that draw a
 * box (Whiskers, Points, Fill opacity, Inner box) are not shown in a Swarm; Width, Point color and Mean marker are shared.
 */
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { ALL_VALUES_MAX } from '../../utils/box-summary.js';
import { cellsKind, groupColoursOn, GROUP_COLOURS_DEFAULT } from './box-config.js';
import { isDistributionMode } from '../../utils/cell-gene-model.js';
import { PALETTES } from '../../utils/palettes.js';

const swarmMode = (config) => !!config && config.mode === 'swarm';

// export-unused-ok: panels/cell-gene/options.js spreads them into its fields
export const SWARM_FIELDS = Object.freeze([
    { id: 'swarmLayout', section: 'panel:box', type: 'select', path: 'box.swarm', label: SWARM_WORDS.layout, dflt: 'auto', when: swarmMode,
        choices: ['auto', 'jitter'].map((v) => [v, SWARM_WORDS.layoutChoice[v]]) },
    { id: 'swarmPointSize', section: 'panel:box', type: 'range', path: 'box.pointSize', label: SWARM_WORDS.pointSize, dflt: 4, min: 2, max: 10, step: 1, when: swarmMode },
    { id: 'swarmPointOpacity', section: 'panel:box', type: 'range', path: 'box.pointOpacity', label: SWARM_WORDS.pointOpacity, dflt: 0.8, min: 0.1, max: 1, step: 0.05, when: swarmMode },
    // the legend of the genes of Gene, over cells split by the Groups (on unless turned off); Group, over cells has the Group legend, on likewise
    { id: 'geneLegend', section: 'legend', type: 'check', path: 'legend.genes', label: SWARM_WORDS.geneLegend, dflt: true, when: (config) => isDistributionMode(config.mode) && geneColoursOn(config) },
    { id: 'swarmMedian', section: 'panel:box', type: 'check', path: 'box.median', label: SWARM_WORDS.median, dflt: true, when: swarmMode }
]);

/**
 * All values as a choice that cannot be taken, with its reason: `env.allValues` is what the plot drawn holds (utils/box-summary.js allValuesOf). It is a
 * Violin's and, over single cells, a Box's; a Box stored with it is drawn as it always was.
 */
// export-unused-ok: options.js asks it for the Points of a Box
export const allValuesOff = (env) => (env && env.allValues && !env.allValues.ok ? { all: SWARM_WORDS.allValuesOff(env.allValues, ALL_VALUES_MAX) } : {});

const POINTS = VOCABULARY.cellGene.box.options;
/** The Points of a Violin: a key of its own, so what a Box was given does not reach it. */
// export-unused-ok: options.js puts it after the Points of a Box
export const VIOLIN_POINTS_FIELD = Object.freeze({ id: 'violinPoints', section: 'panel:box', type: 'select', path: 'box.violinPoints', label: POINTS.points, dflt: 'none',
    when: (config) => !!config && config.mode === 'violin', help: SWARM_WORDS.allValuesHelp(ALL_VALUES_MAX),
    choices: ['none', 'all'].map((v) => [v, POINTS.pointsChoice[v]]), choiceOff: (config, env) => allValuesOff(env) });

// export-unused-ok: the Plot options sections' title reads it (options.js)
export { SWARM_WORDS };

/** The palettes the genes of Gene, over cells may take their colors from (the app's categorical ones; the default first). */
// export-unused-ok: options.js lists them in Values ▾ ▸ Gene colors
export const GENE_PALETTES = Object.freeze([['one', SWARM_WORDS.groupColor], ...Object.keys(PALETTES).map((id) => [id, id === 'default' ? SWARM_WORDS.paletteDefault : id])]);

/**
 * What the dots of a Swarm are coloured by: 'groups' (Gene, over groups: a dot is a group), 'genes' (Group, over genes: a dot is a gene) or null
 * (not a Swarm, turned off, or over cells, where a dot is a cell and takes its box's color).
 */
export const dotColours = (config) => {
    if (!swarmMode(config)) return null;
    const box = config.box || {};
    if (config.boxes === 'group_genes') return box.geneColors === false ? null : 'genes';
    if ((config.boxes || 'gene_groups') === 'gene_groups') return groupColoursOn(box) ? 'groups' : null;
    return null;
};

/** Where the genes can have colors of their own (Values ▾ ▸ Gene colors): Gene, over cells split by the Groups, always; a Swarm of Group, over genes. */
// export-unused-ok: options.js shows Gene colors only then
export const genesColoured = (config) => !!config && ((config.boxes === 'gene_cells' && cellsKind(config) === 'groups') || (config.boxes === 'group_genes' && swarmMode(config)));

/** Whether each gene is in a color of its own now: split Gene, over cells, or the Swarm of Group, over genes with gene colors. */
const geneColoursOn = (config) => !!config && ((config.boxes === 'gene_cells' && cellsKind(config) === 'groups') || dotColours(config) === 'genes');

/** What the category axis carries: 'genes' or 'groups' (Gene, over cells split by the Groups: the groups; unsplit: the genes). */
// export-unused-ok: options.js greys the label field of the axis that is not drawn
export const ticksOf = (config) => (config.boxes === 'group_genes' || (config.boxes === 'gene_cells' && cellsKind(config) === 'groups') ? 'groups' : 'genes');

/** Whether each box has a color of its own (its group's or its gene's), so there is no one Box color; in a Swarm of Gene, over groups, the dots have. */
// export-unused-ok: options.js greys Box color
export const ownColours = (config) => config.boxes === 'group_genes' || config.boxes === 'group_cells' || geneColoursOn(config) || dotColours(config) === 'groups';

/** Whether the legend of the colors the plot draws is shown: on unless turned off (a link that stored it off keeps it off). */
// export-unused-ok: options.js greys the legend's layout fields while it is off
export const legendOn = (config) => {
    const legend = config.legend || {};
    if (config.boxes === 'group_genes') return (dotColours(config) === 'genes' ? legend.genes : legend.groups) !== false;
    if (dotColours(config) === 'groups') return legend.groups !== false;
    return !!ownColours(config) && (config.boxes === 'group_cells' ? legend.groups : legend.genes) !== false;
};

const BOX_LEGEND_LAYOUT = new Set(['legendSpace', 'legendColumns', 'legendMax']);

/**
 * Why Box color, Group legend and the legend column's layout cannot act in Box, Violin and Swarm: '' when the field is live, a reason when it is not,
 * and undefined when the field is not one of these (the caller's own rules apply).
 * @param {string} id
 * @param {Object} config
 * @param {Object} why - VOCABULARY.cellGene.box.options.why
 */
// export-unused-ok: options.js's disabled rule reads it
export function colourReason(id, config, why) {
    const arrangement = config.boxes || 'gene_groups';
    const aggregated = arrangement === 'gene_groups' || arrangement === 'group_genes';
    const kind = dotColours(config);
    if (id === 'boxColor') return ownColours(config) ? (swarmMode(config) && aggregated ? SWARM_WORDS.eachPoint : why.eachColor) : undefined;
    if (BOX_LEGEND_LAYOUT.has(id)) return legendOn(config) ? undefined : why.groupLegendOff;
    if (id !== 'groupLegend') return undefined;
    if (kind === 'genes') return SWARM_WORDS.geneLegendShown;
    return arrangement !== 'group_genes' && arrangement !== 'group_cells' && kind !== 'groups' ? why.oneColor : undefined;
}

/** The `box` after Values ▾ ▸ Gene colors chooses `id`: a palette ('default' is no key), or in Group, over genes `one` (Group color) as `geneColors: false`. */
// export-unused-ok: options.js's Gene colors select
export const geneColorsBox = (box, id) => ({ ...(box || {}), palette: id === 'default' || id === 'one' ? undefined : id, geneColors: id === 'one' ? false : undefined });

/** The `box` after Values ▾ ▸ Group colors is ticked or unticked: stored only off its default. */
// export-unused-ok: options.js's Group colors tick box
export const groupColorsBox = (box, on) => ({ ...(box || {}), groupColors: on === GROUP_COLOURS_DEFAULT ? undefined : on });

/**
 * Show or hide Gene colors and Group colors for the configuration, and set what they read.
 * @param {{geneColors: HTMLElement, groupColors: HTMLElement, controls: Object}} what - the two fields and the `controls` map holding their inputs
 */
// export-unused-ok: options.js's sync of the Values pop-over
export function syncColourControls({ geneColors, groupColors, controls }, config) {
    const box = config.box || {};
    const over = config.boxes === 'group_genes';
    geneColors.hidden = !genesColoured(config);
    controls.geneColors.value = over && box.geneColors === false ? 'one' : box.palette || 'default';
    for (const o of controls.geneColors.options) o.hidden = o.value === 'one' && !over;
    groupColors.hidden = !(swarmMode(config) && (config.boxes || 'gene_groups') === 'gene_groups');
    controls.groupColors.checked = groupColoursOn(box);
}

/** Whether the Group legend is on when a link says nothing: Group, over genes and over cells, and the Swarm of Gene, over groups with group colors. */
// export-unused-ok: options.js's Group legend field
export const groupLegendDefault = (config) => config.boxes === 'group_cells' || config.boxes === 'group_genes' || dotColours(config) === 'groups';
