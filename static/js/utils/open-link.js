/**
 * "Open link…": one small dialog that takes a pasted link (or a panel set's JSON), draws the card of what it would open, and opens it. The
 * card is the confirmation: opening replaces the view without a second question, and Back undoes it. The same dialog, in `ask` mode, is the
 * confirmation of a link opened from the address bar (design-next/portable-links.md, Amendment 1): no field, "Open this link?", Open
 * (focused), Cancel and a tick, "Don't ask again in this browser".
 *
 * The page gives the things that need the page:
 *   preview(text)   -> Promise<{ok: boolean, message?: string, where?: string, panelSet?: boolean, handle?: *, details?: Function}>
 *   open(handle, choice) -> Promise<void>   opens a link the preview accepted; `choice.size` is the heavy link's "Open N cells"
 *   loadPanelSet(text) -> Promise<void>     shows a pasted panel set's Load card (as for an uploaded file)
 *   settings        {available: boolean, get(): boolean, set(ask: boolean)}  "Ask before opening a link from the address bar"
 * `ask(result, options)` also asks the dataset's default panel set (design 4.4, a third mode of the same dialog): `options` gives the title,
 * the labels of Open, of the button that declines and of the tick ("Don't offer this again for this dataset"), and with `tickOnDecline` the tick
 * counts when the question is declined too (it only ever stops the question; nothing here opens anything by itself).
 * `details(host)` draws the card of a panel set in `host` (built by the page from the link's view, with the panel-set loader's own parts)
 * and resolves to null or, for a heavy link, `{subsample, openBlocked, cells}`: the guard's "Open N cells", whether the memory guard blocks it
 * (Open is then a try: enabled, not primary, not focused) and the cells it would show. Only what the card does not say (where the dataset is) stays as text. Everything the page says is written with `textContent`.
 */

import { hw } from './host-words.js';
import { count as fmt } from './count.js';

