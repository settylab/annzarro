/**
 * The Ring pie button of the group grid's bar: opens (or shows) a Cell Count Plot that draws this grouping's factors as rings, then its
 * groups (utils/ring-pie.js). Shaped as `cellExportEntry` is: a button the bar holds, painted from what the panel knows.
 */
import { ringPieAction, ringPieState } from '../cell-count/ring-pie.js';
import { RING_PIE_WORDS as W } from '../../utils/vocabulary-rings.js';

/**
 * @param {{el: Function, panelId: string, deps: Object}} p - `deps` as `ringPieAction` takes them
 * @returns {{button: HTMLElement, paint: (state: {factors: number, title: string, shown: number, off: number}) => void}}
 */
export function ringPieEntry({ el, panelId, deps }) {
    const button = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgg__ring-pie', title: W.title,
        on: { click: () => { if (!button.disabled) ringPieAction(panelId, deps); } } }, W.button);
    return {
        button,
        paint(state) {
            const offer = ringPieState(state);
            button.disabled = !offer.enabled;
            button.title = offer.enabled ? W.title : offer.reason;
        }
    };
}
