/**
 * Descriptor of the Cell Grouping panel (type 'cell-grouping'): its saved configuration is its title and the recipe of
 * utils/cell-grouping.js `normalizeGrouping`, which stores no default, keeps unknown fields and reads (never writes) the
 * retired `offered`, `layers`, `keep` and a group's `off` (moved to `visible`). Hand-written; read by the schema generator.
 */
import { string, number, boolean, enumOf, list, object, factor } from './vocabulary.js';
import { SCORE_TYPE } from '../../utils/score-source.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { BINNING_METHODS, BINS_MIN, BINS_MAX, DEFAULT_BINS, DEFAULT_METHOD, EDGES_FROM, EDGES_WITHIN, GROUPING_PROFILE } from '../../utils/binning.js';
import { SMALL_MODES, REST_VALUES } from '../../utils/cell-grouping.js';
import { KNOWN_RULES } from '../../utils/order-schema.js';
import { MODES as VISIBLE_MODES } from '../../utils/group-visible.js';
import { CELL_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { TABLE_TYPE } from '../../utils/grouping-entry.js';

const SOURCE_TYPES = [...CELL_BUILT_IN_TYPES, TABLE_TYPE, SCORE_TYPE, cellGroupType()];

const groupKey = list('A group key: the level ids of the group, one per factor, in factor order (for example ["c:T cell"]).', string('A level id, such as "c:T cell", "bin:0", "@other", "@na" or "@zero".'));

const source = factor('The column or value the factor is made from: {type, key, column?, layer?}. type obs: an obs column (key); obsm: one dimension of an embedding (key, column); obsp: a cell-cell graph row (key, column = the cell); layer: one gene (column) read from a layer (key); table: a Cell Table panel id (key) as in/out of its filter; gene-score: a Gene Signature or Gene Table panel id (key) scored with a method (column) read from a layer (layer); cell-group: another Cell Grouping panel id (key).', { slots: SOURCE_TYPES, role: 'group-by' });

const binning = object('How a numeric source is cut into bins. A field at its default is left out when stored.', {
    method: enumOf('How the bins are made: equal_count (equal numbers of cells), equal_width, log, manual (thresholds), categories (one bin per distinct value).', BINNING_METHODS, { default: DEFAULT_METHOD }),
    bins: number('Number of bins for equal_count (default 4), equal_width (10) or log (10).', { integer: true, min: BINS_MIN, max: BINS_MAX, defaultNote: `${Object.entries(DEFAULT_BINS).map(([m, n]) => `${m} ${n}`).join(', ')}` }),
    thresholds: list('For method manual: the bin edges, sorted ascending without duplicates (required for manual, at least one).', number('One edge.')),
    zero_bin: boolean('Put exact zeros in their own first bin (level @zero). Ignored for categories.', { default: false }),
    range: list('For equal_width and log: [low, high] with either side null for automatic. Low must be below high, and above 0 for log.', number('A bound, or null for automatic.', { nullable: true })),
    outside: enumOf('What happens to values beyond the range: clamp them into the end bins. A grouping does not accept exclude (it is dropped with a problem).', ['clamp'], { default: 'clamp' }),
    edges_from: enumOf('Compute the edges from all cells or from the cells shown (the cell subset). Not for manual.', EDGES_FROM, { default: GROUPING_PROFILE.edgesDefault }),
    edges_within: enumOf('kept: take the edges only among the cells that the factors above this one keep. For equal_count, equal_width and log.', EDGES_WITHIN, { default: EDGES_WITHIN[0] })
});

const factorColors = object('How the factor is coloured; the colours of the groups are drawn from these.', {
    palette: string('Name of a palette (a built-in one or one stored with the dataset).'),
    overrides: object('Level id to CSS colour, for single levels.', {}, { open: true }),
    start: number('The colour of the default palette that the first level takes, so that factors do not repeat each other’s colours. Chosen by the app when a factor is added.', { integer: true, min: 0, max: 63, default: 0 })
});

const partitioning = object('One factor of the grouping: a source cut into levels. The groups are the combinations of the levels of all factors.', {
    source,
    unticked: list('Level ids the user turned off for this factor; every other level, a later one too, is on.', string('A level id.')),
    ticked: list('Level ids the user turned on; with `fixed` true the levels in neither list are off, otherwise on. Beside `levels` it wins.', string('A level id.')),
    fixed: boolean('True: levels in neither `ticked` nor `unticked` start off (a fixed list). Written only when true.', { default: false }),
    levels: list('An older link’s kept list of level ids, read as a fixed list of ticked levels. Prefer `ticked` with `fixed`.', string('A level id.')),
    rest: enumOf('What the levels that are not kept become: other (one group @other) or exclude (their cells are left out).', REST_VALUES, { default: 'other' }),
    labels: object('Level id to the display name the user gave that level.', {}, { open: true }),
    binning,
    colors: factorColors,
    order: object('The order of this factor’s levels, a rule only. Not allowed on a binned factor (its bins are ascending).', {
        by: enumOf('The rule: size (by cell count) or name. A rule this build does not know is kept and read as the default order.', KNOWN_RULES),
        reverse: boolean('Reverse the rule. Written only when true.', { default: false })
    })
});

// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const descriptor = {
    type: 'cell-grouping',
    label: 'Cell Grouping',
    summary: 'A named set of cell groups: one or more factors (an obs column, a binned embedding dimension, a gene, a table filter, a score or another grouping), each cut into levels, whose combinations are the groups other panels color, split and compare by.',
    look: null,
    keys: {
        id: string('The panel id (cell-grouping-<n>); other panels refer to this grouping by it. Kept when a panel is reopened.'),
        title: string('The panel title, also the grouping’s name wherever another panel lists it.'),
        controlsVisible: boolean('Whether the panel’s controls strip is shown (read by the layout, not by the recipe).', { default: true }),
        version: number('Version of the recipe schema; a newer one is kept as it is and reported.', { integer: true, min: 1, default: 1 }),
        partitionings: list('The factors, in order; the group key lists one level id per factor in this order. At most 8 by default (the site limit limits.partitionings).', partitioning, { default: [] }),
        separator: string('Text between the level names in a group’s generated name.', { default: ' | ' }),
        small: object('The small-groups rule.', {
            threshold: number('A group with fewer cells than this is small.', { integer: true, min: 1, default: 10 }),
            mode: enumOf('What happens to small groups: keep them, collect them into one group (@small) or hide them.', SMALL_MODES, { default: 'keep' })
        }, { default: { threshold: 10, mode: 'keep' } }),
        detect_above: number('The Expressed above threshold in data units: a cell counts a gene as detected when its value is above this (for the fraction-of-cells statistics).', { min: 0, default: 0 }),
        clip: number('Clip of the z-score mean (an absolute value above 0), or null for no clip.', { min: 0, nullable: true, default: 10 }),
        colors: object('How the groups are coloured.', {
            by: number('Index (from 0) of the factor whose colors the groups take; absent or "own": the grouping’s own palette.', { integer: true, min: 0 }),
            palette: string('Name of the palette for the grouping’s own colors.')
        }),
        groupOverrides: list('What the user set for single groups: a name, color or key per group; an entry that holds none of label, color or key is dropped. One entry per key (the last wins).', object('One group’s settings.', {
            name: string('The group’s generated name (its level labels joined by the separator); required. Matches only while a group of that name exists, unless `key` is set.'),
            label: string('The name to show for the group.'),
            color: string('The group’s color as a CSS color (hex, rgb(), hsl() or a name).'),
            key: groupKey
        }), { default: [] }),
        visible: object('Which groups are shown. Absent: every group.', {
            mode: enumOf('except: the groups in `keys` are off and all others on; only: the groups in `keys` are on and all others off (a new group too).', VISIBLE_MODES),
            keys: list('Group keys.', groupKey)
        }),
        order: object('The order of the final groups, a display field (not in the hash).', {
            by: enumOf('The rule: size or name. A rule this build does not know is kept and read as the default order.', KNOWN_RULES),
            reverse: boolean('Reverse the rule. Written only when true.', { default: false }),
            mode: enumOf('manual: the anchors apply; absent: the rule alone and the anchors are inactive. Dropped when there is no anchor.', ['manual']),
            anchors: list('Groups the user moved or froze; every other group follows the rule. One anchor per group key (the last wins).', object('One anchor.', {
                key: groupKey,
                after: list('The key of the group this one follows, or null to be first. Exclusive with `last`.', string('A level id.'), { nullable: true }),
                last: boolean('True: the group goes last. Exclusive with `after`.'),
                pin: boolean('Keep the group at this place when the rule would move it.', { default: false })
            }))
        })
    },
    normalizer: { name: 'normalizeGrouping', file: 'static/js/utils/cell-grouping.js' }
};
