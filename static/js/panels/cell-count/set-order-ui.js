/**
 * The controls of the order of the sets (design-sets-order-ux.md 3.2), made for panels/cell-count/sets.js: the Order button and its
 * menu in the head of the Sets row, and the grip, the keys and the ⋯ menu of a set's row. What a move or a rule does is the list's
 * (`onMove`, `onRule`, `onReverse`); the mechanics are ui/row-moves.js, as for the entity cards.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { SET_ORDER, ROW_MOVES, SET_EDIT } from '../../utils/vocabulary-set-order.js';
import { createPopover } from '../../ui/popover.js';
import { setOrderOf, moveSet, chooseSetRule, reverseSets } from '../../utils/set-order.js';
import { moveFromKey, moveItems, moveTarget, attachDrag } from '../../ui/row-moves.js';

const O = SET_ORDER;

/** A text field takes Alt+arrows for itself; a colour picker, a checkbox and a button do not. */
const isTextField = (el) => !!el && el.matches && el.matches('textarea, select, input:not([type="color"]):not([type="checkbox"]):not([type="radio"]):not([type="button"])');

/** The words of the Order button for the rule stored: "Order", "Order: by cells, fewest first". */
function orderButtonText({ by, reverse }) {
    if (by === 'size') return reverse ? O.button.sizeReverse : O.button.size;
    if (by === 'name') return reverse ? O.button.nameReverse : O.button.name;
    return O.button.manual;
}

/**
 * The Order ▾ button of the Sets row with its menu: Manual, By cells, By name, and Reverse.
 * @param {{D: Object, onRule: (by: (null|'size'|'name')) => void, onReverse: () => void}} o
 * @returns {{element: HTMLButtonElement, paint: (rule: {by: ?string, reverse: boolean}, count: number) => void, destroy: () => void}}
 */
export function createOrderMenu({ D, onRule, onReverse }) {
    const { el } = D;
    let rule = { by: null, reverse: false };
    const button = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary ccnt-sets__order', data: { setsOrder: 'button' }, hidden: true });
    const row = (role, text, { sub = '', checked = false, title = '', data = {}, onPick }) => {
        const item = el('button', { type: 'button', role, class: 'cgg-order-item', data, title: title || undefined, ...(role === 'menuitem' ? {} : { aria: { checked: String(checked) } }) });
        if (role !== 'menuitem') item.append(el('span', { class: 'az-menu-check', aria: { hidden: 'true' } }, checked ? '✓' : ''));
        item.append(el('span', { class: 'cgg-order-item__text' }, text));
        if (sub) item.append(el('span', { class: 'az-menu-sub' }, sub));
        if (role !== 'menuitem' && checked) item.setAttribute('tabindex', '0');
        item.addEventListener('click', () => { if (role === 'menuitem' || !checked) onPick(); });
        return item;
    };
    const pop = createPopover({
        anchor: button, name: 'set-order', title: O.menuTitle, menu: true,
        render: (body) => {
            const { by, reverse } = rule;
            body.append(el('div', { class: 'az-menu-title', role: 'presentation' }, O.menuTitle));
            body.append(
                row('menuitemradio', O.manual, { checked: !by, data: { order: 'manual' }, sub: O.manualSub, onPick: () => onRule(null) }),
                row('menuitemradio', O.size, { checked: by === 'size', data: { order: 'size' }, sub: by === 'size' && reverse ? O.sizeSubReverse : O.sizeSub, onPick: () => onRule('size') }),
                row('menuitemradio', O.name, { checked: by === 'name', data: { order: 'name' }, sub: by === 'name' && reverse ? O.nameSubReverse : O.nameSub, onPick: () => onRule('name') }),
                el('div', { class: 'az-menu-sep', role: 'presentation' }),
                row('menuitem', O.reverse, { title: O.reverseTitle, data: { order: 'reverse' }, onPick: onReverse }));
        }
    });
    return {
        element: button,
        /** The button says the order in its own label; it is not there below two sets. */
        paint(next, count) {
            rule = next;
            const text = orderButtonText(next);
            button.hidden = count < 2;
            button.dataset.state = next.by ? `${next.by}${next.reverse ? '-reverse' : ''}` : 'manual';
            D.clear(button);
            const [head, ...rest] = text.split(': ');
            button.append(head);
            if (rest.length) button.append(': ', el('span', { class: 'ccnt-sets__order-state' }, rest.join(': ')));
            button.append(` ${O.caret}`);
            button.setAttribute('aria-label', O.buttonName(text));
            button.title = O.buttonName(text);
        },
        destroy: () => pop.destroy()
    };
}

/**
 * What a set's row gets for moving: the grip (the only part that drags), Alt+Up, Alt+Down, Alt+Home and Alt+End on the row
 * (anywhere but a text field), and the ⋯ menu: Rename, Edit definition…, the four moves, Remove. A move passes the control that had the
 * focus (its `data-ctl`), so the list gives it back on the moved row.
 * @param {Object} o
 * @param {Object} o.D
 * @param {HTMLElement} o.li - the row
 * @param {string} o.dragType - rows of one list only drop on each other
 * @param {number} o.place - where the row is shown (0 first)
 * @param {number} o.count - how many rows are shown
 * @param {string} o.name - the set's shown name
 * @param {(from: number, to: number, ctl: string) => void} o.onMove
 * @param {() => void} o.onRename
 * @param {() => void} o.onEdit
 * @param {() => void} o.onRemove
 * @param {() => void} o.onDuplicate
 * @param {?(() => void)} o.onResetColor - null when the set already shows the default colour
 * @returns {{grip: HTMLElement, more: HTMLButtonElement, destroy: () => void}}
 */
