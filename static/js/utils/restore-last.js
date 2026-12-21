/**
 * "Restore last session" on the welcome screen (design-desktop-shell.md, A3): the newest
 * last session promoted to one primary action above the dataset choices, with its dataset,
 * panel count and time, and "More..." (Load panel set) when there are others.
 *
 * The welcome screen listed the last sessions as cards below "Load saved panel set"; the
 * newest of them is now this action and is left out of that list, not shown twice. A session
 * that did not finish loading keeps its cautious card ("Restore with the default subset")
 * and gets no primary action; so does a link that was not opened. No last session: no button.
 *
 * The model is pure (Node tests: restore-last.test.mjs); the element is the page's.
 */
import { sessionSummary, savedWhen } from './last-sessions.js';

/**
 * @param {Array} sessions - SessionManager.listSessions(): saved sets and last sessions (isLastSession, entry)
 * @param {Date} [now]
 * @returns {{name: string, key: string, detail: string, others: number}|null}
 */
// export-unused-ok: the Node test (restore-last.test.mjs)
export function restoreLastModel(sessions, now = new Date()) {
    const last = (sessions || []).filter(s => s && s.isLastSession && s.entry);
    const newest = last[0];
    if (!newest || newest.entry.unfinished || (newest.entry.session && newest.entry.session.fromLink)) return null;
    return {
        name: newest.name,
        key: newest.entry.key,
        detail: `${sessionSummary(newest.entry)}, autosaved ${savedWhen(newest.entry, now)}`,
        others: last.length - 1
    };
}

/** The sessions the welcome list still shows: all but the one promoted to the action. */
function withoutPromoted(sessions, model) {
    return model ? (sessions || []).filter(s => s.name !== model.name) : sessions;
}

/**
 * Show the action for `sessions` (SessionManager.listSessions) in `host` and return what the list below still shows.
 * It runs whenever the panels change: the same offer is left as it is.
 * @param {HTMLElement|null} host
 * @param {Array} sessions
 * @param {{restore: Function}} actions - restore(key) => Promise<{status, message}>
 */
export function showRestoreLast(host, sessions, { restore }) {
    const model = restoreLastModel(sessions);
    const sig = JSON.stringify(model);
    if (host && host.dataset.sig !== sig) {
        host.dataset.sig = sig;
        const more = () => { const open = document.getElementById('btn-load-session'); if (open) open.click(); };
        renderRestoreLast(host, model, { restore, more });
    }
    return withoutPromoted(sessions, model);
}

/**
 * Fill `host` (the section) with the action, or hide it.
 * @param {HTMLElement} host
 * @param {Object|null} model - restoreLastModel()
 * @param {{restore: Function, more: Function}} actions - restore(key) => Promise<{status, message}>; more() opens Load panel set
 */
function renderRestoreLast(host, model, { restore, more }) {
    host.replaceChildren();
    host.hidden = !model;
    if (!model) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-primary btn-sm welcome-restore-btn';
    button.innerHTML = '<i class="fas fa-history" aria-hidden="true"></i> ';
    button.append('Restore last session');
    const detail = document.createElement('span');
    detail.className = 'welcome-restore-detail';
    detail.textContent = model.detail;
    const note = document.createElement('div');
    note.className = 'welcome-restore-note';
    note.setAttribute('role', 'status');
    button.addEventListener('click', async () => {
        note.textContent = '';
        button.disabled = true;
        try {
            const result = await restore(model.key);
            if (result && result.status && result.status !== 'success' && result.status !== 'no-data') {
                note.textContent = result.message || 'The session was not restored.';
            }
        } finally {
            if (host.contains(button)) button.disabled = false;
        }
    });
    const row = document.createElement('div');
    row.className = 'welcome-restore-row';
    row.append(button, detail);
    if (model.others > 0) {
        const moreButton = document.createElement('button');
        moreButton.type = 'button';
        moreButton.className = 'btn btn-link btn-sm welcome-restore-more';
        moreButton.textContent = 'More…';
        moreButton.title = 'Earlier sessions, and the saved panel sets (Load panel set)';
        moreButton.addEventListener('click', more);
        row.append(moreButton);
    }
    host.append(row, note);
}
