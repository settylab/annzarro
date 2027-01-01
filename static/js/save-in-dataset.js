/**
 * "In this dataset" in the Save panel set dialog (design 4.2 and design-091-panel-set-places.md section 4): saves the view as
 * a panel set stored inside the open dataset.
 *
 * It is one of the three destinations of the "Save to" group (save-destination.js): not there with no dataset open, there but
 * disabled with the reason where it cannot work (saving into datasets off, a read-only file, a style alone). A row of chips,
 * "In this dataset:", lists the dataset's own sets while the dataset is chosen; a click fills the name. The file's lock is
 * asked BEFORE the save (`write-check`): when the dataset is chosen, and when the window regains focus (the user closed the
 * other program and came back). The primary button, named "Save in dataset" while the dataset is chosen, writes nothing when
 * pressed: it asks once, in the dialog, with the overwrite, the write warning, the default question and, where locking cannot
 * be detected, the confirmation, all in one step. Nothing is held between dialogs.
 */
import { DataManager } from './data-manager.js';
import { PanelManager } from './panel-manager.js';
import { storeName } from './utils/view-store.js';
import { createDatasetSetsClient, describeSave, savedNotice, lockLine } from './utils/dataset-sets.js';
import { datasetRowReason } from './utils/set-places.js';
import { announceDatasetSetsChanged } from './dataset-sets-section.js';
import { isDesktop } from './utils/host-words.js';
import { answerButton } from './ui/card-dialog.js';

const el = (id) => document.getElementById(id);

/**
 * @param {{sessionManager: Object, notify: function, hideDialog: function, destination: Object, client?: Object}} env
 *   destination: the "Save to" group (save-destination.js)
 * @returns {{open: function(): Promise<void>, close: function(): void, ask: function(): Promise<void>}}
 */