export function setRowMoves({ D, li, dragType, place, count, name, onMove, onRename, onEdit, onRemove, onDuplicate, onResetColor }) {
    const { el } = D;
    const grip = el('span', { class: 'ccnt-set__grip', title: ROW_MOVES.grip, data: { ctl: 'grip' }, aria: { hidden: 'true' } });
    attachDrag({ row: li, handle: grip, index: place, dragType, line: true, onMove: (from, to) => onMove(from, to, 'more') });
    const more = el('button', { type: 'button', class: 'ccnt-set__btn ccnt-set__more', data: { ctl: 'more', setAction: 'more' }, title: O.rowMenu(name),
        aria: { label: O.rowMenu(name) } }, '⋯');
    let chosen = null;
    const pop = createPopover({ anchor: more, name: 'set-row', title: O.rowMenu(name), menu: true,
        render: (body) => {
            chosen = null;
            const item = (op, text, { key = '', disabled = false, act }) => {
                const b = el('button', { type: 'button', role: 'menuitem', class: 'cgg-order-item', data: { op }, ...(disabled ? { aria: { disabled: 'true' } } : {}) },
                    el('span', { class: 'cgg-order-item__text' }, text));
                if (key) b.append(el('span', { class: 'az-menu-sub' }, key));
                b.addEventListener('click', () => { if (!disabled) chosen = act; });
                return b;
            };
            body.append(
                item('rename', VOCABULARY.countSets.buttons.rename, { act: onRename }),
                item('edit', O.editDefinition, { act: onEdit }),
                item('duplicate', SET_EDIT.duplicate, { act: onDuplicate }),
                item('reset-color', SET_EDIT.resetColor, { disabled: !onResetColor, act: onResetColor }),
                el('div', { class: 'az-menu-sep', role: 'presentation' }),
                ...moveItems(place, count, { ends: true }).map(({ op, label, key, disabled }) =>
                    item(op, label, { key, disabled, act: () => onMove(place, moveTarget(op, place, count), 'more') })),
                el('div', { class: 'az-menu-sep', role: 'presentation' }),
                item('remove', VOCABULARY.countSets.buttons.remove, { act: onRemove }));
        },
        // the action runs once the menu has closed and given the focus back
        onClose: (reason) => { const act = chosen; chosen = null; if (reason === 'select' && act) act(); } });
    li.addEventListener('keydown', (e) => {
        if (e.ctrlKey || e.metaKey || e.defaultPrevented || isTextField(e.target)) return;
        const to = moveFromKey(e, { index: place, count, ends: true });
        if (to === null) return;
        e.preventDefault();
        const ctl = e.target && e.target.dataset ? e.target.dataset.ctl || '' : '';
        onMove(place, to, ctl);
    });
    return { grip, more, destroy: () => pop.destroy() };
}

/**
 * What the Order menu and a move do to the config, each one undo step through the panel's `commit` and said once for a screen reader.
 * @param {Object} o
 * @param {{config: () => Object, commit: (config: Object, label: string) => void}} o.ctx
 * @param {HTMLElement} o.live - the status line
 * @param {(config: Object) => {order: number[], texts: string[]}} o.shown - the order shown now and the sets' texts
 * @param {(placeOf: (old: number) => number, focus: {at: number, ctl: string}) => void} o.follow - what belongs to a set goes with it
 * @returns {{moveRow: (from: number, to: number, ctl?: string) => void, chooseRule: (by: ?string) => void, reverse: () => void}}
 */
export function createOrderActions({ ctx, live, shown, follow }) {
    const say = (text) => { live.textContent = ''; queueMicrotask(() => { live.textContent = text; }); };
    return {
        /** A hand move: the row at place `from` goes to place `to`. Under a rule the order shown is written into the sets and the rule goes. */
        moveRow(from, to, ctl = '') {
            const config = ctx.config();
            const v = shown(config);
            const next = moveSet(config, v.order, from, to);
            if (!next) return;
            const name = v.texts[v.order[from]];
            follow((old) => { const after = [...v.order]; after.splice(to, 0, ...after.splice(from, 1)); return after.indexOf(old); }, { at: to, ctl });
            say(`${ROW_MOVES.moved(name, to + 1, v.order.length)}${setOrderOf(config).by ? ` ${O.now.manual}` : ''}`);
            ctx.commit(next, `move ${VOCABULARY.word.set} ${name}`);
        },
        /** A rule from the Order menu: By cells, By name, or Manual (which writes the order shown into the sets). */
        chooseRule(by) {
            const config = ctx.config();
            if (setOrderOf(config).by === (by || null)) return;
            const key = by || 'manual';
            say(O.now[key]);
            ctx.commit(chooseSetRule(config, by, shown(config).order), O.undo[key]);
        },
        reverse() {
            const config = ctx.config();
            say(O.now.reverse);
            ctx.commit(reverseSets(config, shown(config).order), O.undo.reverse);
        }
    };
}
