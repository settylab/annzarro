/**
 * A Cell Grouping made from one input of a Count Plot, beside the plot (UX 4.1, design "one binning editor" C1). A column of
 * categories is switched to the grouping in the same undo step; a binned input is not (the plot would stop being a histogram, and a
 * binned Color by would lose its continuous scale), so the message offers "Use it for X" and the plot stays as it is.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { EDITOR_WORDS } from '../../utils/vocabulary-binning.js';
import { sourceName } from '../../utils/cell-grouping.js';
import { groupingFromInput } from './save-grouping.js';

const C = VOCABULARY.countPlot;
const V_ORDER = VOCABULARY.order;
const G = EDITOR_WORDS.grouping;

/**
 * @param {string} field - 'x', 'y' or 'split'
 * @param {Object} o
 * @param {Object} o.config - the plot's config
 * @param {string} o.id - the plot's id
 * @param {{isNumeric: Function}} o.page
 * @param {Object} o.panels - the panel manager
 * @param {string} o.groupingType - the panel type of a grouping
 * @param {string} o.groupType - the source type of a grouping's groups
 * @param {(source: Object) => (string|undefined)} o.titleOf
 * @param {(next: Object, label: string) => void} o.commit
 * @param {?{say: Function}} o.controls
 */
export function makeGroupingOf(field, { config, id, page, panels, groupingType, groupType, titleOf, commit, controls }) {
    const p = config[field];
    if (!p || !p.source) return;
    const binned = page.isNumeric(p.source) && !(p.binning && p.binning.method === 'categories');
    const title = binned ? G.title(sourceName(p.source, titleOf)) : p.source.key;
    const plan = groupingFromInput(config, field, { title, groupType, isBinned: (s) => page.isNumeric(s), isCategorical: (s) => s.type === 'obs' && !page.isNumeric(s) });
    if (!plan) return;
    const panel = panels.createPanelNextTo(groupingType, id, plan.recipe);
    if (!panel) return;
    const row = C.rows[field] || field;
    if (binned) {
        if (controls) controls.say(G.made(title), () => panels.closePanel(panel.getId()), { use: { label: G.use(row), run: () => commit(plan.next(panel.getId()), G.step(title, row)) } });
    } else {
        commit(plan.next(panel.getId()), V_ORDER.switchStep(title, row));
        if (controls) controls.say(V_ORDER.switched(row, title));
    }
    if (typeof panel.focusGroupList === 'function') panel.focusGroupList();
}
