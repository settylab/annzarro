/**
 * The focus and the text being typed in the pop-over of a set, kept while the rows are drawn again (sets.js `paint`). The end of
 * every drawing builds the open pop-over again: a gene or a number half typed was lost with its field.
 */

/** Which control of an open pop-over has the focus: its field name (or a level's value) and kind; `caret` while it is typed in, `regex` while its search reads a regular expression. */
function focusOf(surface, typing) {
    const a = document.activeElement;
    if (!surface || !a || !surface.contains(a)) return null;
    return { field: a.dataset ? a.dataset.field || a.dataset.axis || '' : '', value: a.value, tag: a.tagName, type: a.type,
        caret: a === typing ? [a.selectionStart, a.selectionEnd, a.selectionDirection] : null,
        regex: a.dataset.field === 'item-search' && !!surface.querySelector('.name-picker-regex.active') };
}

function refocus(surface, at, untaken) {
    const all = [...surface.querySelectorAll(at.tag.toLowerCase())].filter((e) => e.type === at.type);
    const hit = all.find((e) => (e.dataset.field || e.dataset.axis || '') === at.field && (at.tag === 'INPUT' && at.type === 'checkbox' ? e.value === at.value : true));
    if (!hit) return;
    hit.focus({ preventScroll: true });
    if (at.regex) surface.querySelector('.name-picker-regex').click();      // a new search field starts with the button off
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
    return {
        /**
         * Follow what is typed in a pop-over's content. Returns `close`, to call when the pop-over closes: Chromium reports a change of the
         * field typed in when it is removed (Escape, another mode, the panel closed, a redraw), WebKit does not. It is no answer of the user's.
         */
        watch(content) {
            let closed = false;
            content.addEventListener('change', (e) => { if (closed) e.stopPropagation(); }, true);
            content.addEventListener('input', (e) => { typing = ['text', 'search'].includes(e.target.type) ? e.target : null; });
            // a search takes nothing when it is left for its regular expression button, which gives the focus back
            content.addEventListener('change', (e) => { if (e.target.dataset.field !== 'item-search') typing = null; });
            return {
                close() { closed = true; },
                /** The pop-over was left for something else, though the field kept the focus (a press on a plot or a panel's header): its text is taken. */
                left() {
                    if (!typing || !content.contains(typing)) return;
                    closed = false;
                    typing.dispatchEvent(new Event('change', { bubbles: true }));
                }
            };
        },
        /** What was typed is stored. */
        taken() { typing = null; },
        /**
         * Take the pop-overs away (`remove`), remembering the focus of the open one's `surface` (null when none is open). `same`: it
         * comes back with the same set; another set keeps its own text.
         */
        leave(surface, same, remove) {
            due = surface ? due || focusOf(surface, typing) : null;
            if (due && !same) due.caret = due.regex = null;
            remove();
        },
        /** Give the focus and the text to `pop`, the same pop-over opened again. A condition's fields are made in a microtask, so after them. Null: its set is gone. */
        comeBack(pop) {
            heir = pop;
            queueMicrotask(() => {
                if (heir !== pop) return;
                const at = due;
                due = heir = null;
                if (at && pop && pop.surface) refocus(pop.surface, at, (field) => typing === field);
            });
        }
    };
}
