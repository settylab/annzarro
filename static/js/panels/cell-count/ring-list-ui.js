/**
 * The ring list's button and pop-over (Cell Count Plot): which factors of the grouping are rings, in what order, and the groups ring
 * outside them. Every edit is one undoable step through the panel's `commit`. The rows are made by utils/ring-list.js; this paints them.
 */
import { createPopover } from '../../ui/popover.js';
import { ringRows, tickFactor, moveFactor, resetFactors } from '../../utils/ring-list.js';
import { RING_LIST_WORDS as W } from '../../utils/vocabulary-rings.js';
import { ringsOf } from '../../utils/factor-hierarchy.js';

/**
 * @param {{el: Function, commit: (config: Object, label: string) => void, model: () => Object, withSlices: Function}} deps
 * @returns {{button: HTMLElement, paint: (m: Object, drawn: boolean) => void}}
 */
export function createRingList({ el, commit, model, withSlices }) {
    const button = el('button', { type: 'button', class: 'btn btn-sm btn-link ccnt-rings-list', hidden: true }, `${W.button} ▾`);
    const state = { body: null, note: '' };

    const views = () => (model().infos.x && model().infos.x.factors) || [];

    function edit(next, label) {
        if (next === null) { state.note = W.lastRing; fill(); return; }
        state.note = '';
        commit(next, label);
    }

    function fill() {
        if (!state.body) return;
        const m = model();
        const list = views();
        const rows = ringRows(m.config, list);
        const cfg = ringsOf(m.config);
        const items = rows.map((row) => {
            const box = el('input', { type: 'checkbox', class: 'ccnt-ring-tick', data: { factor: String(row.index) }, aria: { label: W.tick(row.title) },
                on: { change: () => edit(tickFactor(model().config, views(), row.index, box.checked), W.labels.tick(row.title, box.checked)) } });
            box.checked = row.ticked;
            const arrow = (step, text, label) => {
                const target = row.ticked ? moveFactor(m.config, list, row.index, step) : null;
                return el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary ccnt-ring-move ccnt-ring-move--${step < 0 ? 'in' : 'out'}`, disabled: target === null,
                    aria: { label }, on: { click: () => edit(moveFactor(model().config, views(), row.index, step), W.labels.move(row.title, step)) } }, text);
            };
            return el('div', { class: 'ccnt-ring-row', data: { factor: String(row.index), ring: String(row.ring || '') } },
                el('label', { class: 'ccnt-opt' }, box, ` ${row.ring || ''} ${row.title}`.replace(/\s+/g, ' ')),
                arrow(-1, '▲', W.up(row.title)), arrow(1, '▼', W.down(row.title)));
        });
        const groups = el('input', { type: 'checkbox', class: 'ccnt-ring-groups',
            on: { change: () => commit(withSlices(model().config, groups.checked ? 'factors-groups' : 'factors'), W.labels.groups(groups.checked)) } });
        groups.checked = cfg.groups;
        const reset = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary ccnt-ring-reset', disabled: !cfg.factors,
            on: { click: () => commit(resetFactors(model().config), W.labels.reset) } }, W.reset);
        state.body.replaceChildren(el('p', { class: 'az-pop-help', text: W.help }), ...items,
            el('div', { class: 'ccnt-ring-row ccnt-ring-row--groups' }, el('label', { class: 'ccnt-opt' }, groups, ` ${W.groups}`)),
            el('p', { class: 'az-pop-help ccnt-ring-note', role: 'status', text: state.note }), reset);
    }

    const pop = createPopover({
        anchor: button, name: 'rings', title: W.title,
        render: (body) => {
            state.body = body;
            state.note = '';
            fill();
            return () => { state.body = null; };
        }
    });

    return {
        button,
        paint(m, drawn) {
            button.hidden = !drawn;
            if (!drawn && pop.isOpen()) pop.close('api');
            else fill();
        },
        destroy: () => pop.destroy()
    };
}
