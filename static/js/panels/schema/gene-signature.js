/**
 * Descriptor of the Gene Signature panel (type 'gene-signature'): its saved configuration is its title and the recipe
 * the score route takes (utils/gene-signature.js `normalizeRecipe` + `storedRecipe`). The retired `offered` and `layers`
 * of links made before decision 31 are read (for the method and layer they meant) and never written, so are not declared.
 * Hand-written; read by the schema generator.
 */
import { string, number, boolean, enumOf, list, object } from './vocabulary.js';
import {
    METHODS, DEFAULT_METHOD, DEFAULT_INPUT, DEFAULT_CLIP, DEFAULT_BINS, DEFAULT_CONTROLS, BINS_RANGE, CONTROLS_RANGE, MAX_SEED, DOWN_WEIGHTS, DEFAULT_DOWN_WEIGHT
} from '../../utils/signature-options.js';
import { RECIPE_VERSION } from '../../utils/gene-signature.js';

// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const descriptor = {
    type: 'gene-signature',
    label: 'Gene Signature',
    summary: 'A named list of genes (optionally with down genes) and a recipe for scoring them per cell; other panels color, group and filter by the score or by the gene list.',
    look: null,
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'cells',
    // which rules make each part of a plot, in the order they apply (rules.js; design-0100-one-source.md 5.2)
    aspects: { genes: ['signature.genes'], score: [{ family: 'score' }] },
    defaultTitle: 'Gene Signature',
    keys: {
        id: string('The panel id (gene-signature-<n>); other panels refer to this signature by it. Kept when a panel is reopened.', { plots: 'none', why: 'the id names the panel; a panel that refers to it holds the reference, which is its own data edge', label: 'Panel id' }),
        title: string('The signature’s name, shown wherever another panel lists it.', { plots: 'none', why: 'the title names the panel; nothing is computed from it', label: 'Title' }),
        controlsVisible: boolean('Whether the panel’s controls strip is shown (read by the layout).', { default: true, plots: 'none', why: 'whether the controls strip is shown; a layout setting', label: 'Controls visible' }),
        genes: list('The up genes, by name as in the dataset’s var index. Stored sorted by code point without duplicates or empty names; a gene also in `down` counts as up.', string('A gene name.'), { default: [], plots: 'data', rule: 'signature.genes', param: 'genes', label: 'Up genes' }),
        down: list('The down genes, which count negatively in the score (only for z-score mean, mean and control-adjusted). Same form as `genes`.', string('A gene name.'), { default: [], plots: 'data', rule: 'signature.genes', param: 'down', label: 'Down genes' }),
        directions: boolean('Whether the panel’s Up/Down switch is on. Written only when true; on whenever `down` is not empty.', { default: false, plots: 'none', why: 'the Up/Down switch of the panel; `down` decides the score', label: 'Up/down switch' }),
        down_weight: enumOf('How down genes weigh in the z-score mean and the mean: gene (each gene equally, averaged over all genes) or side (each side equally). Written only when side.', DOWN_WEIGHTS, { default: DEFAULT_DOWN_WEIGHT, plots: 'data', rule: ['score.zscore_mean', 'score.mean', 'score.control_adjusted'], param: 'down_weight', label: 'Down weighting' }),
        method: enumOf('How the genes are aggregated into a score. The old id "detected" is read as fraction_of_genes.', METHODS, { default: DEFAULT_METHOD, family: 'score', label: 'Scoring method' }),
        input: string('The layer the score is read from (a layer name of the dataset; X is the main matrix).', { default: DEFAULT_INPUT, plots: 'data', rule: ['score.zscore_mean', 'score.mean', 'score.sum', 'score.control_adjusted', 'score.fraction_of_genes', 'score.fraction_of_total'], param: 'input', label: 'Input layer' }),
        clip: number('Z-score mean only: z-scores are cut at plus and minus this value (above 0); null for no clip.', { min: 0, nullable: true, default: DEFAULT_CLIP, plots: 'data', rule: 'score.zscore_mean', param: 'clip', label: 'Z-score clip' }),
        seed: number('Control-adjusted only: the seed for choosing control genes (a whole number from 0); null reads as 0.', { integer: true, min: 0, max: MAX_SEED, nullable: true, default: null, plots: 'data', rule: 'score.control_adjusted', param: 'seed', label: 'Random seed' }),
        bins: number('Control-adjusted only: the number of expression bins the control genes are matched within.', { integer: true, min: BINS_RANGE[0], max: BINS_RANGE[1], default: DEFAULT_BINS, plots: 'data', rule: 'score.control_adjusted', param: 'bins', label: 'Expression bins' }),
        controls: number('Control-adjusted only: control genes drawn per signature gene.', { integer: true, min: CONTROLS_RANGE[0], max: CONTROLS_RANGE[1], default: DEFAULT_CONTROLS, plots: 'data', rule: 'score.control_adjusted', param: 'controls', label: 'Control genes' }),
        detect_above: number('Fraction of genes only: a gene counts as detected in a cell when its value is above this (0 or more).', { min: 0, default: 0, plots: 'data', rule: 'score.fraction_of_genes', param: 'detect_above', label: 'Expression threshold' }),
        methods: list('Reserved for custom methods of a later version: kept as stored, read by nothing and sent to nothing. Never write it.', object('A custom method.', {}, { open: true }), { transient: true }),
        version: number('Version of the recipe (the score algorithm’s version).', { integer: true, min: 1, default: RECIPE_VERSION, plots: 'none', why: 'a version marker of the stored format', label: 'Recipe version' })
    },
    normalizer: { name: 'normalizeRecipe', file: 'static/js/utils/gene-signature.js' }
};
