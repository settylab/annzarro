/**
 * The ways to connect from before the request code (`panel-give.js`), until they are removed (contract 0.10.0, section 9).
 *
 * "Connect an agent" (amendment 1 item 3, amendment 2, amendment 4): the two questions where they change the text, the pairing code
 * with its countdown and Copy, and the text composed by `composePrompt`. The answers are kept in this browser for the next time. The
 * proxy field refuses credentials. Where the case makes no code (`--local`, the app), none is offered; where no agent can connect
 * this way, a notice says so and there is nothing to copy.
 */
import { h, button, repaint } from './dom.js';
import { ANSWER_REACH, composePrompt, questionFor, validateProxy, isAnswered, whereChoices, whereAnswer } from './connect-prompt.js';
import { reachFacts, DOCS_URL } from './facts.js';
import { copyText } from '../utils/clipboard.js';
import { appRoot } from '../utils/app-url.js';
import { isDesktop } from '../utils/host-words.js';

const STORE = 'annzarro-agent-connect-answers';

/** A proxy is kept only in a form that passes `validateProxy` (no credentials): what a user types on the way to a refused value is never stored. */
const keptProxy = (value) => (typeof value === 'string' && validateProxy(value).ok ? value : '');

function loadAnswers(storage) {
    try { const a = JSON.parse(storage.getItem(STORE) || '{}'); return a && typeof a === 'object' ? { where: a.where, reach: a.reach, proxy: keptProxy(a.proxy) } : {}; } catch { return {}; }
}

function radio(name, value, label, checked, onPick) {
    const id = `agents-q-${name}-${value}`;
    const input = h('input', { class: 'form-check-input', attrs: { type: 'radio', name: `agents-q-${name}`, id, value, checked }, data: { focusKey: id }, on: { change: () => onPick(value) } });
    return h('div', { class: 'form-check' }, input, h('label', { class: 'form-check-label', text: label, attrs: { for: id } }));
}

/**
 * @param {{api: object, getState: () => object, instance: () => string, dataset: () => string, location?: object, storage?: Storage, now?: () => number, onChanged: () => void, heading?: boolean}} env
 * @returns {{el: HTMLElement, refresh: () => void}}
 */
