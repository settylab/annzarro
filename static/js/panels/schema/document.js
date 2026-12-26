/**
 * The grammar of a panel set document, outside the panels: the envelope (`name`, `description`, `view`), the view's own
 * keys, the layout (hierarchy nodes, control state), `constants` and `subset`. Hand-written in the descriptors'
 * vocabulary (vocabulary.js); scripts/gen-panel-schema.mjs copies it into panel-schema.json. The panels' configs are
 * in the descriptors of the same folder.
 *
 * Grammar attributes beyond the vocabulary's (the rules `check` tier 0 holds a layout to): `pattern`, `minItems`, `sameLengthAs` (another key of the
 * same object), `sumsTo`, `exclusiveMin`, `topLevelOnly`.
 *
 * Sources of each part: utils/deeplink.js `normalizeView` (the view's keys), utils/layout-tree.js (the nodes),
 * utils/subset.js (the subset and its limits), annzarro/core/dataset_panel_sets.py `clean_set` (the envelope).
 */
import { string, number, boolean, enumOf, list, object } from './vocabulary.js';
import { SUBSET_OPS, MAX_NEEDLE, MAX_GROUP_DEPTH, MAX_CONDITIONS, MAX_SEED, MAX_SPEC_CHARS } from '../../utils/subset.js';
import { ALL_VALUES_MAX } from '../../utils/box-summary.js';
import { VIEW_SCHEMA_VERSION } from '../../utils/deeplink.js';

/** The name and description limits of a set (annzarro/core/dataset_panel_sets.py MAX_NAME_CHARS; the description is 2000 characters). */
const NAME_MAX = 100;
const DESCRIPTION_MAX = 2000;
/** The most open panels `check` accepts without a warning (design 0.10.0; no code limit exists: a set with more still opens). */
const OPEN_PANELS_WARN = 24;

const condition = object('One condition on an obs column.', {
    col: string('The obs column name.'),
    op: enumOf('The operator; `in` and `not_in` take `values`, the text operators `value` (case-insensitive), `between` takes `value: [low, high]`, `empty` and `not_empty` take nothing.',
        SUBSET_OPS.map((o) => o.op)),
    values: list('For `in` and `not_in`: the labels.', string('A label.')),
    value: string('For the text operators a text of at most 200 characters; for the number operators a number; for `between` [low, high].', { maxLength: MAX_NEEDLE, accepts: ['number', 'list'] }),
    as: enumOf('For a number operator on a column of texts: reads its texts as numbers; a text that is none passes no condition.', ['number'])
});

const group = object('A group of conditions: `any` (OR) or `all` (AND), nested at most 2 deep.', {
    any: list('Conditions joined by OR.', condition),
    all: list('Conditions joined by AND.', condition)
});

const SUBSET = object('The cells every panel shows. `null` means every cell, absent means the default of the site. Leave `subset` out unless changing the cells shown is the point: a set with a filter changes the cells every panel shows, and the filter the user keeps for other datasets, when it is opened.', {
    n: number('How many cells; null for every cell passing `where`.', { integer: true, min: 1, nullable: true }),
    seed: number('The random seed of the sample.', { integer: true, min: 0, max: MAX_SEED, default: 0 }),
    balance: string('An obs column to sample evenly across (needs `n`).'),
    where: list('Conditions on obs columns, joined by AND.', group, { maxItems: MAX_CONDITIONS }),
    part: number('Which disjoint part of the sample, counted from 0.', { integer: true, min: 0, default: 0 })
}, { nullable: true });

const PANE = object('One pane of a split.', {
    percentage: number('Share of the split, in percent; the panes of a split sum to 100.', { min: 0, exclusiveMin: true, max: 100 }),
    controlsVisible: boolean('Whether the pane\'s controls are shown.')
});

/** A panel id: the characters the drawing store accepts in a file name, at most 128 (annzarro/agent/check.py PANEL_ID_MAX; a test holds them equal). */
const PANEL_ID_PATTERN = '^[A-Za-z0-9_.:-]+$';
const PANEL_ID_MAX = 128;

