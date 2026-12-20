/**
 * "Connect an agent" by a request code (contract 0.10.0, 6.5 and 6.3): first the prompt the user gives to the agent, then the field for the
 * code the agent prints. On a loopback page one question comes before the prompt: where the agent runs, because that decides the address.
 *
 * The prompt holds an invitation that ends, so Copy asks the server for it anew. What is shown is copied at once, inside the press, which is
 * the only moment some browsers allow it, and again where the server's answer is another one.
 */
import { h, button, repaint } from './dom.js';
import { places, firstPrompt } from './connect-line.js';
import { OPEN_DATASET_FIRST, PASTE_HERE, UNENCRYPTED_PAGE, WSL } from './connect-words.js';
import { reachFacts } from './facts.js';
import { copyText } from '../utils/clipboard.js';
import { appRoot } from '../utils/app-url.js';
import { isDesktop } from '../utils/host-words.js';

/** The invitation of a prompt lives at least 30 minutes more when the server gives it (6.2). Counted from then, so a wrong clock ends none. */
const FRESH_MS = 25 * 60 * 1000;
const RENEW_MS = 20 * 60 * 1000;     // an open panel asks for the next one before
const NO_PROMPT = 'AnnZarro did not give a prompt. Try again.';
const AGAIN = 'The prompt was too old and is new now: press Copy once more.';
const NOT_COPIED = 'Could not copy: select the prompt and copy it.';

/**
 * @param {{api: object, getState: () => object, instance: () => string, isOpen: () => boolean, paste: (text: string) => Promise<string|null>,
 *   location?: object, copy?: Function, now?: () => number}} env - `paste` answers what to say where the code was not taken, '' for nothing, null where it was
 *   `hasDataset`: whether a dataset is open, which the agent could read
 */