export function createSaveInDataset({ sessionManager, notify, hideDialog, destination, writeFlag = null, client = createDatasetSetsClient() }) {
    let state = null;               // {path, label, list, check}; null where the dataset cannot be saved into
    let onFocus = null;
    let turn = 0;

    const primary = () => el('btn-confirm-session');
    const nameBox = () => el('session-name');
    const chosen = () => destination.current() === 'dataset';

    /** Why the dataset cannot be written to now (the list's refusal, else the lock check's), or null. */
    function refusalNow() {
        if (!state) return null;
        return !state.list.can_write ? state.list.refusal : (state.check && !state.check.can_write ? state.check.refusal : null);
    }

    /** The row, the lock line and the primary button follow the file's state. */
    function setButton() {
        const refusal = refusalNow();
        const b = primary();
        if (chosen()) {
            b.disabled = !!refusal;
            b.title = refusal ? refusal.message : '';
        }
        drawLock();
    }

    function drawLock() {
        const line = el('session-lock-line');
        const lock = lockLine(state && state.check);
        line.replaceChildren();
        line.hidden = !chosen() || !(lock.text || lock.holders);
        if (line.hidden) return;
        line.className = 'small mt-2 text-warning-emphasis';
        const text = document.createElement('span');
        text.textContent = lock.text;
        line.appendChild(text);
        if (lock.holders) {
            const who = document.createElement('div');
            who.textContent = lock.holders;
            line.appendChild(who);
        }
        const again = document.createElement('a');
        again.href = '#';
        again.className = 'dataset-lock-again ms-2';
        again.textContent = 'Check again';
        again.addEventListener('click', (e) => { e.preventDefault(); refreshCheck(); });
        line.appendChild(again);
        // the desktop app can clear a stale mark (write-flag-ui.js); only where no program has the file open
        if (lock.kind === 'stale' && writeFlag && isDesktop() && state.check.lock === 'free') {
            const clear = document.createElement('button');
            clear.type = 'button';
            clear.className = 'btn btn-sm btn-outline-secondary ms-2 dataset-clear-flag';
            clear.textContent = 'Clear stale flag\u2026';
            clear.addEventListener('click', () => writeFlag.clear(state.path));
            line.appendChild(clear);
        }
    }

    async function refreshCheck() {
        if (!state) return null;
        const mine = ++turn;
        const reply = await client.writeCheck(state.path);
        if (!state || mine !== turn) return null;
        if (reply.ok) state.check = reply.body;
        setButton();
        return state.check || null;
    }

    function drawChips() {
        const chips = el('dataset-session-suggestions');
        chips.replaceChildren();
        const usable = (state.list.sets || []).filter(s => !s.problem);
        el('dataset-existing-sessions').hidden = !usable.length;
        for (const item of usable) {
            const chip = document.createElement('span');
            chip.className = 'session-suggestion dataset-suggestion';
            chip.textContent = item.name || item.key;
            if (item.key === state.list.default) chip.classList.add('is-default');
            chip.addEventListener('click', () => {
                nameBox().value = item.name || item.key;
                chips.querySelectorAll('.highlighted').forEach(c => c.classList.remove('highlighted'));
                chip.classList.add('highlighted');
            });
            chips.appendChild(chip);
        }
    }

    function say(text, bad = true) {
        const ask = el('dataset-save-ask');
        ask.replaceChildren();
        ask.hidden = !text;
        if (!text) return;
        ask.className = `dataset-save-ask small mt-2 ${bad ? 'text-danger' : ''}`;
        ask.textContent = text;
    }

    /** The question, in the dialog; nothing is written until its button is pressed. */
    async function ask() {
        say('');
        if (!state || primary().disabled) return;
        const name = nameBox().value.trim();
        if (!name) { say('Enter a panel set name'); return; }
        const check = await refreshCheck();
        if (primary().disabled) { say(check && check.refusal ? check.refusal.message : ''); return; }
        const confirm = check && check.confirm ? check.confirm.message : null;
        renderAsk(name, { confirm, tick: null });
    }

    function renderAsk(name, { confirm, tick, read = false, changed = '' }) {
        const plan = describeSave({ name, label: state.label, sets: state.list.sets || [], defaultKey: state.list.default || null,
            offerTicked: tick, confirm });
        const box = el('dataset-save-ask');
        box.replaceChildren();
        box.hidden = false;
        box.className = 'dataset-save-ask small mt-2';
        for (const line of changed ? [changed, ...plan.lines] : plan.lines) {
            const p = document.createElement('div');
            p.textContent = line;
            box.appendChild(p);
        }
        const row = document.createElement('label');
        row.className = 'form-check mt-1';
        const check = document.createElement('input');
        check.type = 'checkbox';
        check.className = 'form-check-input dataset-offer-tick';
        check.checked = plan.offerTicked;
        const label = document.createElement('span');
        label.className = 'form-check-label';
        label.textContent = 'Offer this panel set when the dataset opens';
        row.append(check, label);
        box.appendChild(row);
        if (plan.replacedDefault) {
            const replaces = document.createElement('div');
            replaces.textContent = `It replaces "${plan.replacedDefault}" as the default.`;
            box.appendChild(replaces);
        }
        if (plan.confirm) {
            const warn = document.createElement('div');
            warn.className = 'text-warning-emphasis mt-1 dataset-confirm-lock';
            warn.textContent = plan.confirm;
            box.appendChild(warn);
        }
        const bar = document.createElement('div');
        bar.className = 'd-flex gap-2 mt-2';
        const go = document.createElement('button');
        go.type = 'button';
        go.className = 'btn btn-sm btn-primary dataset-save-go';
        go.textContent = plan.button;
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'btn btn-sm btn-outline-secondary dataset-save-cancel';
        cancel.textContent = 'Cancel';
        bar.append(go, cancel);
        box.appendChild(bar);
        check.addEventListener('change', () => renderAsk(name, { confirm, tick: check.checked, read: answer.counts(), changed }));
        cancel.addEventListener('click', () => say(''));
        const answer = answerButton(go);
        answer.ask(!read);      // what belongs to the press that asked does not answer; `read`: it has stood, and the tick draws it again
        go.addEventListener('click', () => { if (answer.counts()) save(name, plan, !!plan.confirm); });
        (plan.confirm ? cancel : go).focus();
    }

    async function save(name, plan, confirmed) {
        const box = el('dataset-save-ask');
        box.querySelectorAll('button').forEach(b => { b.disabled = true; });
        const mine = state;             // the dialog can be closed meanwhile, and opened again on another dataset
        const left = () => state !== mine || mine.closing;
        // what did not happen is said where it is read: in the dialog, or in a notice that stays once the dialog is left
        const unsaved = (words) => (left() ? notify('Panel set not saved', `"${name}" was not saved in ${mine.label}: ${words}`, 'warning', 0) : say(words));
        // a set is the view of the press (session-manager.js settledView): one of another dataset, opened under the dialog, is none for this one
        if (DataManager.getCurrentDataset() !== mine.path) { unsaved('Another dataset is open now. Close this window and save again.'); return; }
        const built = await sessionManager.buildPanelSet(name);
        if (built.status === 'error') { unsaved(built.message); return; }
        const reply = await client.save(mine.path, {
            name, set: built.sessionData, overwrite: plan.replaces, makeDefault: plan.defaultFlag, confirmUnlocked: confirmed
        });
        if (reply.ok) {
            if (state === mine) hideDialog();
            notify('Panel set saved', savedNotice(name, mine.label, plan.offerTicked), 'success');
            announceDatasetSetsChanged();
            return;
        }
        if (left()) { unsaved(reply.message); return; }
        if (reply.reason === 'confirm_needed' && reply.confirm) { renderAsk(name, { confirm: reply.confirm.message, tick: plan.offerTicked }); return; }
        if (reply.reason === 'in_use' || reply.reason === 'stale_write_flag') await refreshCheck();
        const list = reply.reason === 'exists' ? await client.list(mine.path) : null;
        if (!left() && list && list.ok) {      // another set stands there than the one the user was asked about: asked again, about that one
            state.list = list.body;
            renderAsk(name, { confirm: plan.confirm || null, tick: plan.offerTicked, changed: reply.message });
        } else unsaved(reply.message);
    }

    function close() {
        turn++;
        state = null;
        if (onFocus) { window.removeEventListener('focus', onFocus); onFocus = null; }
        el('dataset-existing-sessions').hidden = true;
        el('session-lock-line').hidden = true;
        el('dataset-save-ask').hidden = true;
        primary().disabled = false;
        primary().title = '';
        destination.setDatasetRow({ visible: false });
    }

    async function open() {
        close();
        const path = DataManager.getCurrentDataset();
        if (!path) return;
        const mine = turn;
        const reply = await client.list(path);
        if (mine !== turn) return;
        if (!reply.ok || !reply.body) return;
        const refusal = reply.body.refusal;
        // a style alone (no panel to store) is not tied to a dataset: the row says so
        const noPanels = !PanelManager.getAllPanels().length;
        const reason = noPanels ? 'style_only' : (refusal ? refusal.reason : null);
        const why = datasetRowReason(reason, refusal ? refusal.message : '');
        if (why) { destination.setDatasetRow({ visible: true, disabled: true, reason: why, plain: noPanels }); return; }
        const here = { path, label: storeName(path) || path, list: reply.body, check: null, closing: false };
        state = here;
        destination.setDatasetRow({ visible: true, disabled: false });
        drawChips();
        setButton();
        onFocus = () => { if (state && chosen()) refreshCheck(); };
        window.addEventListener('focus', onFocus);
        el('session-modal').addEventListener('hide.bs.modal', () => { here.closing = true; }, { once: true });      // it fades out: what is said in it is not read
        el('session-modal').addEventListener('hidden.bs.modal', close, { once: true });
        if (chosen()) await refreshCheck();
    }

    // choosing the dataset asks for the file's lock; choosing anything else puts the primary button back
    destination.onChange(() => {
        if (!state) return;
        primary().disabled = false;
        primary().title = '';
        if (chosen()) refreshCheck(); else { say(''); setButton(); }
    });

    /** The mark of `path` was cleared or put back: ask the file's lock again. */
    function recheck(path) { if (state && state.path === path) refreshCheck(); }

    return { open, close, recheck, ask };
}
