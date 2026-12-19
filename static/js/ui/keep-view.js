/**
 * Draw a pop-over body (or any host of a levels list) again in place, and leave the user's view of it where it was.
 *
 * A tick is a commit and the panel paints again, so the body is cleared and built anew. Every new element starts at scrollTop 0, which threw a
 * scrolled levels list back to its top after each tick, so several neighbouring levels could not be unticked in a row. One keeper per open surface:
 *
 *   const view = createViewKeeper(body);          // when the surface opens: the view starts at the top
 *   view.redraw(() => { D.clear(body); body.append(...build()); });
 *   view.reset();                                 // before a draw that is a new list (a search was typed): back to the top
 *
 * What it keeps across `redraw`:
 *  - the scroll of the host itself and of every `.az-levels__list` inside it, by order. A scroller is only recorded while it can scroll, so a paint
 *    in between that has no list yet (the plot's reply is awaited) does not forget the position: it is put back when the list returns;
 *  - the focus: a control inside a level row (`[data-id]`) is found again by the row's id, so a tick that adds or removes controls before the list
 *    (the pinned line, Untick empty groups, a search field) cannot move the focus to its neighbour; any other control by its index;
 *  - which `<details>` sections the user closed (by the section title).
 */
const FOCUSABLE = 'input, button, select';
const LISTS = '.az-levels__list';

/**
 * @param {HTMLElement} host - the body that is cleared and filled again
 * @param {{lists?: string, focusable?: string}} [o] - selectors of the inner scrollers and of the controls that can take the focus
 * @returns {{redraw: (build: () => void) => void, reset: () => void}}
 */
export function createViewKeeper(host, { lists = LISTS, focusable = FOCUSABLE } = {}) {
    let top = 0;                           // the host's scroll
    const inner = [];                      // the inner scrollers' scroll, by order
    let fresh = false;                     // the next draw is a new list: it starts at the top
    const closed = new Set();              // titles of the sections the user closed
    const controls = () => Array.from(host.querySelectorAll(focusable)).filter((e) => !e.disabled);
    const canScroll = (e) => e.scrollHeight > e.clientHeight;
    const titleOf = (d) => { const s = d.querySelector('summary'); return s ? s.textContent : ''; };

    function capture() {
        if (!fresh && canScroll(host)) top = host.scrollTop;
        if (!fresh) Array.from(host.querySelectorAll(lists)).forEach((e, i) => { if (canScroll(e)) inner[i] = e.scrollTop; });
        for (const d of Array.from(host.querySelectorAll('details'))) { const t = titleOf(d); if (t) { if (d.open) closed.delete(t); else closed.add(t); } }
        const active = host.ownerDocument && host.ownerDocument.activeElement;
        const row = active && active.closest ? active.closest('[data-id]') : null;
        const list = controls();
        if (row && host.contains(row) && row.dataset.id !== undefined) {
            return { id: row.dataset.id, nth: Array.from(row.querySelectorAll(focusable)).indexOf(active), index: list.indexOf(active) };
        }
        return { id: null, nth: -1, index: list.indexOf(active) };
    }

    function restore(focus) {
        for (const d of Array.from(host.querySelectorAll('details'))) if (closed.has(titleOf(d))) d.open = false;
        fresh = false;
        host.scrollTop = top;
        Array.from(host.querySelectorAll(lists)).forEach((e, i) => { if (inner[i] !== undefined) e.scrollTop = inner[i]; });
        let again = null;
        if (focus.id !== null && focus.nth >= 0) {
            const row = Array.from(host.querySelectorAll('[data-id]')).find((e) => e.dataset.id === focus.id);
            if (row) again = Array.from(row.querySelectorAll(focusable))[focus.nth] || null;
        }
        if (!again && focus.index >= 0) again = controls()[focus.index] || null;
        if (again && !again.disabled) again.focus({ preventScroll: true });
    }

    return {
        redraw(build) { const focus = capture(); build(); restore(focus); },
        reset() { top = 0; inner.length = 0; fresh = true; }
    };
}