/** @param {{preview: Function, open: Function, loadPanelSet: Function, settings?: Object}} deps */
export function createOpenLinkDialog({ preview, open, loadPanelSet, settings = null }) {
    let el = null;
    let modal = null;
    let seq = 0;
    let current = null;     // what the Open button would use: {handle, panelSet, text}
    let pending = null;     // the address-bar question being asked: {resolve, tickOnDecline, shown}
    let sample = null;      // the heavy link's subsample size, or null

    function build() {
        el = document.createElement('div');
        el.className = 'modal fade';
        el.id = 'open-link-modal';
        el.tabIndex = -1;
        el.setAttribute('aria-hidden', 'true');
        el.setAttribute('aria-labelledby', 'open-link-title');
        el.innerHTML = `
          <div class="modal-dialog">
            <div class="modal-content">
              <div class="modal-header">
                <h5 class="modal-title" id="open-link-title">Open link</h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
              </div>
              <div class="modal-body">
                <div id="open-link-input">
                  <label class="form-label small" for="open-link-field">Paste a link, or a panel set's text</label>
                  <textarea id="open-link-field" class="form-control form-control-sm" rows="3" spellcheck="false" autocomplete="off"
                    placeholder="https://…/?dataset_path=…#view=…"></textarea>
                  <div class="form-text">A link from ${hw.anyAnnZarro}. Only its dataset and view are used; it opens here.</div>
                </div>
                <div id="open-link-preview" class="open-link-preview small mt-2" role="status" aria-live="polite"></div>
                <div id="open-link-card" class="open-link-card session-card" hidden></div>
                <div id="open-link-where" class="open-link-where small text-muted mt-1"></div>
                <div class="form-check small mt-2" id="open-link-tick-row" hidden>
                  <input class="form-check-input" type="checkbox" id="open-link-tick">
                  <label class="form-check-label" for="open-link-tick">Don't ask again in this browser</label>
                </div>
                <div class="form-check small mt-2" id="open-link-settings" hidden>
                  <input class="form-check-input" type="checkbox" id="open-link-ask">
                  <label class="form-check-label" for="open-link-ask">Ask before opening a link from the address bar</label>
                </div>
              </div>
              <div class="modal-footer">
                <button type="button" class="btn btn-primary" id="open-link-open" disabled>Open</button>
                <button type="button" class="btn btn-outline-primary" id="open-link-sample" hidden></button>
                <button type="button" class="btn btn-outline-secondary" id="open-link-cancel">Cancel</button>
              </div>
            </div>
          </div>`;
        document.body.appendChild(el);
        const field = el.querySelector('#open-link-field');
        const schedule = () => { clearTimeout(schedule.timer); schedule.timer = setTimeout(refresh, 150); };
        field.addEventListener('input', schedule);
        field.addEventListener('paste', () => setTimeout(refresh, 0));
        field.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); go(); }
        });
        el.querySelector('#open-link-open').addEventListener('click', () => go());
        el.querySelector('#open-link-sample').addEventListener('click', () => go(sample));
        el.querySelector('#open-link-cancel').addEventListener('click', () => { modal.hide(); });
        el.querySelector('#open-link-ask').addEventListener('change', (e) => { if (settings) settings.set(e.target.checked); });
        el.addEventListener('shown.bs.modal', () => {
            if (pending) {
                // the default button, unless the card says a memory block (a try): then the sample, else Cancel
                const sampleB = el.querySelector('#open-link-sample'), open = el.querySelector('#open-link-open');
                const tries = open.classList.contains('btn-outline-secondary');
                (tries ? (sampleB.hidden ? el.querySelector('#open-link-cancel') : sampleB) : open).focus();
            }
            else el.querySelector('#open-link-field').focus();
        });
        el.addEventListener('show.bs.modal', () => { if (pending) pending.shown = true; });
        // closed any other way (Escape, the cross, a click outside) is Cancel; the end of an earlier showing is no answer to a question not shown yet
        el.addEventListener('hidden.bs.modal', () => {
            if (pending && pending.shown) {
                const p = pending;
                pending = null;
                const tick = p.tickOnDecline && el.querySelector('#open-link-tick').checked && !el.querySelector('#open-link-tick-row').hidden;
                p.resolve({ pick: 'cancel', tick: !!tick });
            }
        });
        return el;
    }

    /** The parts of the dialog that depend on the mode: Open link… (a field, the settings box) or the address-bar question. */
    function mode(asking, options = {}) {
        el.querySelector('#open-link-title').textContent = asking ? (options.title || 'Open this link?') : 'Open link';
        el.querySelector('#open-link-cancel').textContent = (asking && options.declineLabel) || 'Cancel';
        el.querySelector('label[for="open-link-tick"]').textContent = (asking && options.tickLabel) || "Don't ask again in this browser";
        el.dataset.tickAlways = asking && options.tickLabel ? 'true' : '';
        el.querySelector('#open-link-input').hidden = asking;
        el.querySelector('#open-link-settings').hidden = asking || !(settings && settings.available);
        el.querySelector('#open-link-tick-row').hidden = true;
        el.querySelector('#open-link-tick').checked = false;
        if (settings) el.querySelector('#open-link-ask').checked = !!settings.get();
        el.dataset.mode = asking ? 'ask' : 'open';
        reset();
    }

    function reset() {
        const card = el.querySelector('#open-link-card');
        card.hidden = true;
        card.replaceChildren();
        const line = el.querySelector('#open-link-preview');
        line.className = 'open-link-preview small mt-2';
        line.textContent = '';
        el.querySelector('#open-link-where').textContent = '';
        const open = el.querySelector('#open-link-open');
        open.disabled = true;
        open.textContent = (el.dataset.mode === 'ask' && el.dataset.openLabel) || 'Open';
        sample = null;
        el.querySelector('#open-link-sample').hidden = true;
        current = null;
    }

    /** Draw the card of `result` and arm the buttons it asks for; false when it was overtaken. */
    async function present(result, mine, { text = '' } = {}) {
        const line = el.querySelector('#open-link-preview');
        const card = el.querySelector('#open-link-card');
        const button = el.querySelector('#open-link-open');
        el.querySelector('#open-link-where').textContent = result.where || '';
        let heavy = null;
        if (result.details) {
            line.textContent = '';
            card.hidden = false;
            card.textContent = 'Reading…';
            try {
                heavy = await result.details(card);
            } catch (error) {
                card.textContent = error && error.message ? error.message : String(error);
            }
            if (mine !== seq) return false;
        } else {
            line.textContent = result.line || '';
        }
        const blocked = !!(heavy && heavy.openBlocked);
        current = { handle: result.handle, panelSet: !!result.panelSet, text, grant: blocked ? Number(heavy.cells) || 0 : 0 };
        button.textContent = result.panelSet ? 'Show panel set' : (el.dataset.openLabel || 'Open');
        // a memory block is a try, not a refusal: Open is enabled, but not primary, and the focus goes to the guard's sample, else to Cancel
        button.disabled = false;
        button.className = blocked ? 'btn btn-outline-secondary' : 'btn btn-primary';
        sample = heavy && heavy.subsample ? heavy.subsample : null;
        const sampleButton = el.querySelector('#open-link-sample');
        sampleButton.hidden = !sample;
        sampleButton.textContent = sample ? `Open ${fmt(sample)} cells` : '';
        if (sample && blocked) { sampleButton.className = 'btn btn-primary'; }
        else sampleButton.className = 'btn btn-outline-primary';
        // a heavy link asks whatever was ticked: the tick is for ordinary links
        el.querySelector('#open-link-tick-row').hidden = !(el.dataset.mode === 'ask' && (el.dataset.tickAlways === 'true' || (settings && settings.available && !heavy)));
        // the question of an address-bar link is one Enter from Open (also when the modal finishes showing after the card is drawn)
        const focusOn = () => (blocked ? (sample ? sampleButton : el.querySelector('#open-link-cancel')) : button);
        if (pending) { focusOn().focus(); setTimeout(() => { if (pending) focusOn().focus(); }, 400); }
        return true;
    }

    async function refresh() {
        const mine = ++seq;
        const text = el.querySelector('#open-link-field').value;
        reset();
        if (!text.trim()) return;
        const line = el.querySelector('#open-link-preview');
        line.textContent = 'Reading…';
        let result;
        try {
            result = await preview(text);
        } catch (error) {
            result = { ok: false, message: error && error.message ? error.message : String(error) };
        }
        if (mine !== seq) return;
        if (!result.ok) {
            line.className = 'open-link-preview small mt-2 text-danger';
            line.textContent = result.message || '';
            if (result.address) {       // the desktop app hands a link to another address to the browser (electron/main.js)
                const away = Object.assign(document.createElement('a'), { href: result.address, target: '_blank', rel: 'noopener noreferrer',
                    className: 'btn btn-sm btn-outline-primary ms-2', textContent: 'Open in browser' });
                line.append(away);
            }
            return;
        }
        await present(result, mine, { text });
    }

    async function go(size) {
        const now = current;
        if (!now) return;
        el.querySelector('#open-link-open').disabled = true;
        // Open on a heavy link that the memory guard blocked is a try: the page lets the plots that load pass the guard without a second question
        const grant = now.grant && !size ? now.grant : 0;
        if (pending) {
            const p = pending;
            pending = null;
            const tick = el.querySelector('#open-link-tick').checked && !el.querySelector('#open-link-tick-row').hidden;
            modal.hide();
            p.resolve({ pick: size ? 'sample' : 'open', size: size || null, tick, grant });
            return;
        }
        modal.hide();
        if (now.panelSet) await loadPanelSet(now.text);
        else await open(now.handle, { ...(size ? { size } : {}), grant });
    }

    function ensure() {
        if (!el) build();
        if (modal) return;
        modal = new bootstrap.Modal(el);
        const { hide } = modal;
        // every way to close comes here, and the first answer counts: Open still shows while the dialog fades, and has nothing to open
        modal.hide = () => { current = null; seq++; hide.call(modal); };
    }

    return {
        /** Show the dialog, with `text` in the field (a pasted link) or empty. */
        show(text = '') {
            ensure();
            el.dataset.openLabel = '';
            mode(false);
            el.querySelector('#open-link-field').value = text;
            modal.show();
            refresh();
        },
        /**
         * The address-bar question: the card of `result` (a preview that is a link), with Open, Cancel and the tick. Resolves to
         * `{pick: 'open'|'sample'|'cancel', size, tick}`.
         */
        ask(result, options = {}) {
            ensure();
            if (pending) { const p = pending; pending = null; p.resolve({ pick: 'cancel', tick: false }); }
            el.dataset.openLabel = options.openLabel || '';
            mode(true, options);
            return new Promise((resolve) => {
                const mine = ++seq;
                pending = { resolve, tickOnDecline: !!options.tickOnDecline, shown: false };
                modal.show();
                present(result, mine);
            });
        },
        /** For tests and the paste notice: whether the dialog is open. */
        isOpen() { return !!el && el.classList.contains('show'); }
    };
}
