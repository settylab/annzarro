/**
 * The inline name editor of AnnZarro: a text field with a check and a cross, and one set of rules for every way out.
 *
 *   Enter or the check          saves and leaves
 *   Escape or the cross         cancels and leaves (the pop-over's own Escape stands aside: the field is `data-az-own-escape`)
 *   Tab / Shift+Tab             saves, and tells the caller to edit the next / previous item (`onSave(text, +1 | -1)`)
 *   a click elsewhere           saves, once the click has landed
 *   Alt+C                       opens the color picker of the optional swatch
 *
 * A way out happens once, and only the first counts: Tab leaves (`finished`), and the blur of the old field, which a move of
 * a reused editor to the next row causes, finds it finished and schedules nothing. The caller `rearm()`s the editor when it puts it in place (before or after the move, in the same tick), so that blur can never close the next item's editor (the 0.8.0 bug). Where the focus lands after a click is
 * not asked: a click away saves, whatever takes the focus.
 *
 * The caller owns what saving means (`onSave`) and where the editor sits; this owns the controls and the rules.
 */

/**
 * @param {Object} opts
 * @param {(tag: string, props?: Object, ...kids: any[]) => HTMLElement} opts.el - the DOM helper (D.el)
 * @param {string} [opts.value] - the field's first text
 * @param {{input: string, ok: string, cancel: string}} opts.classes - class names of the three controls
 * @param {{field: string, ok: string, cancel: string, hint: string}} opts.labels - accessible names and the keys hint
 * @param {(text: string, move: number) => void} opts.onSave - the text; `move` is 0, or 1 / -1 after Tab / Shift+Tab
 * @param {() => void} opts.onCancel
 * @param {(text: string) => void} [opts.onInput]
 * @param {HTMLInputElement} [opts.swatch] - a color input shown beside the field; Alt+C and Escape work from the field and it
 * @returns {{input: HTMLInputElement, ok: HTMLElement, cancel: HTMLElement, attach: (container: HTMLElement) => void,
 *   save: () => void, rearm: () => void, hold: () => ?(() => void), isDone: () => boolean}} `attach` watches a container (the editor's box or row) for the click-away;
 *   `save` saves and leaves from outside (a closing pop-over); `rearm` makes an editor that was left (and is reused for another item) ready to be left again;
 *   `hold` is for `redrawAround`
 */
export function inlineRename({ el, value = '', classes, labels, onSave, onCancel, onInput, swatch }) {
    let finished = false;
    let box = null;                     // what `attach` watches: the editor with its controls
    let quiet = false;                  // the tick in which a reused editor is put in its new place: its blur is no click-away
    const input = el('input', { type: 'text', class: classes.input, value, autocomplete: 'off', spellcheck: 'false',
        title: labels.hint, data: { azOwnEscape: '' }, aria: { label: labels.field, description: labels.hint } });
    const ok = el('button', { type: 'button', class: classes.ok, title: 'Save the name', data: { azOwnEscape: '' }, aria: { label: labels.ok } }, '✓');
    const cancel = el('button', { type: 'button', class: classes.cancel, title: 'Cancel', data: { azOwnEscape: '' }, aria: { label: labels.cancel } }, '✕');

    /** Leave the field once: `keep` saves it, `move` (1 or -1) asks for the next or previous item's editor. */
    function leave(keep, move = 0) {
        if (finished) return;
        finished = true;
        if (keep) onSave(input.value, move); else onCancel();
    }
    const escape = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); leave(false); } };

    input.addEventListener('input', () => { if (onInput) onInput(input.value); });
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); leave(true); }
        else if (e.key === 'Tab') { e.preventDefault(); leave(true, e.shiftKey ? -1 : 1); }
        else if (e.altKey && e.key.toLowerCase() === 'c' && swatch) {
            e.preventDefault();
            if (typeof swatch.showPicker === 'function') { try { swatch.showPicker(); } catch { swatch.click(); } } else swatch.click();
        } else escape(e);
    });
    for (const b of [ok, cancel]) {
        b.addEventListener('keydown', escape);
        b.addEventListener('mousedown', (e) => e.preventDefault());       // a press keeps the focus in the field
    }
    if (swatch) {
        swatch.addEventListener('keydown', escape);
        swatch.dataset.azOwnEscape = '';
    }
    ok.addEventListener('click', () => leave(true));
    cancel.addEventListener('click', () => leave(false));

    /**
     * Leaving the field by a click saves it, after the click has landed (a redraw between press and release would take the
     * control pressed from under it): the first of the click, the release or a short timer decides. A blur of an editor that has
     * already been left is no click-away.
     */
    function attach(container) {
        box = container;
        container.addEventListener('focusout', (e) => {
            if (finished || quiet || (e.relatedTarget && container.contains(e.relatedTarget))) return;
            let done = false;
            const later = () => {
                if (done) return;
                done = true;
                document.removeEventListener('click', later, true);
                document.removeEventListener('pointerup', later, true);
                setTimeout(() => { if (!finished && input.isConnected) leave(true); }, 0);
            };
            document.addEventListener('click', later, true);
            document.addEventListener('pointerup', later, true);
            setTimeout(later, 350);
        });
    }

    const rearm = () => { finished = false; quiet = true; setTimeout(() => { quiet = false; }, 0); };

    /**
     * A redraw is about to take the editor out of the page and put it back: the blur it causes is no click elsewhere. Returns what
     * gives the focus, the text and the caret back, or null when the editor is not open or does not hold the focus.
     */
    function hold() {
        const focused = document.activeElement;
        if (finished || !box || !box.contains(focused)) return null;
        const { value, selectionStart, selectionEnd } = input;
        rearm();
        return () => {
            input.value = value;
            focused.focus({ preventScroll: true });
            if (focused === input) input.setSelectionRange(selectionStart, selectionEnd);
        };
    }

    return { input, ok, cancel, attach, save: () => leave(true), rearm, hold, isDone: () => finished };
}

/** Run `draw`, which makes the rows around some editors (null: not made yet) anew; one that is open stays open, as it was. */
export function redrawAround(editors, draw) {
    const back = editors.map((editor) => editor && editor.hold()).filter(Boolean);
    draw();
    back.forEach((restore) => restore());
}