const NODE_KEYS = {
    type: enumOf('The node kind.', ['tile', 'split', 'selector']),
    id: string('Tile: the panel id; its prefix before the last dash is the panel type (`cell-plot-a` is a Cell Plot).', { pattern: PANEL_ID_PATTERN, maxLength: PANEL_ID_MAX }),
    controlsVisible: boolean('Tile: whether the panel\'s controls are shown.'),
    height: number('Top-level tile or split: the row\'s height in px.', { min: 1, topLevelOnly: true }),
    direction: enumOf('Split: `horizontal` is side by side, `vertical` stacked.', ['horizontal', 'vertical']),
    panes: list('Split: one per child; the percentages sum to 100.', PANE, { sameLengthAs: 'children', sumsTo: 100 }),
    children: list('Split: two or more nodes, the panes in order.', object('A tile or a split (the same keys, to any depth).', {}, { open: true }), { minItems: 2 })
};

// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const documentGrammar = Object.freeze({
    envelope: object('The panel set file.', {
        name: string('The set\'s name.', { maxLength: NAME_MAX, label: 'Name' }),
        description: string('What the set shows, in a few sentences for the person who opens it.', { maxLength: DESCRIPTION_MAX, label: 'Description' }),
        timestamp: string('When it was saved (ISO 8601); written by the app.', { transient: true }),
        dataset: string('The dataset the set was saved on, as the app wrote it into a downloaded file; a stored set never carries it (`clean_set` drops it).', { transient: true }),
        datasetName: string('The dataset\'s name, as the app wrote it into a downloaded file; dropped on storing.', { transient: true }),
        datasetAbs: string('The dataset\'s absolute location; the app never writes it into a shared file and storing drops it.', { transient: true }),
        constants: object('The pre-0.4 place of `view.constants`.', {}, { open: true, transient: true }),
        panelConfigs: object('The pre-0.4 flat form of the panels (`view.layout.panelConfigs` replaces it; `check` reads it and says so).', {}, { open: true, transient: true }),
        view: object('The view: what opens.', {}, { open: true, label: 'View' }),
        styleOnly: boolean('A set that holds a plot style only.', { transient: true })
    }),
    view: object('The view of a panel set or a share link.', {
        v: number('The schema version: 1, or 2 when a split holds three or more children.', { integer: true, min: 1, max: VIEW_SCHEMA_VERSION, default: 1, label: 'Schema version' }),
        constants: object('Global focus state, all optional.', {
            focusedGene: string('The focused gene, by var name.', { names: 'var', label: 'Focused gene' }),
            focusedCell: string('The focused cell, by obs name.', { names: 'obs', label: 'Focused cell' }),
            taxonomyId: string('The NCBI taxonomy id the gene-level services use, e.g. "9606" human, "10090" mouse.', { label: 'Species' }),
            cellRows: object('A hint: dataset rows of the focused and locked cells, by name.', {}, { open: true, transient: true })
        }, { label: 'Global focus' }),
        subset: { ...SUBSET, plots: 'data', rule: 'subset.rank', label: 'Cells shown' },
        sessionStyles: object('The session\'s default plot style, per plot kind: only the options that differ from the built-in look.', {}, { open: true, label: 'Session styles' }),
        layout: object('The layout tree.', {
            v: number('The layout version.', { integer: true, min: 1, default: 1 }),
            hierarchy: list('A forest of tile, split and selector nodes.', object('A node.', NODE_KEYS)),
            controlState: object('Per panel id: whether its controls are shown.', {}, { open: true }),
            panelConfigs: object('Per panel id: its configuration; see the panel types.', {}, { open: true })
        }, { label: 'Layout' }),
        store: object('The store it was saved on; written by the app, never by an author.', {}, { open: true, transient: true }),
        annzarro: string('The version that saved it; written by the app.', { transient: true }),
        panels: list('The legacy flat panel list; `layout` wins when both are present.', object('A panel.', {}, { open: true }), { transient: true })
    }),
    limits: Object.freeze({
        setBytes: 1024 * 1024, setDepth: 64, nameChars: NAME_MAX, descriptionChars: DESCRIPTION_MAX,
        subsetSpecChars: MAX_SPEC_CHARS, subsetGroupDepth: MAX_GROUP_DEPTH, subsetConditions: MAX_CONDITIONS, openPanelsWarn: OPEN_PANELS_WARN, allValuesPoints: ALL_VALUES_MAX
    })
});
