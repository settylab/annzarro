/**
 * The entity card (aggregation-unify-080.md 11.2): one line for an item of a list the user orders and edits, as the Cell
 * Grouping's factors and the Cell-Gene Plot's sections are. Both panels make their cards here, so they look and behave alike:
 *
 *   [≡] [n] [title] [summary] [preview]   [controls…] [⋯]
 *   (a note line under it, when there is a note)
 *
 * The title, summary and preview give way in that order's reverse in a narrow tile (preview first). Clicking the head calls
 * `onOpen`; Alt+Up and Alt+Down on it, and dragging a card onto another, call `onMove(from, to)`. ⋯ is a menu of
 * ui/popover.js listing `menu.items`; with `rename` the first entry is Rename, which edits the title in place with
 * ui/inline-rename.js (✓ saves, ✕ and Escape cancel). The caller owns what each action does; this owns the markup.
 */
import { createPopover } from './popover.js';
import { inlineRename } from './inline-rename.js';
import { stepFromKey, attachDrag } from './row-moves.js';

let descriptions = 0;     // ids of the hidden descriptions

/**
 * The redraw of a list of cards. A card drawn anew takes its open ⋯ menu from under the pointer, so while a menu is open the redraw waits
 * until it closes. It does not wait where that menu would be wrong: a card came, went or moved, or the open card's menu offers something else.
 * @param {{cards: () => Array<{menuOpen: () => boolean, destroy: () => void}>, menus: () => Array<[any, any]>, draw: () => void}} o - the cards on the page now; of
 *   each card to be drawn, as plain data, what it stands for and what its menu offers; draws them
 * @returns {{paint: () => boolean, menuClosed: () => void, destroy: () => void}} `paint` says whether it drew; `menuClosed` is each card's `onMenuClose`; `destroy` ends the cards with it
 */
export function createCardRedraw({ cards, menus, draw }) {
    let drawn = [], waits = false;
    function paint() {
        const now = menus().map((pair) => pair.map((part) => JSON.stringify(part)));
        const open = cards().findIndex((card) => card.menuOpen());
        waits = open >= 0 && now.length === drawn.length && now.every(([what, offers], i) => what === drawn[i][0] && (i !== open || offers === drawn[i][1]));
        if (waits) return false;
        drawn = now;
        draw();
        return true;
    }
    // the click that closed the menu ends first: it may be on a card
    return { paint, menuClosed: () => setTimeout(() => { if (waits) paint(); }, 0), destroy: () => { waits = false; for (const card of cards()) card.destroy(); } };
}

/**
 * @param {Object} o
 * @param {(tag: string, props?: Object, ...kids: any[]) => HTMLElement} o.el - the DOM helper (D.el)
 * @param {number} o.index - the position (shown as n + 1, and the target of a move)
 * @param {string} o.title
 * @param {string} [o.summary]
 * @param {string} [o.preview]
 * @param {string} [o.note] - a line under the card (a problem, a reason)
 * @param {boolean} [o.missing] - the card's source is gone: danger border
 * @param {string} [o.kind] - copied to `data-kind`
 * @param {string} [o.className] - classes a panel adds to the `<li>` (its own test hooks)
 * @param {string} o.dragType - the drag's data type: cards of one list only drop on each other
 * @param {string} [o.headLabel] - the head's accessible name
 * @param {string} [o.headTitle] - the head's tooltip
 * @param {HTMLElement[]} [o.controls] - the panel's own controls, between the head and ⋯
 * @param {{items: Array<{op: string, label: string, disabled?: boolean}>, label: string, onOp: (op: string) => void}} o.menu
 * @param {{onSave: (text: string) => void, label: string, active?: ?string, onDraft?: (text: ?string) => void}} [o.rename] - Rename,
 *   in place: from the menu, or by a double click on the title. The list that redraws its cards owns the edit in progress:
 *   `onDraft(text)` hears the text as it is typed (null when the editor is left) and a card built with `active` (the text so
 *   far) opens the editor again, so a redraw never takes it away
 * @param {() => void} [o.onMenuClose] - the ⋯ menu has closed (createCardRedraw)
 * @param {() => void} [o.onOpen]
 * @param {(from: number, to: number) => void} [o.onMove]
 * @param {string} [o.description] - read after the head's name by a screen reader (`aria-describedby` on a visually hidden span): its position, kind and keys
 * @param {boolean} [o.horizontalKeys] - Alt+Left and Alt+Right move it too (a chip in a wrapping row)
 * @returns {{element: HTMLLIElement, head: HTMLElement, more: HTMLButtonElement, menuOpen: () => boolean, destroy: () => void}}
 */
