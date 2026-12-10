/**
 * Plot Options ▸ Swarms (0.9.1 swarm design 1.6): the fields of a Swarm, at the keys `box.swarm`, `box.pointSize`, `box.pointOpacity`
 * and `box.median` (panels/cell-gene/box-config.js cleans them; each is written only off its default). The Box fields that draw a
 * box (Whiskers, Points, Fill opacity, Inner box) are not shown in a Swarm; Width, Point color and Mean marker are shared.
 */
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';
import { cellsKind } from './box-config.js';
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

// export-unused-ok: the Plot Options sections' title reads it (options.js)
export { SWARM_WORDS };

/** The palettes the genes of Gene, over cells may take their colors from (the app's categorical ones; the default first). */
// export-unused-ok: options.js lists them in Values ▾ ▸ Gene colors
export const GENE_PALETTES = Object.freeze([['one', SWARM_WORDS.oneColor], ...Object.keys(PALETTES).map((id) => [id, id === 'default' ? SWARM_WORDS.paletteDefault : id])]);

/** Where the genes can have colors of their own (Values ▾ ▸ Gene colors): Gene, over cells split by the Groups, always; Gene, over groups by choice. */
// export-unused-ok: options.js shows Gene colors only then
export const genesColoured = (config) => !!config && ((config.boxes === 'gene_cells' && cellsKind(config) === 'groups') || (config.boxes || 'gene_groups') === 'gene_groups');

/** Whether each gene is in a color of its own now: split Gene, over cells, or Gene, over groups with a palette chosen. */
export const geneColoursOn = (config) => !!config && ((config.boxes === 'gene_cells' && cellsKind(config) === 'groups') || ((config.boxes || 'gene_groups') === 'gene_groups' && !!(config.box && config.box.palette)));

/** What the category axis carries: 'genes' or 'groups' (Gene, over cells split by the Groups: the groups; unsplit: the genes). */
// export-unused-ok: options.js greys the label field of the axis that is not drawn
export const ticksOf = (config) => (config.boxes === 'group_genes' || (config.boxes === 'gene_cells' && cellsKind(config) === 'groups') ? 'groups' : 'genes');

/** Whether each box has a color of its own (its group's or its gene's), so there is no one Box color. */
// export-unused-ok: options.js greys Box color
export const ownColours = (config) => config.boxes === 'group_genes' || config.boxes === 'group_cells' || geneColoursOn(config);

/** Whether the legend of boxes with their own colors is drawn: the Group legend is off by default in Group, over genes, on in the cell entries. */
// export-unused-ok: options.js greys the legend's layout fields while it is off
export const legendOn = (config) => (config.boxes === 'group_genes' ? !!(config.legend && config.legend.groups === true)
    : !!ownColours(config) && !(config.legend && (config.boxes === 'group_cells' ? config.legend.groups : config.legend.genes) === false));
