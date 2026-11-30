/**
 * The Names and order section of a plot's pop-over (category-order UX 4.3, 7): the statement of the two orders, "This plot" and
 * the grouping's, which one wins, and the actions. One function for the Count Plot's Choose levels and the Cell-Gene Plot's
 * Cluster pop-over, so both say it in the same words. Step 1 holds the two lines, the sentence and Edit names and order…;
 * the push button ("Use this order in the grouping") joins when `onPush` is given.
 *
 * Pure DOM, no panel code: the caller says what the lines read.
 */
import { VOCABULARY } from '../utils/vocabulary.js';

const W = VOCABULARY.order;

/** The grouping's line, from the state of its order (utils/grouping-order.js `status`). */
// export-unused-ok: the Node test holds it; the Count Plot and the Cell-Gene Plot read it through orderSection and orderPush
export function groupingValueOf(status) {
    const V = W.groupingValue;
    if (!status) return V.default;
    switch (status.state) {
        case 'manual': return V.manual;
        case 'partial': case 'none': return V.manualPart;
        case 'size': return status.reverse ? V.sizeFewest : V.size;
        case 'name': return status.reverse ? V.nameReversed : V.name;
        case 'reversed': return V.reversed;
        default: return V.default;
    }
}

/**
 * @param {Document} doc
 * @param {Object} o
 * @param {string} o.title - the section's title
 * @param {string} o.grouping - the grouping's title
 * @param {{text: string, wins: ?string}} o.plot - this plot's line, and the sentence that says it wins (null: the plot follows the grouping)
 * @param {?Object} o.status - the grouping's order status
 * @param {() => void} o.onEdit - Edit names and order…
 * @param {?{enabled: boolean, text: string, help: string, run: () => void}} [o.push] - step 2
 * @returns {HTMLDetailsElement} an `az-pop-section`
 */
export function orderSection(doc, { title, grouping, plot, status, onEdit, push = null }) {
    const el = (tag, cls, text) => { const e = doc.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
    const section = doc.createElement('details');
    section.className = 'az-pop-section az-pop-order';
    section.open = true;
    section.appendChild(el('summary', 'az-pop-section__title', title));
    const body = el('div', 'az-pop-section__body');
    const lines = el('dl', 'az-pop-order__lines');
    const line = (who, what, strong) => {
        const row = el('div', 'az-pop-order__line');
        row.append(el('dt', 'az-pop-order__who', who), el('dd', `az-pop-order__what${strong ? ' az-pop-order__wins' : ''}`, what));
        lines.appendChild(row);
    };
    line(W.thisPlot, plot.text, !!plot.wins);
    line(grouping, groupingValueOf(status), !plot.wins);
    body.appendChild(lines);
    if (plot.wins) body.appendChild(el('p', 'az-pop-help az-pop-order__sentence', plot.wins));
    if (push) {
        const btn = el('button', 'btn btn-sm btn-outline-secondary az-pop-order__push', push.text);
        btn.type = 'button';
        btn.disabled = !push.enabled;
        btn.addEventListener('click', push.run);
        body.append(btn, el('p', 'az-pop-help', push.help));
    }
    const edit = el('button', 'btn btn-sm btn-outline-primary az-pop-order__edit', W.edit);
    edit.type = 'button';
    edit.addEventListener('click', onEdit);
    body.append(edit, el('p', 'az-pop-help', W.openGrouping(grouping)));
    section.appendChild(body);
    return section;
}

/**
 * The "Use this order in the grouping" button's content, from what the plot shows against what the grouping has (UX 4.3, 6.3).
 * @param {Object} o
 * @param {string} o.title - the grouping's title
 * @param {?Object} o.status - the grouping's order status
 * @param {boolean} o.differs - whether the plot's order is not the grouping's
 * @param {() => void} o.run
 * @returns {{enabled: boolean, text: string, help: string, run: () => void}}
 */
export function orderPush({ title, status, differs, run }) {
    const rule = status && ['size', 'name', 'reversed', 'manual', 'partial', 'none'].includes(status.state) ? groupingValueOf(status) : '';
    return { enabled: differs, text: W.push.button, help: differs ? W.push.help(title, rule) : W.push.same, run };
}
