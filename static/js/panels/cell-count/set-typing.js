/**
 * The focus and the text being typed in the pop-over of a set, kept while the rows are drawn again (sets.js `paint`). The end of
 * every drawing builds the open pop-over again: a gene or a number half typed was lost with its field.
 */

/** Which control of an open pop-over has the focus: its field name (or a level's value) and kind; `caret` while it is typed in. */
function focusOf(surface, typing) {
    const a = document.activeElement;
    if (!surface || !a || !surface.contains(a)) return null;
    return { field: a.dataset ? a.dataset.field || a.dataset.axis || '' : '', value: a.value, tag: a.tagName, type: a.type,
        caret: a === typing ? [a.selectionStart, a.selectionEnd, a.selectionDirection] : null };
}

function refocus(surface, at, untaken) {
    const all = [...surface.querySelectorAll(at.tag.toLowerCase())].filter((e) => e.type === at.type);
    const hit = all.find((e) => (e.dataset.field || e.dataset.axis || '') === at.field && (at.tag === 'INPUT' && at.type === 'checkbox' ? e.value === at.value : true));
    if (!hit) return;
    hit.focus({ preventScroll: true });
    if (!at.caret) return;
    // what was being typed goes on in the new field, and a search runs again for it
    hit.value = at.value;
    hit.setSelectionRange(...at.caret);
    hit.dispatchEvent(new Event('input', { bubbles: true }));
    // the browser reports no change of a text that a script put there: leaving the field takes it all the same
    hit.addEventListener('blur', () => { if (untaken(hit)) hit.dispatchEvent(new Event('change', { bubbles: true })); });
}

export function createTypingKeeper() {
    /** the text field being typed in, until what it holds is taken */
    let typing = null;
    /** the focus still to be given back (a second redraw may come before it was) */
    let due = null;
    /** the pop-over it is given to: the last one opened, when the rows are drawn more than once before that */
    let heir = null;
    let leaving = false;
    return {
        /** Follow what is typed in a pop-over's content. */
        watch(content) {
            content.addEventListener('input', (e) => { typing = ['text', 'search'].includes(e.target.type) ? e.target : null; });
            content.addEventListener('change', () => { typing = null; });
        },
        /** What was typed is stored. */
        taken() { typing = null; },
        /** Whether a redraw takes the fields away now: the browser reports a change of the one typed in, which is no answer of the user's. */
        leaving: () => leaving,
        /**
         * Take the pop-overs away (`remove`), remembering the focus of the open one's `surface` (null when none is open). `same`: it
         * comes back with the same set; another set keeps its own text.
         */
        leave(surface, same, remove) {
            due = surface ? due || focusOf(surface, typing) : null;
            if (due && !same) due.caret = null;
            leaving = true;
            try { remove(); } finally { leaving = false; }
        },
        /** Give the focus and the text to `pop`, the same pop-over opened again. A condition's fields are made in a microtask, so after them. Null: its set is gone. */
        comeBack(pop) {
            heir = pop;
            queueMicrotask(() => {
                if (heir !== pop) return;
                const at = due;
                due = heir = null;
                if (at && pop && pop.surface) refocus(pop.surface, at, (field) => typing === field && !leaving);
            });
        }
    };
}