export function createEntityCard({ el, index, title, summary = '', preview = '', note = '', quietNote = false, missing = false, kind, className = '', dragType,
    headLabel, headTitle = '', controls = [], menu, rename = null, onMenuClose = null, onOpen = null, onMove = null, horizontalKeys = false, description = '' }) {
    const describedBy = description ? `az-card-description-${++descriptions}` : null;
    let destroyed = false;
    let openTimer = null;
    // a click opens the source; a double click renames, so the open waits for the second click of a double (the system's interval)
    const head = el('button', { type: 'button', class: 'az-card__head', aria: { ...(headLabel ? { label: headLabel } : {}), ...(describedBy ? { describedby: describedBy } : {}) }, title: headTitle || undefined,
        on: { click: () => {
                if (!onOpen) return;
                if (!rename) { onOpen(); return; }
                clearTimeout(openTimer);
                openTimer = setTimeout(() => { if (!destroyed) onOpen(); }, 250);
            },
            keydown: (e) => {
                const step = onMove ? stepFromKey(e, { horizontal: horizontalKeys }) : null;
                if (step === null) return;
                e.preventDefault();
                onMove(index, index + step);
            } } },
    el('span', { class: 'az-card__grip', aria: { hidden: 'true' }, text: '≡' }),
    el('span', { class: 'az-card__pos', text: String(index + 1) }),
    el('span', { class: 'az-card__title', text: title, on: { dblclick: () => { if (rename) { clearTimeout(openTimer); startRename(title, true); } } } }),
    el('span', { class: 'az-card__summary', text: summary }),
    el('span', { class: 'az-card__preview', text: preview }));
    const more = el('button', { type: 'button', class: 'btn btn-sm btn-link az-card__more', aria: { label: menu.label } }, '⋯');
    const bar = el('div', { class: 'az-card__bar' }, head, ...controls, el('span', { class: 'az-card__menu-wrap' }, more));
    const li = el('li', { class: `az-card${missing ? ' is-missing' : ''}${className ? ` ${className}` : ''}`,         data: { index, ...(kind ? { kind } : {}) } },
    bar, el('div', { class: `az-card__note${quietNote ? ' az-card__note--quiet' : ''}`, role: 'note', hidden: !note, text: note }), ...(describedBy ? [el('span', { id: describedBy, class: 'visually-hidden', text: description })] : []));

    /** The title edited in place, where the head is: the shared editor (ui/inline-rename.js), saving once. */
    function startRename(value, report) {
        const box = el('div', { class: 'az-card__rename' });
        const draft = (text) => { if (!destroyed && rename.onDraft) rename.onDraft(text); };
        const editor = inlineRename({ el, value,
            classes: { input: 'form-control form-control-sm az-card__rename-input', ok: 'btn btn-sm btn-outline-success az-card__rename-ok', cancel: 'btn btn-sm btn-outline-secondary az-card__rename-cancel' },
            labels: { field: `${rename.label}: new name`, ok: `Save the new name of ${title}`, cancel: `Cancel renaming ${title}`, hint: 'Enter saves, Escape cancels. Empty restores the source\'s name.' },
            onInput: (text) => draft(text),
            // a card that was drawn over (its list redrew) leaves nothing behind: the list's draft stands and the new card opens it again
            onSave: (text) => { if (destroyed) return; draft(null); finish(); if (text.trim() !== title) rename.onSave(text); },
            onCancel: () => { if (destroyed) return; draft(null); finish(); } });
        function finish() { box.remove(); head.hidden = false; head.focus({ preventScroll: true }); }
        box.append(editor.input, editor.ok, editor.cancel);
        editor.attach(box);
        head.hidden = true;
        head.after(box);
        if (report) draft(value);
        // a card drawn with an edit in progress is not in the page yet: focus once it is
        const focus = () => { if (editor.input.isConnected) { editor.input.focus(); editor.input.setSelectionRange(editor.input.value.length, editor.input.value.length); } else if (!destroyed) setTimeout(focus, 0); };
        if (editor.input.isConnected) { editor.input.focus(); editor.input.select(); } else setTimeout(focus, 0);
    }

    const items = [...(rename ? [{ op: 'rename', label: 'Rename', disabled: false }] : []), ...menu.items];
    // Rename starts once the menu has closed: closing gives the focus back to ⋯, and an editor opened before that would lose it at once,
    // which a click-away takes for a way out (it saved and closed "briefly")
    let renameWanted = false;
    // (parent: a card inside a pop-over opens its menu without closing that)
    const pop = createPopover({ anchor: more, parent: more, name: 'card-menu', title: menu.label, menu: true,
        render: (body) => {
            for (const { op, label, disabled, note } of items) {
                if (note) { body.appendChild(el('div', { class: 'az-card__why' }, label)); continue; }
                body.appendChild(el('button', { type: 'button', role: 'menuitem', class: 'az-card__op', data: { op }, disabled: !!disabled,
                    on: { click: () => { if (op === 'rename') renameWanted = true; else menu.onOp(op); } } }, label));
            }
        },
        onClose: () => {
            if (destroyed) return;
            if (renameWanted) { renameWanted = false; startRename(title, true); }
            if (onMenuClose) onMenuClose();
        } });

    attachDrag({ row: li, handle: li, index, dragType, onMove });
    if (rename && rename.active !== undefined && rename.active !== null) startRename(rename.active, false);
    return { element: li, head, more, menuOpen: pop.isOpen, destroy: () => { destroyed = true; clearTimeout(openTimer); pop.destroy(); } };
}