export function createConnectSection(env) {
    const loc = env.location || globalThis.location;
    const storage = env.storage || globalThis.localStorage;
    const now = env.now || Date.now;
    let answers = loadAnswers(storage);
    let message = '';
    let timer = null;
    // the code is shown once (M2-CONTRACT 3h item 1): the server's state says only that one is live; the text lives here, in this page's memory
    let shown = null;
    const el = h('section', { class: 'agents-connect', attrs: { 'aria-label': 'Connect an agent' } });
    const save = () => { try { storage.setItem(STORE, JSON.stringify({ ...answers, proxy: keptProxy(answers.proxy) })); } catch { /* not kept */ } };

    // the desktop app's own program, for the command its Connect text prints (the preload's getAppInfo)
    let program = {};
    const shell = globalThis.api;
    if (shell && typeof shell.getAppInfo === 'function') {
        Promise.resolve(shell.getAppInfo()).then((info) => { program = { cli: info && info.cliPath, platform: shell.platform }; if (env.getState()) render(); }, () => {});
    }

    function render() {
        const state = env.getState() || {};
        const facts = { ...reachFacts(loc, appRoot(), state.policy, env.instance(), isDesktop(), program), login: state.login === true };
        const live = state.pairing && state.pairing.live === true && Date.parse(state.pairing.expires) > now() ? state.pairing : null;
        // the server no longer holds it (redeemed, voided, expired): the text goes. A code made a moment ago may not be in the state yet: it stays until the state has shown it once
        if (shown && live && live.expires === shown.expires) shown.seen = true;
        if (!live && shown && (shown.seen || Date.parse(shown.expires) <= now())) shown = null;
        // a code this page made and the server still holds live; a live one the page does not hold (a reload, another tab) has no text to show
        const pairing = live && shown && shown.expires === live.expires ? { code: shown.code, expires: live.expires } : null;
        const gone = live && !pairing ? live : null;
        const q = questionFor(facts);
        if (q === 'where') answers = { ...answers, where: whereAnswer(facts, answers.where) };
        const proxy = validateProxy(answers.proxy);
        const parts = env.heading === false ? [] : [h('h3', { class: 'agents-heading', text: 'Connect an agent' })];
        // no answer changes these: one notice, no question, nothing to copy
        const always = q === null && !facts.desktop ? composePrompt({ facts, answers, dataset: env.dataset(), docsUrl: DOCS_URL }) : null;
        if (always && always.kind === 'refused') {
            parts.push(notice(always.text));
            repaint(el, () => parts);
            return;
        }
        if (q === 'where') {
            parts.push(h('fieldset', { class: 'agents-question' }, h('legend', { class: 'fs-6', text: 'Where does your agent run?' }),
                h('div', { class: 'small text-muted mb-1', text: 'Through an SSH tunnel, “this computer” is the one AnnZarro runs on; yours counts as another computer.' }),
                ...whereChoices(facts).map(([value, label]) => radio('where', value, label, answers.where === value, pick('where')))));
        } else if (q === 'reach') {
            const field = h('input', { class: 'form-control form-control-sm', attrs: { type: 'text', id: 'agents-proxy', value: answers.proxy || '', placeholder: 'socks5h://127.0.0.1:1080', autocomplete: 'off', spellcheck: 'false', 'aria-describedby': 'agents-proxy-msg' }, data: { focusKey: 'proxy' } });
            field.addEventListener('input', () => { answers = { ...answers, proxy: field.value }; save(); showProxyMessage(); });
            const msg = h('div', { class: 'form-text text-danger', attrs: { id: 'agents-proxy-msg', role: 'alert' } });
            const showProxyMessage = () => { const v = validateProxy(answers.proxy); msg.textContent = v.ok ? '' : v.message; syncMake(); };
            parts.push(h('fieldset', { class: 'agents-question' }, h('legend', { class: 'fs-6', text: `Can your agent open ${loc.origin} the way this browser does?` }),
                radio('reach', ANSWER_REACH.yes, 'Yes', answers.reach === ANSWER_REACH.yes, pick('reach')),
                radio('reach', ANSWER_REACH.proxy, 'Only through a proxy or VPN', answers.reach === ANSWER_REACH.proxy, pick('reach')),
                ...(answers.reach === ANSWER_REACH.proxy ? [h('label', { class: 'small mt-1', text: 'Proxy address, if you know it', attrs: { for: 'agents-proxy' } }), field, msg] : []),
                radio('reach', ANSWER_REACH.unsure, 'Not sure', answers.reach === ANSWER_REACH.unsure, pick('reach'))));
            if (!proxy.ok) msg.textContent = proxy.message;
        }
        const settled = isAnswered(facts, answers);
        const make = h('button', { class: 'btn btn-sm btn-primary', text: 'Make a pairing code', attrs: { type: 'button', id: 'agents-make-code' }, data: { focusKey: 'make-code' }, on: { click: makeCode } });
        const syncMake = () => { make.disabled = !settled || !validateProxy(answers.proxy).ok; };
        syncMake();
        try {
            const probe = settled ? composePrompt({ facts, answers, dataset: env.dataset(), code: 'AAAA-AAAA-AAAA-AAAA', docsUrl: DOCS_URL }) : null;
            const needsCodeNow = !!(probe && probe.needsCode);
            if (probe && probe.kind === 'refused') {
                parts.push(notice(probe.text), h('pre', { class: 'agents-prompt', attrs: { 'aria-label': 'Text to give your agent: none for this choice' } }));
            } else if (settled && !needsCodeNow) {
                const r = composePrompt({ facts, answers, dataset: env.dataset(), docsUrl: DOCS_URL });
                parts.push(promptBlock(r.text, null));
            } else if (pairing && settled && proxy.ok) {
                const r = composePrompt({ facts, answers, dataset: env.dataset(), code: pairing.code, docsUrl: DOCS_URL });
                parts.push(promptBlock(r.text, pairing));
            } else {
                if (gone && needsCodeNow) parts.push(h('p', { class: 'small', attrs: { id: 'agents-code-live', role: 'status' }, text: liveSentence(gone.expires) }));
                if (needsCodeNow) parts.push(make);                  // offered only once an answer calls for a code
            }
        } catch {
            // a value from the server has an unexpected form: no text is better than a wrong one (it is placed in commands)
            parts.push(h('div', { class: 'small text-danger', attrs: { role: 'alert' }, text: 'This AnnZarro sent a value the Connect text cannot use safely, so no text is shown. Reload the page; if it stays, tell the administrator.' }));
        }
        if (message) parts.push(h('div', { class: 'small text-danger mt-1', attrs: { role: 'alert' }, text: message }));
        repaint(el, () => parts);
        startCountdown(pairing);
    }

    /** Why no agent can connect this way: said to the user, outside any text to copy. */
    function notice(text) {
        return h('div', { class: 'alert alert-secondary small mb-1', attrs: { id: 'agents-dead-end', role: 'status' } },
            ...text.split('\n\n').map((part) => h('div', { text: part })));
    }

    function pick(key) {
        return (value) => { answers = { ...answers, [key]: value }; save(); render(); };
    }

    function promptBlock(text, pairing) {
        const pre = h('pre', { class: 'agents-prompt', text, attrs: { tabindex: '0', 'aria-label': 'Text to give your agent' } });
        const status = h('span', { class: 'small text-muted', attrs: { role: 'status' } });
        const countdown = h('span', { class: 'small', attrs: { id: 'agents-countdown' } });
        const row = h('div', { class: 'd-flex align-items-center gap-2 mt-1' },
            button('Copy', async () => { status.textContent = (await copyText(text)) ? 'Copied.' : 'Could not copy: select the text and copy it.'; }, { kind: 'primary', focusKey: 'copy-prompt' }),
            pairing ? button('Cancel code', async () => { shown = null; try { await env.api.voidPairing(); } catch { message = 'Could not cancel the code.'; } env.onChanged(); }, { focusKey: 'void-code' }) : null,
            pairing ? countdown : null, status);
        return h('div', {}, pre, row, pairing ? h('div', { class: 'small text-muted mt-1', text: 'This code is not a password. It works once, and you still have to allow the agent here.' }) : null);
    }

    async function makeCode() {
        message = '';
        try {
            const made = await env.api.makePairing();
            shown = made && typeof made.code === 'string' && typeof made.expires === 'string' ? { code: made.code, expires: made.expires, seen: false } : null;
        } catch (error) { message = error && error.status === 429 ? 'Too many codes. Wait a moment.' : 'Could not make a code. Try again.'; }
        env.onChanged();
    }

    /** After a reload: a code is live, and it was shown once. */
    function liveSentence(expires) {
        const at = new Date(expires);
        const time = `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`;
        return `A pairing code is live until ${time}. It was shown once. Make a new one if you no longer have it.`;
    }

    function startCountdown(pairing) {
        if (timer) { clearInterval(timer); timer = null; }
        const node = el.querySelector('#agents-countdown');
        if (!pairing || !node) return;
        const tick = () => {
            const left = Math.max(0, Math.round((Date.parse(pairing.expires) - now()) / 1000));
            node.textContent = left > 0 ? `valid ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} more` : 'expired'; // enum-scan-ok: the words shown for a pairing code that ran out, not a proposal end
            if (left <= 0) { clearInterval(timer); timer = null; env.onChanged(); }
        };
        tick();
        timer = setInterval(tick, 1000);
    }

    return { el, refresh: render, stop: () => { if (timer) clearInterval(timer); } };
}
