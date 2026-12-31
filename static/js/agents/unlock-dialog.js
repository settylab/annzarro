/**
 * The locked state (amendment 4, "The locked state"): a small lock icon on a loopback page, and the dialog it opens. The key is pasted
 * here or arrives in the address. The server keeps no count of wrong keys: each is refused and the right one still works.
 */
import { h, button } from './dom.js';
import { openDialog } from './modal.js';
import { ownerKeyFromPaste } from './owner.js';
import { commands, limits } from './contract.js';
import { minutes } from './connect-prompt.js';
import { AS_VISITOR, OWNER_ONLY, TOO_MANY_VISITORS, UNLOCK_ELSEWHERE, UNLOCK_OFF } from './connect-words.js';

// export-unused-ok: held to the contract by agents-contract-connect.test.mjs
export const UNLOCK_WORDS = Object.freeze({
    title: 'Agents are locked on this page.',
    why: 'AnnZarro has no sign-in here, so it needs to know that you are the person who started it.',
    signIn: 'Pages are locked only because this AnnZarro has no sign-in. With sign-in nobody unlocks anything: you sign in, and your agents are yours.',
    settings: 'Whoever runs this AnnZarro can turn sign-in on, let every visitor connect agents without a key (agent.visitors), or make an unlock last longer (agent.owner_max_age_h, agent.owner_idle_h).',
    how: 'On the computer where AnnZarro runs, as the same user, run this command and paste the key here:',
    command: commands.unlock,
    // the command prints the port; this page cannot know the server's own (a tunnel's near end is another)
    tunnel: 'Through an SSH tunnel: the tunnel must end at 127.0.0.1 on the port that command prints; after a restart of AnnZarro, make the tunnel again first.',
});

/** Told where this page's unlock ran its whole life (M3 contract 11), in place of nothing: today's text stands for every other lock. */
export const EXPIRED_NOTE = 'This page’s unlock has reached its end, so it is locked again.';

/** What to tell the user about a refused key. */
// export-unused-ok: held to the contract by agents-contract-connect.test.mjs
export function unlockProblem(error) {
    if (error && (error.status === 403 || error.status === 400 || error.status === 401)) return `That key did not work. A key works once, for ${minutes(limits.unlockKeyS)}, and not after a Lock: run “${commands.unlock}” again.`;
    return 'Could not unlock. Check that AnnZarro is still running, then try again.';
}

/**
 * @param {(key: string, accepted: () => boolean) => Promise<void>} unlock - throws when the key is refused; calls `accepted` once the server took
 *     it, before anything is unlocked. The dialog closes there, so Cancel is offered only while it still means something; false: cancelled
 * @param {string|null} [note] - what Lock could not do (it got no answer), told on the locked state
 * @param {{visitors?: boolean, goOn?: ((wanted: () => boolean) => Promise<void>)|null, mayUnlock?: boolean, unlockOff?: boolean}} [visiting] - whether visitors may have agents here,
 *     what goes on as one, whether a key may be sent from this page at all, and whether no command gives one
 */
export function openUnlockDialog(unlock, note = null, { visitors = false, goOn = null, mayUnlock = true, unlockOff = false } = {}) {
    const field = h('input', { class: 'form-control', attrs: { type: 'text', id: 'agents-unlock-key', autocomplete: 'off', spellcheck: 'false', 'aria-label': 'Unlock key' } });
    const byKey = [h('p', { class: 'small mb-1', text: UNLOCK_WORDS.how }),
        h('pre', { class: 'border rounded p-2 user-select-all' }, h('code', { text: UNLOCK_WORDS.command })), field,
        h('details', { class: 'small mt-2' }, h('summary', { text: 'Using an SSH tunnel?' }), h('p', { class: 'mb-0', text: UNLOCK_WORDS.tunnel }))];
    const dialog = openDialog({
        title: UNLOCK_WORDS.title,
        body: [...(note ? [h('p', { class: 'small', text: note, attrs: { role: 'status' } })] : []), h('p', { text: visitors || unlockOff ? UNLOCK_WORDS.why : OWNER_ONLY }),
            ...(mayUnlock ? byKey : [h('p', { class: 'small', text: unlockOff ? UNLOCK_OFF : UNLOCK_ELSEWHERE })]),
            h('p', { class: 'small mt-3 mb-1', text: UNLOCK_WORDS.signIn }), h('p', { class: 'small text-muted mb-0', text: UNLOCK_WORDS.settings })],
        footer: [],
        stays: true,
    });
    let checking = null;       // {cancelled}: the key on its way
    dialog.el.addEventListener('hide.bs.modal', () => { if (checking) checking.cancelled = true; });
    const go = async () => {
        if (checking) return;
        const key = ownerKeyFromPaste(field.value);
        if (!key) { dialog.setError('That does not look like an unlock key.'); return; }
        const mine = checking = { cancelled: false };
        dialog.setError('');
        try {
            await unlock(key, () => {
                if (mine.cancelled) return false;
                checking = null;
                field.value = '';
                dialog.hide();
                return true;
            });
        } catch (error) {
            dialog.setError(unlockProblem(error));
        } finally {
            if (checking === mine) checking = null;
        }
    };
    field.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    const visit = async () => {
        if (checking) return;
        const mine = checking = { cancelled: false };
        dialog.setError('');
        try {
            await goOn(() => !mine.cancelled);
            checking = null;
            dialog.hide();
        } catch (error) {
            dialog.setError(error && error.code === 'too_many_visitors' ? TOO_MANY_VISITORS : 'That did not work. Try again.');
        } finally {
            if (checking === mine) checking = null;
        }
    };
    dialog.el.querySelector('.modal-footer').append(...(goOn ? [button(AS_VISITOR, visit, { focusKey: 'visit' })] : []), button('Cancel', () => dialog.hide()), ...(mayUnlock ? [button('Unlock', go, { kind: 'primary', focusKey: 'unlock' })] : [])); // contract-value-ok: the focus key of the Unlock button, a name for the page, not the handshake purpose
    dialog.el.addEventListener('shown.bs.modal', () => { if (mayUnlock) field.focus(); });
    dialog.show();
    return dialog;
}
