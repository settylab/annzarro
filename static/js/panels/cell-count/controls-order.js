/**
 * The Names and order section of a Count Plot input's pop-over (UX 4.3), made of the input's source and the drawing's model. Split out
 * of controls.js to make room.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { TABLE_SOURCE } from '../cell-grouping/factors.js';
import { isGroupingAxis, plotLine } from './levels.js';
import { orderSection, orderPush } from '../../ui/order-section.js';
import { EDITOR_WORDS } from '../../utils/vocabulary-binning.js';
import { binGroupingProblem } from './save-grouping.js';

const C = VOCABULARY.countPlot;
const O = VOCABULARY.order;

/**
 * The Names and order section of a binned input's Bins pop-over (design "one binning editor" C1): Make a grouping of these bins…, which
 * opens a grouping of this one input beside the plot and leaves the plot as it is (Use it for X is in its message). Disabled, with
 * the reason, over the grouping's limit of bins; says the cells a range leaves out, which the grouping puts in its end bins.
 * @param {number} outside - the cells left out of this plot by the input's range (0: none)
 */
export function binsGroupingSection({ el, on }, field, p, m, entry, outside = 0) {
    const G = EDITOR_WORDS.grouping;
    const name = m.titleOf(p.source) || p.source.key;
    const problem = binGroupingProblem(p, name);
    const button = el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary ccnt-bins-grouping', disabled: !!problem, title: problem || '',
        on: { click: () => { entry.pop.close('button'); on.makeGrouping(field); } } }, G.make);
    return el('details', { class: 'az-pop-section az-pop-order', open: true }, el('summary', { class: 'az-pop-section__title', text: G.section }),
        el('div', { class: 'az-pop-section__body' }, el('p', { class: 'az-pop-help', text: G.help }), button,
            el('p', { class: 'az-pop-help', text: problem || G.makes(G.title(name)) }),
            ...(outside > 0 && (p.binning && p.binning.outside !== 'clamp') ? [el('p', { class: 'az-pop-help ccnt-bins-grouping-clamp', text: G.clamp(outside) })] : [])));
}

/**
 * The Names and order section of an input's pop-over (UX 4.3): for a grouping, the two orders and Edit names and order…, which
 * opens the grouping; for a cell table, why its two levels cannot be renamed here. A column has none yet (WP-E).
 */
export function orderSections({ el, on }, field, p, m, entry) {
    const info = m.infos[field];
    if (p.source.type === TABLE_SOURCE) {
        return [el('details', { class: 'az-pop-section', open: true }, el('summary', { class: 'az-pop-section__title', text: O.sectionCount }),
            el('div', { class: 'az-pop-section__body' }, el('p', { class: 'az-pop-help ccnt-order-table', text: O.tableInput })))];
    }
    if (!isGroupingAxis(info)) {
        // a column of categories (not a number, not binned): Edit names and order… makes a grouping of it and uses that (UX 4.1)
        if (p.source.type !== 'obs' || p.binning || m.isNumeric(p.source)) return [];
        const row = C.rows[field] || field;
        const edit = el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary az-pop-order__edit ccnt-make-grouping',
            on: { click: () => { entry.pop.close('button'); on.makeGrouping(field); } } }, O.edit);
        return [el('details', { class: 'az-pop-section az-pop-order', open: true }, el('summary', { class: 'az-pop-section__title', text: O.sectionCount }),
            el('div', { class: 'az-pop-section__body' }, el('p', { class: 'az-pop-help', text: O.columnHelp }), edit,
                el('p', { class: 'az-pop-help', text: O.makes(p.source.key, row) })))];
    }
    const title = m.titleOf(p.source) || p.source.key;
    return [orderSection(document, {
        title: O.sectionCount, grouping: title, plot: plotLine(m.config, field, title, O), status: info.orderStatus,
        onEdit: () => { entry.pop.close('button'); on.openGrouping(p.source.key); },
        // step 2: the order shown becomes the grouping's own (enabled only while the two differ)
        push: m.pushOf ? (() => {
            const pushed = m.pushOf(field);
            return pushed ? orderPush({ title, status: info.orderStatus, differs: pushed.differs, run: () => { entry.pop.close('button'); on.pushOrder(field); } }) : null;
        })() : null
    })];
}
