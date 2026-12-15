/**
 * The Rings menu of the Slices row (Cell Count Plot): the only control of a pie of rings. Three presets (Groups only, All factors, All
 * factors then groups) set the list; every row stays editable: which factors are rings, in what order, and the groups ring outside them.
 * Every edit is one undoable step through the panel's `commit`. The rules are utils/ring-list.js; this paints them.
 */
import { createPopover } from '../../ui/popover.js';
import { stepFromKey } from '../../ui/row-moves.js';
import { ringRows, tickFactor, tickGroups, moveFactor, applyPreset, presetOf, groupsTicked } from '../../utils/ring-list.js';
import { RING_LIST_WORDS as W, RING_WORDS } from '../../utils/vocabulary-rings.js';
import { ringsOf } from '../../utils/factor-hierarchy.js';

/**
 * @param {{el: Function, commit: (config: Object, label: string) => void, model: () => Object}} deps
 * @returns {{button: HTMLElement, paint: (m: Object, shown: boolean) => void, destroy: () => void}}
 */
export function createRingList({ el, commit, model }) {
    // the row's own link class (Choose levels' size, padding and no underline), so the two read as one kind of control
    const button = el('button', { type: 'button', class: 'btn btn-sm btn-link ccnt-choose ccnt-rings-list', hidden: true }, `${W.button} ▾`);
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
        const current = presetOf(m.config, list);
        const presets = el('div', { class: 'ccnt-ring-presets', role: 'group', aria: { label: W.title } }, ...Object.entries(W.presets).map(([name, text]) => {
            const on = current === name;
            return el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary ccnt-ring-preset${on ? ' active' : ''}`, data: { preset: name }, aria: { pressed: String(on) },
                on: { click: () => { state.note = ''; commit(applyPreset(model().config, name), W.labels.preset(name)); } } }, text);
        }));
        const items = ringRows(m.config, list).map((row) => {
            const box = el('input', { type: 'checkbox', class: 'ccnt-ring-tick', data: { factor: String(row.index) }, aria: { label: W.tick(row.title) },
                on: { change: () => edit(tickFactor(model().config, views(), row.index, box.checked), W.labels.tick(row.title, box.checked)) } });
            box.checked = row.ticked;
            const arrow = (step, text, label) => {
                const target = row.ticked ? moveFactor(m.config, list, row.index, step) : null;
                return el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary ccnt-ring-move ccnt-ring-move--${step < 0 ? 'in' : 'out'}`, disabled: target === null,
                    aria: { label }, on: { click: () => edit(moveFactor(model().config, views(), row.index, step), W.labels.move(row.title, step)) } }, text);
            };
            const line = el('div', { class: 'ccnt-ring-row', data: { factor: String(row.index), ring: String(row.ring || '') } },
                el('label', { class: 'ccnt-opt' }, box, ` ${row.ring || ''} ${row.title}`.replace(/\s+/g, ' ')),
                arrow(-1, '▲', W.up(row.title)), arrow(1, '▼', W.down(row.title)));
            // Alt+Up and Alt+Down do what ▲ and ▼ do, as in every list the user orders; the focus stays on the factor's row
            line.addEventListener('keydown', (e) => {
                const step = stepFromKey(e);
                if (step === null || e.ctrlKey || e.metaKey || !row.ticked) return;
                const next = moveFactor(model().config, views(), row.index, step);
                if (next === null) return;
                e.preventDefault();
                edit(next, W.labels.move(row.title, step));
                queueMicrotask(() => { const again = state.body && state.body.querySelector(`.ccnt-ring-row[data-factor="${row.index}"] .ccnt-ring-tick`); if (again) again.focus({ preventScroll: true }); });
            });
            return line;
        });
        const groups = el('input', { type: 'checkbox', class: 'ccnt-ring-groups',
            on: { change: () => edit(tickGroups(model().config, views(), groups.checked), W.labels.groups(groups.checked)) } });
        groups.checked = groupsTicked(m.config);
        state.body.replaceChildren(presets, el('p', { class: 'az-pop-help', text: W.help }), ...items,
            el('div', { class: 'ccnt-ring-row ccnt-ring-row--groups' }, el('label', { class: 'ccnt-opt' }, groups, ` ${W.groups}`)),
            el('p', { class: 'az-pop-help ccnt-ring-note', role: 'status', text: state.note }));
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
        /** @param {boolean} shown - Slices is a grouping of a pie */
        paint(m, shown) {
            button.hidden = !shown;
            if (!shown) { if (pop.isOpen()) pop.close('api'); return; }
            const list = (m.infos.x && m.infos.x.factors) || [];
            const title = m.titleOf(m.config.x.source) || m.config.x.source.key;
            const one = list.length < 2;
            button.disabled = one;
            // the title says the state: Groups only, or the rings in order
            const r = ringsOf(m.config);
            const names = r.on ? [...ringRows(m.config, list).filter((x) => x.ticked).map((x) => x.title), ...(r.groups ? [W.groupsWord] : [])] : [];
            button.title = one ? RING_WORDS.oneFactor(title) : (r.on ? W.state(names) : W.presets.groups);
            fill();
        },
        destroy: () => pop.destroy()
    };
}
