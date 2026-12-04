/**
 * "Open link…": one small dialog that takes a pasted link (or a panel set's JSON), shows what it would open in one line, and opens it.
 * The line is the confirmation: opening replaces the view without a second question, and Back undoes it.
 *
 * The page gives the three things that need the page:
 *   preview(text)   -> Promise<{ok: boolean, message?: string, line?: string, where?: string, panelSet?: boolean, handle?: *}>
 *   open(handle)    -> Promise<void>        opens a link the preview accepted
 *   loadPanelSet(text) -> Promise<void>     shows a pasted panel set's Load card (as for an uploaded file)
 * A preview that is a link carries `details(host)`: the card of a panel set is always drawn in `host` (built by the page from the link's view,
 * with the panel-set loader's own parts) and says what the one line would; only what the card does not say (where the dataset is) stays
 * as text. The footer's Open is the one action.
 * Everything the preview says is written with `textContent`.
 */

/** @param {{preview: Function, open: Function, loadPanelSet: Function}} deps */
export function createOpenLinkDialog({ preview, open, loadPanelSet }) {
    let el = null;
    let modal = null;
    let seq = 0;
    let current = null;     // the preview the Open button would use: {handle, panelSet, text}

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
                <label class="form-label small" for="open-link-field">Paste a link, or a panel set's text</label>
                <textarea id="open-link-field" class="form-control form-control-sm" rows="3" spellcheck="false" autocomplete="off"
                  placeholder="https://…/?dataset_path=…#view=…"></textarea>
                <div class="form-text">A link from any AnnZarro server or app. Only its dataset and view are used; it opens here.</div>
                <div id="open-link-preview" class="open-link-preview small mt-2" role="status" aria-live="polite"></div>
                <div id="open-link-where" class="open-link-where small text-muted"></div>
                <div id="open-link-card" class="open-link-card session-card" hidden></div>
              </div>
              <div class="modal-footer">
                <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                <button type="button" class="btn btn-primary" id="open-link-open" disabled>Open</button>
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
        el.querySelector('#open-link-open').addEventListener('click', go);
        el.addEventListener('shown.bs.modal', () => field.focus());
        return el;
    }

    async function refresh() {
        const mine = ++seq;
        const text = el.querySelector('#open-link-field').value;
        const line = el.querySelector('#open-link-preview');
        const where = el.querySelector('#open-link-where');
        const button = el.querySelector('#open-link-open');
        current = null;
        const card = el.querySelector('#open-link-card');
        card.hidden = true;
        card.replaceChildren();
        button.disabled = true;
        button.textContent = 'Open';
        line.className = 'open-link-preview small mt-2';
        line.textContent = '';
        where.textContent = '';
        if (!text.trim()) return;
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
            return;
        }
        where.textContent = result.where || '';
        if (result.details) {
            // the card says what the line would: dataset, panels, version, server
            line.textContent = '';
            card.hidden = false;
            card.textContent = 'Reading…';
            try {
                await result.details(card);
            } catch (error) {
                card.textContent = error && error.message ? error.message : String(error);
            }
            if (mine !== seq) return;
        } else {
            line.textContent = result.line || '';
        }
        current = { handle: result.handle, panelSet: !!result.panelSet, text };
        button.textContent = result.panelSet ? 'Show panel set' : 'Open';
        button.disabled = false;
    }

    async function go() {
        const now = current;
        if (!now) return;
        el.querySelector('#open-link-open').disabled = true;
        modal.hide();
        if (now.panelSet) await loadPanelSet(now.text);
        else await open(now.handle);
    }

    return {
        /** Show the dialog, with `text` in the field (a pasted link) or empty. */
        show(text = '') {
            if (!el) build();
            if (!modal) modal = new bootstrap.Modal(el);
            el.querySelector('#open-link-field').value = text;
            modal.show();
            refresh();
        },
        /** For tests and the paste notice: whether the dialog is open. */
        isOpen() { return !!el && el.classList.contains('show'); }
    };
}
