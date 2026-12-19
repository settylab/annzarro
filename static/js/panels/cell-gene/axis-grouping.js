/**
 * The Cell Grouping that Edit names and order… makes of the Groups row's column (UX 4.4 step 2). The plot's choice of levels moves into the
 * grouping's factor (one place says which are unticked), so the plot's axis then holds none of its own. The plot leaves an unticked group out
 * of its numbers (design-091-cgene-levels D2), which a factor does as `rest: 'exclude'`; its default 'other' would draw them as one more group.
 */
import { normalizeGrouping } from '../../utils/cell-grouping.js';
import { levelFields, levelState } from '../../utils/plot-levels.js';

/**
 * @param {{key: string, unticked?: string[], ticked?: string[], fixed?: boolean, levels?: string[]}} axis - an obs column axis
 * @returns {Object} the normalised recipe, titled by the column
 */
export function groupingOfAxis(axis) {
    const lv = levelState(axis);
    const leaves = lv.unticked.length > 0 || lv.fixed;
    const { recipe } = normalizeGrouping({ partitionings: [{ source: { type: 'obs', key: axis.key }, ...levelFields(axis), ...(leaves ? { rest: 'exclude' } : {}) }] });
    return { ...recipe, title: axis.key };
}
