/**
 * A last session (utils/last-sessions.js) as an entry of the panel set
 * lists: the welcome screen's "Load Saved Panel Set" and the Load Panel Set
 * dialog. It says when it was autosaved, its dataset and panel count, and
 * whether it did not finish loading. It has the buttons of a saved set
 * (panelset-load-ui.js: Load, on the current dataset, add closed, Download);
 * one that did not finish also offers "Restore with the default subset".
 * Nothing is drawn until one of them is pressed. Download writes it as a panel set file, which restores nothing.
 */
import { sessionLabel, sessionSummary, unfinishedText } from './last-sessions.js';
import { createLoadActions } from '../panelset-load-ui.js';
import { currentCardTexts } from './place-facts.js';

function el(tag, attrs = {}, text = '') {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (k === 'class') node.className = v;
        else node.setAttribute(k, v);
    }
    if (text) node.textContent = text;
    return node;
}

/**
 * @param {Object} session - a listed last session (SessionManager.listSessions: name, entry, isLastSession)
 * @param {number} index - its place among the last sessions (0: the newest)
 * @param {Object} opts
 * @param {string} opts.className - 'session-item' (welcome) or 'session-card' (dialog)
 * @param {Function} opts.restore - ({mode, defaultSubset}) => Promise<{status, message}>; mode is the Load button used
 * @param {Promise<Object>} [opts.status] - the panel set status of its document (SessionManager.getPanelSetStatus), for the buttons
 * @param {Function} [opts.getCurrent] - what is open now (SessionManager.getCurrentDatasetInfo)
 * @param {Function} [opts.pageReady] - a promise while the page starts, else null
 * @param {Function} [opts.forget] - () => void; the entry is removed
 * @param {Function} [opts.download] - () => {status, message}; writes the session as a panel set file (restores nothing)
 * @param {Function} [opts.downloadFailure] - (result) => string; the line said when the download failed (default: its message)
 * @param {Function} [opts.done] - called after a restore that opened (the dialog closes)
 * @returns {HTMLElement}
 */
export function lastSessionElement(session, index, { className, restore, forget = null, download = null, downloadFailure = null, done = null,
    status = null, getCurrent = () => ({}), pageReady = () => null }) {
    const entry = session.entry;
    const root = el('div', { class: `${className} last-session${entry.unfinished ? ' last-session--unfinished' : ''}`,
        'data-session-name': session.name, 'data-last-session': entry.key });
    const label = sessionLabel(entry, index);
    const info = el('div', { class: 'last-session__info' });
    const title = el('div', { class: 'last-session__title' });
    // the whole label, wrapped rather than cut: the time in it is what tells one session from another
    title.appendChild(el('span', { class: 'last-session__label', title: label }, label));
    info.appendChild(title);
    info.appendChild(el('div', { class: 'last-session__summary truncate-text', title: sessionSummary(entry) }, sessionSummary(entry)));
    if (entry.unfinished) {
        const warn = el('div', { class: 'last-session__unfinished', role: 'note' });
        warn.appendChild(el('i', { class: 'fas fa-exclamation-triangle', 'aria-hidden': 'true' }));
        warn.appendChild(document.createTextNode(` ${unfinishedText(entry.unfinished)}`));
        info.appendChild(warn);
    }
    root.appendChild(info);
    const preview = el('button', { type: 'button', class: 'session-card-preview', 'data-session-name': session.name, 'data-set-label': label, disabled: '' });
    preview.innerHTML = '<div class="panel-preview-loading"><i class="fas fa-spinner fa-pulse"></i></div>';
    root.appendChild(preview);

    const note = el('div', { class: 'last-session__note', role: 'status' });
    const actions = el('div', { class: 'last-session__actions' });
    let fewer = null;
    const run = async (options) => {
        note.textContent = '';
        loadActions.setBusy(true);
        if (fewer) fewer.disabled = true;
        try {
            const result = await restore(options);
            if (result && result.status && result.status !== 'success' && result.status !== 'no-data') {
                note.textContent = result.message || 'The session was not restored.';
            } else if (done) {
                done();
            }
        } finally {
            if (root.isConnected) {
                loadActions.setBusy(false);
                if (fewer) fewer.disabled = false;
            }
        }
    };
    // the buttons of a saved set (panelset-load-ui.js): Load, on the current dataset, add closed, Download, and Forget in the last slot
    let forgetButton = null;
    if (forget) {
        forgetButton = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary load-icon-btn last-session-forget',
            title: currentCardTexts().forget, 'aria-label': 'Forget this session' });
        forgetButton.appendChild(el('i', { class: 'fas fa-trash-alt', 'aria-hidden': 'true' }));
        forgetButton.addEventListener('click', (e) => { e.stopPropagation(); forget(); root.remove(); });
    }
    const loadActions = createLoadActions({
        compact: className === 'session-item',
        kind: 'browser',
        remove: forgetButton,
        getCurrent,
        pageReady,
        onLoad: (mode) => run({ mode, defaultSubset: false }),
        download: download ? () => {
            note.textContent = '';
            const result = download();
            if (result && result.status && result.status !== 'success') {
                note.textContent = downloadFailure ? downloadFailure(result) : (result.message || 'The download failed.');
            }
        } : null
    });
    if (status) {
        Promise.resolve(status).then((st) => { if (st && root.isConnected) loadActions.update(st); }).catch(() => {});
        loadActions.setReady(status);
    }
    if (entry.unfinished) {
        fewer = el('button', { type: 'button', class: 'btn btn-sm btn-primary last-session-restore-default',
            title: "Open this session on the dataset's default subset (fewer cells) instead of the cells it was saved with" },
        'Restore with the default subset');
        fewer.addEventListener('click', (e) => { e.stopPropagation(); run({ mode: 'full', defaultSubset: true }); });
        actions.appendChild(fewer);
    }
    actions.appendChild(loadActions.el);
    root.appendChild(actions);
    root.appendChild(note);
    return root;
}
