/**
 * All groups ▾ (0.8.2 UX 2.7, model 2.7.5): one menu of every action on all groups of a Cell Grouping, each with its count and
 * disabled at zero, and the in-place question the widest of them ask first (a line under the bar, `role="alertdialog"`).
 * Every action is one undo step and is announced.
 */
import { createPopover } from '../../ui/popover.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { bulkActions, freezeAll } from '../../utils/grouping-order.js';
import { GROUPING_LIMITS } from '../../utils/cell-grouping.js';

const B = VOCABULARY.order.bulk;
/** Freeze all asks above this many groups, for the size it adds to a link. */
const ASK_FREEZE_ABOVE = 300;

/** How many groups something is saved for, and how many of them are empty (the words of Reset all's question). */
// export-unused-ok: the Node test holds what the dialog and its questions say
export function savedCounts(ord) {
    const saved = ord.all.filter((g) => !g.small && g.origin !== 'derived');
    return { saved: saved.length, empty: saved.filter((g) => g.index < 0).length };
}

/** The groups with 0 cells that are the data's own (a one-factor grouping's unused categories): Drop all empty groups leaves them. */
// export-unused-ok: the Node test holds what the dialog and its questions say
export function dataLevelsLeft(recipe, ord) {
    return recipe.partitionings.length === 1 ? ord.all.filter((g) => g.index < 0 && g.origin === 'derived').length : 0;
}

/** The room the group limit leaves for kept groups. */
// export-unused-ok: the Node test holds what the dialog and its questions say
export const freezeRoom = (recipe) => Math.max(0, GROUPING_LIMITS.groups - (Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides.length : 0));

/**
 * @param {Object} opts
 * @param {Function} opts.el
 * @param {HTMLElement} opts.anchor - the All groups button
 * @param {HTMLElement} opts.ask - the line under the bar the questions are asked in
 * @param {() => ?{recipe: Object, ord: Object}} opts.model
 * @param {(patch: Object, label: string, opts: {said: string}) => void} opts.set
 * @param {(keys: string[][]) => Promise<number>} opts.kb - the size the groups' settings add to a link, in kB
 * @returns {{popover: Object, refresh: () => void, cancel: () => void}}
 */
export function createBulkMenu({ el, anchor, ask, model, set, kb }) {
    let chosen = null;

    function close(refocus) {
        ask.hidden = true;
        ask.replaceChildren();
        if (refocus && anchor.isConnected) anchor.focus({ preventScroll: true });
    }

    /** The question, in place: its sentence and its buttons; Escape cancels and returns the focus to the menu's button. */
    function question(text, goLabel, go, { danger = true } = {}) {
        ask.replaceChildren();
        const sentence = el('span', { class: 'cgg__confirm-text', id: `cgg-confirm-${Math.random().toString(36).slice(2, 8)}` }, text);
        const yes = el('button', { type: 'button', class: `btn btn-sm ${danger ? 'btn-outline-danger' : 'btn-outline-primary'} cgg-confirm__go`, on: { click: () => { close(true); go(); } } }, goLabel);
        const no = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgg-confirm__cancel', on: { click: () => close(true) } }, B.cancel);
        ask.setAttribute('role', 'alertdialog');
        ask.setAttribute('aria-labelledby', sentence.id);
        ask.append(sentence, yes, no);
        ask.hidden = false;
        yes.focus();
    }

    ask.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); } });

    function run(result, label, said) {
        if (result) set(result.patch, label, { said });
    }

    const popover = createPopover({ anchor, name: 'all-groups', title: B.button, menu: true,
        onClose: (reason) => { const act = chosen; chosen = null; if (reason === 'select' && act) act(); },
        render: (body) => {
            chosen = null;
            const m = model();
            if (!m) return;
            const { recipe, ord } = m;
            const acts = bulkActions(recipe, ord);
            const room = freezeRoom(recipe);
            const frozen = acts.freezeAll;
            const item = (text, { sub = '', off = null, title = '', run: go, data }) => {
                const b = el('button', { type: 'button', role: 'menuitem', class: 'cgg-all-item', data: { bulk: data }, title: off || title || undefined,
                    aria: off ? { disabled: 'true' } : {} }, el('span', { class: 'cgg-order-item__text' }, text), sub ? el('span', { class: 'az-menu-sub' }, sub) : null);
                b.addEventListener('click', () => { if (!off) chosen = go; });
                body.append(b);
            };
            item(B.freezeAll(frozen ? frozen.count : 0), { data: 'freeze', title: B.freezeAllTitle, off: frozen ? null : B.off.freeze, run: () => freezeNow(recipe, ord, room, frozen) });
            body.append(el('div', { class: 'az-menu-sep', role: 'presentation' }));
            item(B.resetNames(acts.resetNames ? acts.resetNames.count : 0), { data: 'names', title: B.resetNamesTitle, off: acts.resetNames ? null : B.off.names,
                run: () => run(acts.resetNames, B.undo.names, B.said.names(acts.resetNames.count)) });
            item(B.resetColors(acts.resetColors ? acts.resetColors.count : 0), { data: 'colors', title: B.resetColorsTitle, off: acts.resetColors ? null : B.off.colors,
                run: () => run(acts.resetColors, B.undo.colors, B.said.colors(acts.resetColors.count)) });
            const rules = acts.resetOrder ? acts.resetOrder.rules : 0;
            item(B.resetOrder, { data: 'order', title: B.resetOrderTitle, off: acts.resetOrder ? null : B.off.order, sub: rules ? B.resetOrderSub(rules) : '',
                run: () => run(acts.resetOrder, B.undo.order, B.said.order) });
            const counts = savedCounts(ord);
            item(B.resetAll, { data: 'all', title: B.resetAllTitle, off: acts.resetAll ? null : B.off.all,
                run: () => question(B.askReset(counts.saved, counts.empty), B.goReset, () => run(acts.resetAll, B.undo.all, B.said.all)) });
            body.append(el('div', { class: 'az-menu-sep', role: 'presentation' }));
            const dropped = acts.dropEmpty;
            item(B.dropEmpty(dropped ? dropped.count : 0), { data: 'empty', title: B.dropEmptyTitle, off: dropped ? null : B.off.empty,
                run: () => question(B.askDrop(dropped.groups, dropped.settings) + (dataLevelsLeft(recipe, ord) ? B.askDropStay(dataLevelsLeft(recipe, ord)) : ''),
                    B.goDrop(dropped.groups, dropped.settings), () => run(dropped, B.undo.drop, B.said.dropped(dropped.groups, dropped.settings))) });
        } });

    /** Freeze all: asks first above 300 groups (the size it adds to a link) and at the group limit. */
    async function freezeNow(recipe, ord, room, preview) {
        const out = freezeAll(recipe, ord, room);
        if (!out) return;
        const go = () => run(out, B.undo.freezeAll, B.said.frozen(out.count));
        if (preview && out.count < preview.count) { question(B.askFreezeLimit(out.count, GROUPING_LIMITS.groups), B.goFreeze(out.count), go, { danger: false }); return; }
        if (out.count > ASK_FREEZE_ABOVE) {
            const size = await kb(out.patch.groupOverrides);
            question(B.askFreeze(out.count, size), B.goFreeze(out.count), go, { danger: false });
            return;
        }
        go();
    }

    return { popover, cancel: () => close(false), isAsking: () => !ask.hidden };
}
