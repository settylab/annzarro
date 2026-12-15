/**
 * An UpSet's own options in the Sets row (UX 4.2, CNT-12; design-sets-order-ux.md 3.3): Intersections (how the bars are ordered: By
 * cells, By degree, By sets, and Reverse), Show top and Minimum size. Each is one undoable
 * step through the panel's `commit`; a typed number that is not one says so under the line and is not stored.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { UPSET_ORDER as U } from '../../utils/vocabulary-set-order.js';
import { upsetOptions, parseUpsetOption, withUpsetOption } from '../../utils/set-plot-model.js';

const W = VOCABULARY.countSets;

/**
 * @param {{D: Object, ctx: {config: () => Object, commit: (config: Object, label: string) => void}, repaint: () => void}} o
 *   `repaint` draws the Sets row again (after a refused number)
 * @returns {{elements: HTMLElement[], problem: () => string, paint: (config: Object) => void}}
 */
export function createUpsetLine({ D, ctx, repaint }) {
    const { el } = D;
    let problem = '';
    const line = el('div', { class: 'ctl-row ccnt-sets__upset', hidden: true });
    const problemBox = el('div', { class: 'ccnt-sets__problem', role: 'alert', hidden: true });
    const sort = el('select', { class: 'form-select form-select-sm', data: { upset: 'sort' }, aria: { label: W.sort },
        on: { change: () => { problem = ''; ctx.commit(withUpsetOption(ctx.config(), 'sort', sort.value), U.undo[sort.value]); } } },
    ...['size', 'degree', 'sets'].map((v) => el('option', { value: v, text: W.sortBy[v] })));
    // Reverse turns the order of the bars round (fewest cells first, highest degree first, last set first); not the bar modes' `reverse`
    const reverse = el('input', { type: 'checkbox', class: 'form-check-input', data: { upset: 'reverse' },
        on: { change: () => { problem = ''; ctx.commit(withUpsetOption(ctx.config(), 'reverse', reverse.checked), U.undo.reverse); } } });
    const reverseLabel = el('label', { class: 'form-check ccnt-sets__reverse', title: U.reverseTitle }, reverse, el('span', { class: 'form-check-label', text: U.reverse }));
    const number = (field, label) => {
        const input = el('input', { type: 'text', inputmode: 'numeric', class: 'form-control form-control-sm ccnt-sets__number', data: { upset: field }, aria: { label } });
        const take = () => {
            const parsed = parseUpsetOption(field, input.value);
            if (!parsed.ok) { problem = parsed.message; repaint(); return; }
            problem = '';
            ctx.commit(withUpsetOption(ctx.config(), field, parsed.value), `${label.toLowerCase()} ${parsed.value}`);
            repaint();
        };
        input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); take(); } });
        input.addEventListener('change', take);
        return [el('label', { class: 'ctl-label', text: label }), input];
    };
    line.append(el('label', { class: 'ctl-label', text: W.sort }), el('div', { class: 'ccnt-sets__intersections' }, sort, reverseLabel), ...number('top', W.top), ...number('minSize', W.minSize));
    return {
        elements: [line, problemBox],
        problem: () => problem,
        paint(config) {
            line.hidden = config.mode !== 'upset';
            problemBox.hidden = line.hidden || !problem;
            problemBox.textContent = problem;
            if (line.hidden) return;
            const o = upsetOptions(config);
            sort.value = o.sort;
            reverse.checked = o.reverse;
            for (const field of ['top', 'minSize']) {
                const input = line.querySelector(`[data-upset="${field}"]`);
                if (document.activeElement !== input || !problem) input.value = String(o[field]);
            }
        }
    };
}