export function createGiveSection(env) {
    const loc = env.location || globalThis.location;
    const copy = env.copy || copyText;
    const now = env.now || Date.now;
    let place = null;
    let given = null;           // {connect, at}: the server's last answer, and when it came by this computer's clock
    let asking = null;
    let failed = false;
    let said = '';
    let painted = null;
    let toShow = false;         // the user chose a place: its prompt is scrolled into view once it is there

    let program = {};
    const shell = globalThis.api;
    if (shell && typeof shell.getAppInfo === 'function') {
        Promise.resolve(shell.getAppInfo()).then((info) => { program = { cli: info && info.cliPath, platform: shell.platform }; refresh(); }, () => {});
    }

    const facts = () => reachFacts(loc, appRoot(), (env.getState() || {}).policy, env.instance(), isDesktop(), program);
    const status = h('span', { class: 'small text-muted', attrs: { role: 'status' } });
    const top = h('div');
    const field = h('textarea', { class: 'form-control form-control-sm agents-code-field', attrs: { id: 'agents-paste', rows: 3, autocomplete: 'off', autocapitalize: 'characters', spellcheck: 'false', 'aria-describedby': 'agents-paste-wrong' } }); // contract-value-ok: the lines of a pasted code, not limits.undosMax
    const wrong = h('div', { class: 'small text-danger mt-1', attrs: { id: 'agents-paste-wrong', role: 'alert' } });
    const go = button('Continue\u2026', () => submit(), { kind: 'primary', focusKey: 'paste-continue' });
    const pasteStep = h('div', { class: 'agents-step' },
        h('h4', { class: 'agents-step-title', text: '2. Allow an agent' }),
        h('label', { class: 'small', text: PASTE_HERE, attrs: { for: 'agents-paste' } }), field, wrong, h('div', { class: 'mt-1' }, go));
    const el = h('section', { class: 'agents-give', attrs: { 'aria-label': 'Connect an agent' } },
        h('h3', { class: 'agents-heading', text: 'Connect an agent' }), top, pasteStep);

    field.addEventListener('keydown', (event) => { if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); submit(); } });
    const say = (text) => { wrong.textContent = text; if (text) field.setAttribute('aria-invalid', 'true'); else field.removeAttribute('aria-invalid'); };
    field.addEventListener('input', () => say(''));

    let sending = false;
    async function submit() {
        if (sending) return;
        sending = true;
        say('');
        const text = field.value;
        try {
            const why = await env.paste(text);
            if (why === null) { if (field.value === text) field.value = ''; } else {
                say(why);
                if (why && wrong.scrollIntoView) wrong.scrollIntoView({ block: 'nearest' });       // the field may stand at the panel's end
            }
        } finally { sending = false; }
    }

    let renewal = null;
    function renewLater() {
        clearTimeout(renewal);
        renewal = setTimeout(() => { if (env.isOpen()) fetchGiven().then(refresh); }, RENEW_MS);
        if (renewal.unref) renewal.unref();       // Node tests end without waiting for it
    }
    /** The server's prompt, asked once at a time. */
    function fetchGiven() {
        asking ||= env.api.makePrompt().then((got) => { given = { connect: got.connect, at: now() }; failed = false; renewLater(); }, () => { failed = true; })
            .then(() => { asking = null; });
        return asking;
    }
    const live = () => !!given && now() - given.at < FRESH_MS;
    const compose = () => {
        try { return firstPrompt({ facts: facts(), place, connect: given ? given.connect : undefined }); } catch {
            // a value from AnnZarro has an unexpected form: no prompt is better than a wrong one, since it goes into a command
            return { kind: 'none', note: 'This AnnZarro sent a value the prompt cannot use safely, so no prompt is shown. Reload the page; if it stays, tell the administrator.' };
        }
    };

    async function copyPrompt() {
        const shown = compose();
        if (shown.kind !== 'text') return;
        const chosen = place;
        const before = given;
        const early = !shown.code || live() ? copy(shown.text) : false;       // one that may have ended is not given out
        let fresh = shown;
        if (shown.code) {
            await fetchGiven();
            fresh = compose();
            if (failed || place !== chosen || fresh.kind !== 'text') { refresh(); return; }
        }
        let done = await early;
        if (fresh.text !== shown.text || !done) {
            const newer = await copy(fresh.text);
            // a browser that copies only inside the press holds the one that was shown, which has not ended: it stays
            if (!newer && done) given = before;
            done = newer || done;
        }
        said = done ? 'Copied. Paste it into your agent\u2019s chat.' : early === false ? AGAIN : NOT_COPIED;
        refresh();
    }

    function question(choices) {
        const name = 'agents-place';
        return h('fieldset', { class: 'agents-question' }, h('legend', { class: 'small fw-semibold mb-1', text: 'Where does your agent run?' }),
            ...choices.map(([value, label]) => {
                const id = `${name}-${value}`;
                return h('div', { class: 'form-check' },
                    h('input', { class: 'form-check-input', attrs: { type: 'radio', name, id, value, checked: value === place }, data: { focusKey: id }, on: { change: () => { place = value; said = ''; toShow = true; refresh(); } } }),
                    h('label', { class: 'form-check-label small', text: label, attrs: { for: id } }));
            }));
    }

    function promptParts(shown, known) {
        const note = (text, kind = 'text-muted') => h('p', { class: `small ${kind} mb-1`, text });
        if (shown.kind === 'question') return [];
        if (shown.kind === 'none') return [note(shown.note, 'fw-semibold')];
        const notes = [shown.code !== false && known.plainHttpBeyondLoopback ? note(UNENCRYPTED_PAGE, 'fw-semibold') : null, shown.note ? note(shown.note) : null,
            shown.code !== false && known.desktop && known.platform === 'win32' ? note(WSL) : null];
        if (failed) return [...notes, h('p', { class: 'small text-danger mb-1', attrs: { role: 'alert' }, text: NO_PROMPT }), button('Try again', () => { failed = false; refresh(); }, { focusKey: 'give-again' })];
        if (shown.kind === 'needs_string') return [...notes, note('Asking AnnZarro for the prompt\u2026')];
        return [...notes, h('pre', { class: 'agents-line', text: shown.text, attrs: { tabindex: '0', 'aria-label': 'Prompt for your agent' } }),
            h('div', { class: 'd-flex align-items-center gap-2 mt-1' }, button('Copy', copyPrompt, { kind: 'primary', focusKey: 'give-copy' }), status),
            shown.code ? null : note('It needs no code. Its request then appears here, under Waiting for you.')];
    }

    function refresh() {
        const known = facts();
        const choices = places(known);
        const shown = compose();
        if (shown.kind === 'needs_string' && !failed && !asking && env.isOpen()) fetchGiven().then(refresh);
        pasteStep.hidden = shown.code === false;
        if (status.textContent !== said) status.textContent = said;
        const noDataset = !!env.hasDataset && !env.hasDataset();
        const key = JSON.stringify([noDataset, choices, place, shown, failed, known.platform]);
        if (key === painted) return;
        painted = key;
        const held = top.contains(document.activeElement);
        repaint(top, () => [h('h4', { class: 'agents-step-title', text: '1. Give your agent a prompt', attrs: { tabindex: '-1' } }),
            noDataset ? h('p', { class: 'small fw-semibold mb-1', text: OPEN_DATASET_FIRST }) : null, choices.length ? question(choices) : null, ...promptParts(shown, known)]);
        const last = toShow && shown.kind !== 'needs_string' && top.lastChild;
        if (last) { toShow = false; if (last.scrollIntoView) last.scrollIntoView({ block: 'nearest' }); }
        // the control that held the focus is gone (Try again): the next one to press, else the heading of the step
        if (held && !top.contains(document.activeElement)) (top.querySelector('button') || top.firstChild).focus({ preventScroll: true });
    }

    return {
        el, refresh,
        /** The panel was closed, or the page locked: the next opening asks for a prompt of its own. */
        forget() { clearTimeout(renewal); given = null; failed = false; said = ''; say(''); },
    };
}
