import { list, string, object, number, enumOf } from './vocabulary.js';
import { GENE_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { tableKeys } from './table-common.js';
import { METHODS, DEFAULT_CLIP, DEFAULT_BINS, DEFAULT_CONTROLS, BINS_RANGE, CONTROLS_RANGE, MAX_SEED } from '../../utils/signature-options.js';

const COLUMN_SLOTS = GENE_BUILT_IN_TYPES;

/** How this table's gene score is computed (a gene table stores only what differs from the defaults). */
const SCORE_OPTIONS = object('How the table\'s gene score is computed; stored only when not at the defaults. The genes are never stored: they are the rows passing the filter.', {
    input: string('The layer the score reads; `X` is the main matrix.'),
    method: enumOf('The scoring method.', METHODS),
    clip: number('zscore_mean: clip z-scores at plus and minus this value; null: no clip.', { min: 0, nullable: true }),
    seed: number('control_adjusted: the random seed.', { integer: true, min: 0, max: MAX_SEED }),
    bins: number('control_adjusted: expression bins for the control genes.', { integer: true, min: BINS_RANGE[0], max: BINS_RANGE[1] }),
    controls: number('control_adjusted: control genes per signature gene.', { integer: true, min: CONTROLS_RANGE[0], max: CONTROLS_RANGE[1] }),
    detect_above: number('fraction_of_genes: a gene counts as expressed above this value.', { min: 0 }),
    methods: list('Reserved for custom methods; kept as stored, read by nothing.', object('A custom method.', {}, { open: true }), { transient: true }),
    offered: list('Retired: the methods the menu offered.', string('A method.'), { transient: true }),
    layers: list('Retired: the layers the menu offered.', string('A layer.'), { transient: true })
}, { default: null, nullable: true, defaultNote: `defaults: clip ${DEFAULT_CLIP}, bins ${DEFAULT_BINS}, controls ${DEFAULT_CONTROLS}`, label: 'Score options' });

/** The Gene Table's descriptor; the defaults are those of panels/gene-table.js `_settings`. */
export const descriptor = Object.freeze({
    type: 'gene-table',
    label: 'Gene Table',
    summary: 'A table of genes with extra columns (var, layer values, group statistics) and a filter; plots can show only its rows with `tableFilter`, and its rows can feed a Gene Set Analysis or a score.',
    look: null,
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'genes',
    defaultTitle: 'Gene Table',
    notCaptured: [{ what: 'the sort order', why: 'the page keeps it; a stored configuration does not' }],
    columnRole: 'column',
    keys: Object.freeze({
        ...tableKeys(COLUMN_SLOTS),
        filteredGenes: list('The genes passing the filter, read when saved; written by the app.', string('A gene name.'), { default: null, nullable: true, transient: true, holds: 'names' }),
        scoreOptions: SCORE_OPTIONS
    })
});
