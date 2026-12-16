/**
 * Descriptor of the Cell Grouping panel (type 'cell-grouping'): its saved configuration is its title and the recipe of
 * utils/cell-grouping.js `normalizeGrouping`, which stores no default, keeps unknown fields and reads (never writes) the
 * retired `offered`, `layers`, `keep` and a group's `off` (moved to `visible`). Hand-written; read by the schema generator.
 */
import { string, number, boolean, enumOf, list, object, factor } from './vocabulary.js';
import { SCORE_TYPE } from '../../utils/score-source.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { GROUPING_PROFILE } from '../../utils/binning.js';
import { binningOf, factorKeys } from './factor.js';
import { SMALL_MODES } from '../../utils/cell-grouping.js';
import { KNOWN_RULES } from '../../utils/order-schema.js';
import { MODES as VISIBLE_MODES } from '../../utils/group-visible.js';
import { CELL_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { TABLE_TYPE } from '../../utils/grouping-entry.js';

const SOURCE_TYPES = [...CELL_BUILT_IN_TYPES, TABLE_TYPE, SCORE_TYPE, cellGroupType()];

const groupKey = list('A group key: the level ids of the group, one per factor, in factor order (for example ["c:T cell"]).', string('A level id, such as "c:T cell", "bin:0", "@other", "@na" or "@zero".'));

const source = factor('The column or value the factor is made from: {type, key, column?, layer?}. type obs: an obs column (key); obsm: one dimension of an embedding (key, column); obsp: a cell-cell graph row (key, column = the cell); layer: one gene (column) read from a layer (key); table: a Cell Table panel id (key) as in/out of its filter; gene-score: a Gene Signature or Gene Table panel id (key) scored with a method (column) read from a layer (layer); cell-group: another Cell Grouping panel id (key).', { slots: SOURCE_TYPES, role: 'group-by', via: 'partitioning' });

const binning = binningOf({ outside: ['clamp'], outsideDoc: 'What happens to values beyond the range: clamp them into the end bins. A grouping does not accept exclude (it is dropped with a problem).',
    edgesFrom: GROUPING_PROFILE.edgesDefault });

const partitioning = object('One factor of the grouping: a source cut into levels. The groups are the combinations of the levels of all factors.', {
    source,
    ...factorKeys(binning),
    order: object('The order of this factor’s levels, a rule only. Not allowed on a binned factor (its bins are ascending).', {
        by: enumOf('The rule: size (by cell count) or name. A rule this build does not know is kept and read as the default order.', KNOWN_RULES, { plots: 'data', rule: 'order.levels', param: 'factor_by' }),
        reverse: boolean('Reverse the rule. Written only when true.', { default: false , plots: 'data', rule: 'order.levels', param: 'factor_reverse' })
    })
});

// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const descriptor = {
    type: 'cell-grouping',
    label: 'Cell Grouping',
    summary: 'A named set of cell groups: one or more factors (an obs column, a binned embedding dimension, a gene, a table filter, a score or another grouping), each cut into levels, whose combinations are the groups other panels color, split and compare by.',
    look: null,
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'cells',
    // which rules make each part of a plot, in the order they apply (rules.js; design-0100-one-source.md 5.2)
    // empty lists are aspects that carry a reference or no rule (design-0100-plot-spec.md section 4)
    aspects: { factor: [{ family: 'binning' }], groups: ['groups.build'], stat: [{ family: 'group' }], look: ['order.levels'] },
    defaultTitle: 'Grouping 1',
    keys: {
        id: string('The panel id (cell-grouping-<n>); other panels refer to this grouping by it. Kept when a panel is reopened.', { plots: 'none', why: 'the id names the panel; a panel that refers to it holds the reference, which is its own data edge', label: 'Panel id' }),
        title: string('The panel title, also the grouping’s name wherever another panel lists it.', { plots: 'none', why: 'the title names the panel; nothing is computed from it', label: 'Title' }),
        controlsVisible: boolean('Whether the panel’s controls strip is shown (read by the layout, not by the recipe).', { default: true, plots: 'none', why: 'whether the controls strip is shown; a layout setting', label: 'Controls visible' }),
        version: number('Version of the recipe schema; a newer one is kept as it is and reported.', { integer: true, min: 1, default: 1, plots: 'none', why: 'a version marker of the stored format', label: 'Schema version' }),
        partitionings: list('The factors, in order; the group key lists one level id per factor in this order. At most 8 by default (the site limit limits.partitionings).', partitioning, { default: [], plots: 'data', label: 'Factors' }),
        separator: string('Text between the level names in a group’s generated name.', { default: ' | ', plots: 'data', rule: 'groups.build', param: 'separator', label: 'Name separator' }),
        small: object('The small-groups rule.', {
            threshold: number('A group with fewer cells than this is small.', { integer: true, min: 1, default: 10 }),
            mode: enumOf('What happens to small groups: keep them, collect them into one group (@small) or hide them.', SMALL_MODES, { default: 'keep' })
        }, { default: { threshold: 10, mode: 'keep' }, plots: 'data', rule: 'groups.build', param: 'small', label: 'Small groups' }),
        detect_above: number('The Expressed above threshold in data units: a cell counts a gene as detected when its value is above this (for the fraction-of-cells statistics).', { min: 0, default: 0, plots: 'data', rule: ['stat.fraction_of_cells', 'stat.mean_expressing'], param: 'detect_above', label: 'Expressed above' }),
        clip: number('Clip of the z-score mean (an absolute value above 0), or null for no clip.', { min: 0, nullable: true, default: 10, plots: 'data', rule: 'stat.zscore_mean', param: 'clip', label: 'Z-score clip' }),
        colors: object('How the groups are coloured.', {
            by: number('Index (from 0) of the factor whose colors the groups take; absent or "own": the grouping’s own palette.', { integer: true, min: 0 }),
            palette: string('Name of the palette for the grouping’s own colors.')
        }, { plots: 'look', label: 'Group colors' }),
        groupOverrides: list('What the user set for single groups: a name, color or key per group; an entry that holds none of label, color or key is dropped. One entry per key (the last wins).', object('One group’s settings.', {
            name: string('The group’s generated name (its level labels joined by the separator); required. Matches only while a group of that name exists, unless `key` is set.'),
            label: string('The name to show for the group.'),
            color: string('The group’s color as a CSS color (hex, rgb(), hsl() or a name).'),
            key: groupKey
        }), { default: [], plots: 'look', label: 'Group overrides' }),
        visible: object('Which groups are shown. Absent: every group.', {
            mode: enumOf('except: the groups in `keys` are off and all others on; only: the groups in `keys` are on and all others off (a new group too).', VISIBLE_MODES),
            keys: list('Group keys.', groupKey)
        }, { plots: 'data', rule: 'groups.build', param: 'visible', label: 'Visible groups' }),
        order: object('The order of the final groups, a display field (not in the hash); the Cell-Gene Plot takes it as the base order of its groups.', {
            by: enumOf('The rule: size or name. A rule this build does not know is kept and read as the default order.', KNOWN_RULES),
            reverse: boolean('Reverse the rule. Written only when true.', { default: false }),
            mode: enumOf('manual: the anchors apply; absent: the rule alone and the anchors are inactive. Dropped when there is no anchor.', ['manual']),
            anchors: list('Groups the user moved or froze; every other group follows the rule. One anchor per group key (the last wins).', object('One anchor.', {
                key: groupKey,
                after: list('The key of the group this one follows, or null to be first. Exclusive with `last`.', string('A level id.'), { nullable: true }),
                last: boolean('True: the group goes last. Exclusive with `after`.'),
                pin: boolean('Keep the group at this place when the rule would move it.', { default: false })
            }))
        }, { plots: 'data', rule: 'order.levels', param: 'group_order', label: 'Group order' })
    },
    normalizer: { name: 'normalizeGrouping', file: 'static/js/utils/cell-grouping.js' }
};
