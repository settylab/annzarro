/**
 * The group grid's foot: the legend of the marks and the count of groups with 0 cells ("● 3 custom · 3 with 0 cells", UX 2.4). Split out
 * of group-grid.js to make room.
 */
import { footItems } from './group-rows.js';

/**
 * @param {{D: {clear: Function}, el: Function, foot: HTMLElement, rows: Object[], list: boolean}} p - `list`: the grid shows the list view
 */
export function paintFoot({ D, el, foot, rows, list }) {
    D.clear(foot);
    if (!list) { foot.hidden = true; return; }
    const items = footItems(rows);
    items.forEach((it, k) => {
        if (k) foot.append(' · ');
        if (it.mark === 'custom') foot.append(el('span', { class: 'cgg-origin', aria: { hidden: 'true' } }), ' ');
        else if (it.mark === 'off') foot.append(el('span', { class: 'cgg-off', aria: { hidden: 'true' } }, el('i', { class: 'fas fa-eye-slash' })), ' ');
        foot.append(it.text);
    });
    foot.hidden = !items.length;
}
