/**
 * Small helpers of the panel-set dialogs: a line where an action went wrong, a question asked in the card before something
 * that cannot be undone, and the press that answers such a question. The Load dialog and the welcome list draw their cards
 * the same way.
 */

/** The answer to a question counts for a press begun so long after the question came. */
const ANSWER_AFTER_MS = 600;

/**
 * A button that answers a question takes a press of its own: one begun after the question has stood for a moment. A key
 * held down is never one.
 * @param {HTMLElement} button
 * @returns {{ask: function(boolean): void, counts: function(): boolean}} ask: the question comes (true) or is taken back
 */
export function answerButton(button) {
    let timer = null;
    let yes = true;
    const counts = (now) => {
        yes = now;
        button.classList.toggle('disabled', !now);
        button.setAttribute('aria-disabled', String(!now));
    };
    button.addEventListener('keydown', (e) => {
        if ((e.key === 'Enter' || e.key === ' ') && (e.repeat || !yes)) e.preventDefault();
    });
    return {
        ask(on) {
            clearTimeout(timer);
            counts(!on);
            if (on) timer = setTimeout(counts, ANSWER_AFTER_MS, true);
        },
        counts: () => yes
    };
}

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

/**
 * Ask in a card, before something that cannot be undone: the card's
 * footer is replaced by the question and two buttons until answered.
 * (A notice would sit outside the dialog's focus trap.)
 * @param {HTMLElement} card
 * @param {string} question
 * @param {string} yes - label of the confirming button
 * @returns {Promise<boolean>}
 */
export function askInCard(card, question, yes) {
    return new Promise(resolve => {
        dialogNote(card, '');
        const bar = document.createElement('div');
        bar.className = 'session-card-ask d-flex align-items-center gap-2 flex-wrap mt-2 small';
        bar.setAttribute('role', 'group');
        bar.setAttribute('aria-label', question);
        const text = document.createElement('span');
        text.textContent = question;
        const answer = (value) => { bar.remove(); resolve(value); };
        const confirmBtn = document.createElement('button');
        confirmBtn.type = 'button';
        confirmBtn.className = 'btn btn-sm btn-danger';
        confirmBtn.textContent = yes;
        const own = answerButton(confirmBtn);
        own.ask(true);      // a double click on what asked, or on the question before, is no answer
        confirmBtn.addEventListener('click', (e) => { e.stopPropagation(); if (own.counts()) answer(true); });
        const cancelBtn = document.createElement('button');
        cancelBtn.type = 'button';
        cancelBtn.className = 'btn btn-sm btn-outline-secondary';
        cancelBtn.textContent = 'Cancel';
        cancelBtn.addEventListener('click', (e) => { e.stopPropagation(); answer(false); });
        bar.append(text, confirmBtn, cancelBtn);
        card.appendChild(bar);
        cancelBtn.focus();
    });
}
