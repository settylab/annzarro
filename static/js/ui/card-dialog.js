/**
 * Two small helpers of the panel-set cards: a line where an action went wrong, and a question asked in the card before
 * something that cannot be undone. The Load dialog and the welcome list draw their cards the same way.
 */

/**
 * Say how a panel-set dialog action went wrong where it was asked: a line
 * in `host` (a card, or the save dialog), which stays until the next try.
 * A toast would sit outside the dialog's focus trap, away from the eyes.
 * @param {HTMLElement} host
 * @param {string} text - empty clears the line
 */
export function dialogNote(host, text) {
    if (!host) return;
    let note = host.querySelector('.dialog-note');
    if (!text) { if (note) note.remove(); return; }
    if (!note) {
        note = document.createElement('div');
        note.className = 'dialog-note small text-danger mt-2';
        note.setAttribute('role', 'alert');
        host.appendChild(note);
    }
    note.textContent = text;
}

// card -> cancels the question open in it
const openQuestions = new WeakMap();

/** Every open question below `root` is left, as by its Cancel. */
export function leaveQuestions(root) {
    for (const bar of root.querySelectorAll('.session-card-ask')) openQuestions.get(bar.parentElement)?.();
}

/**
 * Ask in a card, before something that cannot be undone: the card's
 * footer is replaced by the question and two buttons until answered.
 * (A notice would sit outside the dialog's focus trap.)
 * A card holds one question: a new one cancels the one that is open.
 * @param {HTMLElement} card
 * @param {string|Array<string|Node>} question
 * @param {string} yes - label of the confirming button
 * @param {string} [kind] - of the confirming button
 * @param {boolean} [stops] - the yes takes something away from an agent, so a press of it counts at once (agents/press-guard.js), as Cancel's always does
 * @returns {Promise<boolean>}
 */
export function askInCard(card, question, yes, kind = 'danger', stops = false) {
    return new Promise(resolve => {
        openQuestions.get(card)?.();
        dialogNote(card, '');
        const bar = document.createElement('div');
        bar.className = 'session-card-ask d-flex align-items-center gap-2 flex-wrap mt-2 small';
        bar.setAttribute('role', 'group');
        // `question` is a string, or a list of strings and nodes (a framed agent name inside the question)
        const parts = [].concat(question);
        bar.setAttribute('aria-label', parts.map((p) => (typeof p === 'string' ? p : p.textContent)).join(''));
        const text = document.createElement('span');
        text.append(...parts);
        const answer = (value) => { bar.remove(); openQuestions.delete(card); resolve(value); };
        openQuestions.set(card, () => answer(false));
        const confirmBtn = document.createElement('button');
        confirmBtn.type = 'button';
        confirmBtn.className = `btn btn-sm btn-${kind}`;
        confirmBtn.textContent = yes;
        if (stops) { confirmBtn.dataset.stops = ''; bar.dataset.takes = ''; }
        confirmBtn.addEventListener('click', (e) => { e.stopPropagation(); answer(true); });
        const cancelBtn = document.createElement('button');
        cancelBtn.type = 'button';
        cancelBtn.className = 'btn btn-sm btn-outline-secondary';
        cancelBtn.textContent = 'Cancel';
        cancelBtn.dataset.stops = '';
        cancelBtn.addEventListener('click', (e) => { e.stopPropagation(); answer(false); });
        bar.append(text, confirmBtn, cancelBtn);
        card.appendChild(bar);
        cancelBtn.focus();
    });
}
