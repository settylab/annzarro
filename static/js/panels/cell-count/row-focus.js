/**
 * The keyboard focus of a set's open definition, over a redraw of the rows: the pop-over is built again then, with fields of its own.
 */

/** What holds the focus in `surface`, and what is typed in it; null where nothing there does. */
export function focusOf(surface) {
    const a = document.activeElement;
    if (!surface || !a || !surface.contains(a)) return null;
    return { field: a.dataset ? a.dataset.field || a.dataset.axis || '' : '', value: a.value, tag: a.tagName, type: a.type };
}

function refocus(surface, at) {
    const all = [...surface.querySelectorAll(at.tag.toLowerCase())].filter((e) => e.type === at.type);
    const hit = all.find((e) => (e.dataset.field || e.dataset.axis || '') === at.field && (at.tag === 'INPUT' && at.type === 'checkbox' ? e.value === at.value : true));
    if (hit) hit.focus({ preventScroll: true });
    return hit;
}

/** Give the focus back to the same field of the new surface. The search for a gene also keeps its text, and the list for it. */
export function giveBack(surface, at) {
    if (at.field !== 'item-search') { refocus(surface, at); return; }
    // the search field is there only after the row's selects are filled, which a microtask does
    queueMicrotask(() => {
        const field = refocus(surface, at);
        if (!field || !at.value) return;
        field.value = at.value;
        field.dispatchEvent(new Event('input', { bubbles: true }));
    });
}
