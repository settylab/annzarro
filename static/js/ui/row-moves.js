/**
 * The reorder mechanics of a list the user builds (design-sets-order-ux.md 3.2): the three ways to move a row that every such list
 * offers, taken out of ui/entity-card.js so the entity cards (a Cell Grouping's factors, the Cell-Gene Plot's sections) and a count
 * plot's set rows move alike. A list that has its own (the group list: anchors, search, auto-scroll) keeps it.
 *
 *  - the keys: Alt+Up and Alt+Down on the row (Alt+Home and Alt+End where `ends` is set, Alt+Left and Alt+Right in a wrapping row);
 *  - the drag: a `handle` (the whole card, or a grip) dragged onto a row, with a drop line between rows when `line` is set;
 *  - the menu entries: Move up, Move down, and Move to top and bottom where a list can be long, with their enabled states.
 *
 * The caller owns what a move does (`onMove(from, to)`, places in the list); this owns keys, drag and the words of the menu.
 * Pure parts (`moveFromKey`, `moveTarget`, `moveItems`) are tested in Node.
 */
import { ROW_MOVES as R } from '../utils/vocabulary-set-order.js';

/**
 * The step a key asks for, -1 (Alt+Up, Alt+Left in a wrapping row) or 1 (Alt+Down, Alt+Right), or null when it is no move. The
 * list's ends are not read: an entity card presses against one and the caller refuses. Only the Alt key is read here; a caller that
 * does not want Ctrl or Meta turns them away first.
 * @param {{key: string, altKey: boolean}} e
 * @param {{horizontal?: boolean}} [o]
 * @returns {?(-1|1)}
 */
export function stepFromKey(e, { horizontal = false } = {}) {
    if (!e.altKey) return null;
    if (e.key === 'ArrowUp' || (horizontal && e.key === 'ArrowLeft')) return -1;
    if (e.key === 'ArrowDown' || (horizontal && e.key === 'ArrowRight')) return 1;
    return null;
}

/**
 * The place a key moves the row at `index` of `count` to, or null when the key is no move or the row is at the end it presses
 * toward. Alt+Home and Alt+End go to the ends where `ends` is set.
 * @param {{key: string, altKey: boolean}} e
 * @param {{index: number, count: number, horizontal?: boolean, ends?: boolean}} o
 * @returns {?number}
 */
export function moveFromKey(e, { index, count, horizontal = false, ends = false }) {
    const step = stepFromKey(e, { horizontal });
    let to = step === null ? null : index + step;
    if (to === null && e.altKey && ends && e.key === 'Home') to = 0;
    else if (to === null && e.altKey && ends && e.key === 'End') to = count - 1;
    return to !== null && to >= 0 && to < count && to !== index ? to : null;
}

/** The place a menu action ('up', 'down', 'top', 'bottom') moves the row at `index` to, or null. */
export function moveTarget(op, index, count) {
    const to = { up: index - 1, down: index + 1, top: 0, bottom: count - 1 }[op];
    return to !== undefined && to >= 0 && to < count && to !== index ? to : null;
}

/**
 * The moves a row's ⋯ menu lists, each with its key and whether it can be done.
 * @param {number} index
 * @param {number} count
 * @param {{ends?: boolean}} [o] - `ends`: Move to top and Move to bottom too
 * @returns {{op: string, label: string, key: string, disabled: boolean}[]}
 */
export function moveItems(index, count, { ends = false } = {}) {
    const ops = ends ? ['up', 'down', 'top', 'bottom'] : ['up', 'down'];
    return ops.map((op) => ({ op, label: R[op], key: R.keys[op], disabled: moveTarget(op, index, count) === null }));
}

/**
 * Make a row take part in a drag reorder: `handle` is the part that is dragged (the row itself, or a grip), `row` the part that
 * accepts a drop. Cards of one list only drop on each other: the drag carries `dragType`. With `line` a drop line shows above or
 * below the row under the pointer and the row lands there; without it the dragged row takes the place of the one it is dropped on.
 * @param {Object} o
 * @param {HTMLElement} o.row
 * @param {HTMLElement} o.handle
 * @param {number} o.index
 * @param {string} o.dragType
 * @param {(from: number, to: number) => void} [o.onMove]
 * @param {boolean} [o.line]
 */
export function attachDrag({ row, handle, index, dragType: wanted, onMove = null, line = false }) {
    // the browser lowercases a drag's data types
    const dragType = wanted.toLowerCase();
    const clear = () => row.classList.remove('az-move-before', 'az-move-after');
    handle.draggable = true;
    handle.addEventListener('dragstart', (e) => {
        e.dataTransfer.setData(dragType, String(index));
        e.dataTransfer.effectAllowed = 'move';
        if (handle !== row && e.dataTransfer.setDragImage) e.dataTransfer.setDragImage(row, 8, 8);
    });
    handle.addEventListener('dragend', () => { for (const x of document.querySelectorAll('.az-move-before, .az-move-after')) x.classList.remove('az-move-before', 'az-move-after'); });
    const after = (e) => { const r = row.getBoundingClientRect(); return e.clientY > r.top + r.height / 2; };
    row.addEventListener('dragover', (e) => {
        if (![...e.dataTransfer.types].includes(dragType)) return;
        e.preventDefault();
        if (!line) return;
        clear();
        row.classList.add(after(e) ? 'az-move-after' : 'az-move-before');
    });
    row.addEventListener('dragleave', (e) => { if (!row.contains(e.relatedTarget)) clear(); });
    row.addEventListener('drop', (e) => {
        const from = Number(e.dataTransfer.getData(dragType));
        const below = line && after(e);
        clear();
        if (!Number.isInteger(from) || from === index) return;
        e.preventDefault();
        if (!onMove) return;
        if (!line) { onMove(from, index); return; }
        // a line above row `index`: the row ends up at index (index - 1 when it came from above); a line below, one further
        const slot = below ? index + 1 : index;
        const to = from < slot ? slot - 1 : slot;
        if (to !== from) onMove(from, to);
    });
}
