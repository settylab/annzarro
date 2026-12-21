/**
 * "Clear stale flag…" in the desktop app (design 2.7): an .h5ad file that a killed program left marked "open for writing" cannot be
 * opened by anything; the desktop app can clear the mark after one confirmation that says what it risks, and put it back (Undo).
 *
 * The routes exist on the desktop app's own server only, and every use here is behind `desktop`. Two places use it: the notice of a
 * file that would not open (main.js) and the Save dialog's lock line (save-in-dataset.js). Nothing here runs on its own.
 */
import { hw } from './utils/host-words.js';
import { isDesktop } from './utils/host-words.js';
import { csrfFetch } from './utils/csrf.js';
import { readJson } from './utils/load-scope.js';
import { storeName } from './utils/view-store.js';
import { appUrl } from './utils/app-url.js';
import { staleNoticeText, flagOffer, confirmLines, clearedNotice, restoredNotice, refusalText } from './utils/write-flag.js';

const BASE = '/api/v1/dataset/write-flag';
const url = (route, path) => `${appUrl(BASE + route)}?dataset_path=${encodeURIComponent(path)}`;

/**
 * @param {{notify: function, reopen: function(string): Promise<*>, changed?: function(string)}} env
 *   notify(title, message, type, duration, action); reopen(path): open the dataset again (the page's own entry point);
 *   changed(path): called after a clear or an undo (the Save dialog checks the lock again)
 */
export function createWriteFlagUi({ notify, reopen, changed = () => {} }) {
    let modal = null;
    const seen = new Map();        // path -> the server's answer of the failed open, to show its notice again after Cancel

    async function state(path) {
        try {
            const response = await csrfFetch(url('', path), { cache: 'no-store' });
            return response.ok ? await readJson(response, { fallback: null }) : null;
        } catch { return null; }
    }

    async function post(route, path) {
        try {
            const response = await csrfFetch(url(route, path), { method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ confirm: true }) });
            const body = await readJson(response, { fallback: null });
            return response.ok ? { ok: true, body } : { ok: false, reason: (body && body.reason) || 'error', message: (body && body.message) || (body && body.error) || '', body };
        } catch (error) {
            return { ok: false, reason: 'network', message: hw.unreachable, body: null, error };
        }
    }

    /** The confirmation; resolves true for "Clear the mark". Cancel has the focus. */
    function askToClear(path) {
        const lines = confirmLines(storeName(path) || path);
        return new Promise((resolve) => {
            if (modal) modal.remove();
            const el = document.createElement('div');
            el.className = 'modal fade';
            el.id = 'write-flag-modal';
            el.tabIndex = -1;
            el.setAttribute('aria-labelledby', 'write-flag-title');
            el.innerHTML = `<div class="modal-dialog"><div class="modal-content">
              <div class="modal-header"><h5 class="modal-title" id="write-flag-title"></h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button></div>
              <div class="modal-body small"><p class="wf-intro"></p><p class="wf-before mb-1"></p><ul class="wf-risks"></ul><p class="wf-keeps mb-0"></p></div>
              <div class="modal-footer"><button type="button" class="btn btn-warning wf-yes"></button>
                <button type="button" class="btn btn-outline-secondary wf-no"></button></div></div></div>`;
            el.querySelector('#write-flag-title').textContent = lines.title;
            el.querySelector('.wf-intro').textContent = lines.intro;
            el.querySelector('.wf-before').textContent = lines.before;
            for (const risk of lines.risks) {
                const li = document.createElement('li');
                li.textContent = risk;
                el.querySelector('.wf-risks').appendChild(li);
            }
            el.querySelector('.wf-keeps').textContent = lines.keeps;
            el.querySelector('.wf-yes').textContent = lines.yes;
            el.querySelector('.wf-no').textContent = lines.no;
            document.body.appendChild(el);
            modal = el;
            // the first answer wins: the buttons still take clicks while the dialog fades in or out, and a Cancel must stay a Cancel
            let answer = null;
            const bs = new window.bootstrap.Modal(el);
            const { hide } = bs;
            bs.hide = () => { answer ??= false; hide.call(bs); };       // every way to close comes here: Cancel, the cross, Escape, a click beside it
            el.querySelector('.wf-yes').addEventListener('click', () => { answer ??= true; bs.hide(); });
            el.querySelector('.wf-no').addEventListener('click', () => bs.hide());
            el.addEventListener('shown.bs.modal', () => el.querySelector('.wf-no').focus());
            el.addEventListener('hidden.bs.modal', () => { el.remove(); modal = null; resolve(answer === true); });
            bs.show();
        });
    }

    async function undo(path) {
        const reply = await post('/restore', path);
        const name = storeName(path) || path;
        if (reply.ok) {
            const said = restoredNotice(name);
            notify(said.title, said.message, said.type);
            changed(path);
            reopen(path).catch(() => {});             // flagged again: the open fails, with the notice and the action
        } else {
            notify('Mark not put back', refusalText(reply), 'error');
        }
        return reply;
    }

    /** Ask, clear, say how it went (with an Undo), and open the dataset again when it reads. */
    async function clear(path) {
        if (!(await askToClear(path))) {
            // Cancel keeps the way back: the notice (and its button) is shown again, unless the file is no longer marked
            if (seen.has(path)) {
                const again = await api.noticeFor({ data: seen.get(path) }, path);
                if (again) notify('Dataset not opened', `${path}\n${again.message}`, 'error', undefined, again.action);
            }
            return null;
        }
        const reply = await post('/clear', path);
        const name = storeName(path) || path;
        if (!reply.ok) { notify('Mark not cleared', refusalText(reply), 'error'); return reply; }
        seen.delete(path);
        const said = clearedNotice(name, !(reply.body && reply.body.reads === false), reply.body && reply.body.error);
        notify(said.title, said.message, said.type, undefined, { label: 'Undo', run: () => undo(path) });
        changed(path);
        if (reply.body && reply.body.reads !== false) reopen(path).catch(() => {});
        return reply;
    }

    const api = {
        clear, undo,
        /**
         * The notice of a dataset that would not open because of the mark: `{message, action}` (the sentence without the command, and the
         * button "Clear stale flag…" when the file is free), or null when this is not that case or not the desktop app.
         */
        async noticeFor(error, path) {
            const data = error && error.data;
            if (!isDesktop() || !data || data.reason !== 'stale_write_flag') return null;
            seen.set(path, data);
            const offer = flagOffer(await state(path));
            const base = staleNoticeText(data.error || (error && error.message));
            return {
                message: offer.text ? `${base} ${offer.text}` : base,
                action: offer.kind === 'clear' ? { label: 'Clear stale flag…', run: () => clear(path) } : undefined
            };
        }
    };
    return api;
}
