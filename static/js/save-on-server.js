/**
 * "On this server" (or this computer) in the Save panel set dialog: the name box with its chips, and the save itself.
 *
 * The dialog opens at once; the chips come when the server has listed the sets. From the press on Save until the answer the button
 * says "Saving…" and takes no second press, and after a while the note says that there is no answer and whether anything was
 * sent. Closed before anything was sent, nothing is saved and a notice says so; closed after that, one says what comes of it.
 */
import { canModify, lockReason, failureLine } from './utils/session-permissions.js';
import { refusedNameText, overwriteTargets, savedSetNamed } from './utils/panel-set-name.js';
import { currentPlaceTexts } from './utils/place-facts.js';
import { savedNoticeFor } from './utils/set-places.js';
import { tellLate, notKnown, neverKnown, closedFirst } from './utils/late-answer.js';

const el = (id) => document.getElementById(id);
const NOT_YET = 'AnnZarro has not answered, so nothing is saved yet.';

/**
 * @param {{sessionManager: Object, notify: function, hideDialog: function, destination: Object, invalid: function, sanitize: function, pending: function}} env
 *   destination: the "Save to" group (save-destination.js); pending: says that the dataset's fingerprint was not there yet
 * @returns {{open: function(): void, ask: function(): Promise<void>}}
 */
export function createSaveOnServer({ sessionManager, notify, hideDialog, destination, invalid, sanitize, pending }) {
    let saving = null;       // the save of this dialog under way: {sent, late, shut, notice}
    let turn = 0;            // the dialog's openings: what a list says for an earlier one is not drawn
    let names = [];          // the sets this user may overwrite

    const nameBox = () => el('session-name');
    /** Whether `it` can still be told in the dialog: open, and at this place. */
    const here = (it) => !it.shut && destination.current() === 'server';

    function say(text, tone = 'text-danger') {
        const note = el('session-save-note');
        note.hidden = !text;
        note.className = `small mt-2 ${tone}`;
        note.textContent = text;
    }

    function drawChips() {
        const typed = nameBox().value.toLowerCase();
        const shown = names.filter((name) => name.toLowerCase().includes(typed));
        el('session-suggestions').replaceChildren(...shown.map((name) => {
            const chip = document.createElement('span');
            chip.className = 'session-suggestion';
            chip.textContent = name;
            chip.addEventListener('click', () => {
                nameBox().value = name;
                document.querySelectorAll('.session-suggestion').forEach((other) => other.classList.remove('highlighted'));
                chip.classList.add('highlighted');
            });
            return chip;
        }));
        el('existing-sessions').style.display = shown.length ? 'block' : 'none';
    }

    /** The question whether to overwrite is taken back; the button has its own word again. */
    function disarm() {
        delete nameBox().dataset.overwrite;
        if (saving) return;
        destination.setBusy(false);
        say('');
    }

    /** The dialog is about to be shown: an empty name box, no question, and the chips when they come. */
    function open() {
        const mine = ++turn;
        names = [];
        nameBox().value = '';
        disarm();
        drawChips();
        nameBox().oninput = () => { if (nameBox().dataset.overwrite) disarm(); drawChips(); };
        nameBox().onkeydown = (e) => {      // Enter presses the primary button
            if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); el('btn-confirm-session').click(); }
        };
        el('session-modal').addEventListener('hide.bs.modal', shut, { once: true });
        sessionManager.listSessions().then((sessions) => {
            if (mine !== turn) return;
            names = overwriteTargets(sessions).map((s) => s.name);      // no autosave, and no name that would lead straight to a refusal
            drawChips();
        });
    }

    /** The dialog is closed: a save that was sent goes on and is told of outside it, another one ends. */
    function shut() {
        turn++;
        const it = saving;
        saving = null;
        destination.setBusy(false);
        if (!it) return;
        it.shut = true;
        if (!it.sent) notify(...closedFirst(it.name));
        else if (it.late) tell(it);
    }

    /** There is no answer yet: in the dialog, or of a save that was sent in a notice once that is closed or at another place. */
    function tell(it) {
        it.late = true;
        if (here(it)) say(it.sent ? notKnown('this panel set is saved') : NOT_YET, 'text-warning-emphasis');
        else if (it.sent) it.notice = notify('Panel set', notKnown(`"${it.name}" is saved`), 'warning', 0);
    }

    async function ask() {
        if (saving) return;
        const box = nameBox();
        const typed = box.value.trim();
        const refused = typed ? refusedNameText(typed) : 'Enter a panel set name';
        if (refused) { invalid(box, refused); return; }
        const it = saving = { name: sanitize(typed), sent: false, late: false, shut: false, notice: null };
        destination.setBusy(true);
        say('');
        let result;
        try {
            result = await tellLate(save(it), () => tell(it));
        } catch (error) {
            result = { status: 'error', message: error.message };
        }
        if (it.notice) el(it.notice)?.remove();
        if (!it.shut) {
            saving = null;
            destination.setBusy(false);
            say('');
        }
        if (!result) return;      // closed before it was sent, and told of there
        if (result.taken) {
            if (!here(it)) { notify('Panel set not saved', `A panel set named "${it.name}" already exists.`, 'warning', 0); return; }
            // a name collision: the button becomes Overwrite, in the dialog; another name disarms it
            if (sanitize(box.value.trim()) !== it.name) return;
            box.dataset.overwrite = it.name.toLowerCase();
            el('btn-confirm-session').textContent = 'Overwrite';
            say(`A panel set named "${it.name}" already exists. Overwrite replaces it; or type another name.`, 'text-warning-emphasis');
        } else if (result.locked) {
            if (here(it)) invalid(box, `"${it.name}": ${result.locked}`);
            else notify('Panel set not saved', `"${it.name}": ${result.locked}`, 'warning', 0);
        } else if (result.status === 'success') {
            if (here(it)) hideDialog();
            notify('Panel set saved', savedNoticeFor('server', it.name, currentPlaceTexts()), 'success');
            if (result.fingerprintPending) pending();
        } else if (result.unanswered) {
            if (here(it)) say(neverKnown('this panel set is saved'), 'text-warning-emphasis');
            else notify('Panel set', neverKnown(`"${it.name}" is saved`), 'warning', 0);
        } else {
            const line = failureLine(result, 'Saving this panel set');
            if (!here(it)) notify('Panel set not saved', `"${it.name}": ${line}`, 'error');
            else say(line);
        }
    }

    /** What came of it: `{taken}` where the name exists and was not asked about, `{locked}` where it is not the user's to replace, null where the dialog was closed first. */
    async function save(it) {
        const agreed = nameBox().dataset.overwrite === it.name.toLowerCase();
        delete nameBox().dataset.overwrite;
        // an autosave is not a name to collide with: the same name saves a new set beside it
        const existing = savedSetNamed(await sessionManager.listSessions(), it.name);
        if (it.shut) return null;
        if (existing && !canModify(existing)) return { locked: lockReason(existing) };      // the server would refuse: said before anything is asked
        if (existing && !agreed) return { taken: true };
        const built = await sessionManager.buildPanelSet(it.name);      // waits for what is known of the store
        if (it.shut) return null;
        if (built.status === 'error') return built;
        it.sent = true;      // and nothing is waited for from here on: this very set is sent
        if (it.late) tell(it);
        return sessionManager.saveSession(it.name, built);
    }

    return { open, ask };
}
