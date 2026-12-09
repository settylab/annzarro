/**
 * "Save in dataset" in the Save Panel Set dialog (design 4.2): saves the view as a panel set stored inside the open dataset.
 *
 * The button is hidden where saving is off (policy) and where no dataset is open; where it cannot work it is disabled with
 * the reason as its tooltip. A second row of chips, "In this dataset:", lists the dataset's own sets; a click fills the name
 * and aims the dialog at the dataset. The file's lock is asked BEFORE the save (`write-check`): when the dialog opens, when
 * the dataset becomes the target, and when the window regains focus (the user closed the other program and came back).
 * Pressing the button writes nothing: it asks once, in the dialog, with the overwrite, the write warning, the default
 * question and, where locking cannot be detected, the confirmation, all in one step. Nothing is held between dialogs.
 */
import { DataManager } from './data-manager.js';
import { PanelManager } from './panel-manager.js';
import { storeName } from './utils/view-store.js';
import { createDatasetSetsClient, describeSave, savedNotice, lockLine, STYLE_ONLY_NOTE } from './utils/dataset-sets.js';
import { announceDatasetSetsChanged } from './dataset-sets-section.js';
import { isDesktop } from './write-flag-ui.js';

const el = (id) => document.getElementById(id);

/**
 * @param {{sessionManager: Object, notify: function, hideDialog: function, client?: Object}} env
 * @returns {{open: function(): Promise<void>, close: function(): void}}
 */
export function createSaveInDataset({ sessionManager, notify, hideDialog, writeFlag = null, client = createDatasetSetsClient() }) {
    let state = null;               // {path, label, list, check, aimed, off}
    let onFocus = null;
    let turn = 0;

    const button = () => el('btn-save-in-dataset');
    const nameBox = () => el('session-name');

    function setButton() {
        const b = button();
        if (!state || state.off) { b.hidden = true; return; }
        const refusal = !state.list.can_write ? state.list.refusal
            : (state.check && !state.check.can_write ? state.check.refusal : null);
        b.hidden = false;
        b.disabled = !!refusal;
        b.title = refusal ? refusal.message : 'Save this panel set inside the dataset (uns/annzarro)';
        b.classList.toggle('dataset-aimed', !!state.aimed && !refusal);
        drawLock();
    }

    function drawLock() {
        const line = el('session-lock-line');
        const lock = lockLine(state && state.check);
        line.replaceChildren();
        line.hidden = !(lock.text || lock.holders);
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
        if (!state || state.off) return null;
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
                state.aimed = true;
                setButton();
                refreshCheck();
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
        if (!state || state.off || button().disabled) return;
        state.aimed = true;
        const name = nameBox().value.trim();
        if (!PanelManager.getAllPanels().length) { say(STYLE_ONLY_NOTE); return; }
        if (!name) { say('Enter a panel set name'); return; }
        const check = await refreshCheck();
        if (button().disabled) { say(check && check.refusal ? check.refusal.message : ''); return; }
        const confirm = check && check.confirm ? check.confirm.message : null;
        renderAsk(name, { confirm, tick: null });
    }

    function renderAsk(name, { confirm, tick }) {
        const plan = describeSave({ name, label: state.label, sets: state.list.sets || [], defaultKey: state.list.default || null,
            offerTicked: tick, confirm });
        const box = el('dataset-save-ask');
        box.replaceChildren();
        box.hidden = false;
        box.className = 'dataset-save-ask small mt-2';
        for (const line of plan.lines) {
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
        check.addEventListener('change', () => renderAsk(name, { confirm, tick: check.checked }));
        cancel.addEventListener('click', () => say(''));
        go.addEventListener('click', () => save(name, plan, !!plan.confirm));
        (plan.confirm ? cancel : go).focus();
    }

    async function save(name, plan, confirmed) {
        const box = el('dataset-save-ask');
        box.querySelectorAll('button').forEach(b => { b.disabled = true; });
        const built = await sessionManager.buildPanelSet(name);
        if (built.status === 'error') { say(built.message); return; }
        const reply = await client.save(state.path, {
            name, set: built.sessionData, overwrite: plan.exists, makeDefault: plan.defaultFlag, confirmUnlocked: confirmed
        });
        if (reply.ok) {
            hideDialog();
            notify('Panel set saved', savedNotice(name, state.label, plan.offerTicked), 'success');
            announceDatasetSetsChanged();
            return;
        }
        if (reply.reason === 'confirm_needed' && reply.confirm) { renderAsk(name, { confirm: reply.confirm.message, tick: plan.offerTicked }); return; }
        if (reply.reason === 'in_use' || reply.reason === 'stale_write_flag') await refreshCheck();
        say(reply.message);
        if (reply.reason === 'exists') { const list = await client.list(state.path); if (list.ok) state.list = list.body; }
    }

    function close() {
        turn++;
        state = null;
        if (onFocus) { window.removeEventListener('focus', onFocus); onFocus = null; }
        button().hidden = true;
        el('dataset-existing-sessions').hidden = true;
        el('session-lock-line').hidden = true;
        el('dataset-save-ask').hidden = true;
    }

    async function open() {
        close();
        const path = DataManager.getCurrentDataset();
        if (!path) return;
        const mine = turn;
        const reply = await client.list(path);
        if (mine !== turn) return;
        if (!reply.ok || !reply.body || (reply.body.refusal && reply.body.refusal.reason === 'policy_off')) return;
        state = { path, label: storeName(path) || path, list: reply.body, check: null, aimed: false, off: false };
        button().onclick = ask;
        nameBox().addEventListener('input', () => { if (state) { state.aimed = false; setButton(); } }, { once: true });
        drawChips();
        setButton();
        onFocus = () => { if (state) refreshCheck(); };
        window.addEventListener('focus', onFocus);
        el('session-modal').addEventListener('hidden.bs.modal', close, { once: true });
        await refreshCheck();
    }

    /** The mark of `path` was cleared or put back: ask the file's lock again. */
    function recheck(path) { if (state && state.path === path) refreshCheck(); }

    return { open, close, recheck };
}
