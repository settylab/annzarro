/**
 * "Other ways to connect" (contract 0.10.0, 6.5, choice 2): for a program that speaks MCP itself, on a hosted https site only. The pairing code
 * with its countdown and Copy, and the text `composePrompt` makes of it. Where agents may not use the name of this page, a notice says so.
 */
import { h, button, repaint } from './dom.js';
import { composePrompt, oneLine } from './connect-prompt.js';
import { reachFacts, DOCS_URL } from './facts.js';
import { copyText } from '../utils/clipboard.js';
import { appRoot } from '../utils/app-url.js';

/** The name is not one AnnZarro accepts for agents, and no address for them is set: no code, no text (contract 3c). */
const HOST_UNKNOWN = (host) => `Agents cannot connect to this AnnZarro under the name ${host}. An administrator has to set "Address agents should use" first.`;

/**
 * @param {{api: object, getState: () => object, instance: () => string, dataset: () => string, location?: object, now?: () => number, onChanged: () => void}} env
 * @returns {{el: HTMLElement, refresh: () => void}}
 */
export function createConnectSection(env) {
    const loc = env.location || globalThis.location;
    const now = env.now || Date.now;
    let message = '';
    let timer = null;
    // the code is shown once (M2-CONTRACT 3h item 1): the server's state says only that one is live; the text lives here, in this page's memory
    let shown = null;
    const el = h('section', { class: 'agents-connect', attrs: { 'aria-label': 'Other ways to connect' } });

    function render() {
        const state = env.getState() || {};
        const facts = reachFacts(loc, appRoot(), state.policy, env.instance(), false);
        const live = state.pairing && state.pairing.live === true && Date.parse(state.pairing.expires) > now() ? state.pairing : null;
        // the server no longer holds it (redeemed, voided, expired): the text goes. A code made a moment ago may not be in the state yet: it stays until the state has shown it once
        if (shown && live && live.expires === shown.expires) shown.seen = true;
        if (!live && shown && (shown.seen || Date.parse(shown.expires) <= now())) shown = null;
        // a code this page made and the server still holds live; a live one the page does not hold (a reload, another tab) has no text to show
        const pairing = live && shown && shown.expires === live.expires ? { code: shown.code, expires: live.expires } : null;
        const parts = [];
        if (!facts.hosted) {
            // nothing: the panel hides the section
        } else if (facts.hostUnknown) {
            parts.push(h('div', { class: 'alert alert-secondary small mb-1', attrs: { id: 'agents-dead-end', role: 'status' }, text: HOST_UNKNOWN(oneLine(facts.browserHostname, 100)) }));
        } else if (pairing) {
            try {
                parts.push(promptBlock(composePrompt({ facts, dataset: env.dataset(), code: pairing.code, docsUrl: DOCS_URL })));
            } catch {
                // a value from the server has an unexpected form: no text is better than a wrong one
                parts.push(h('div', { class: 'small text-danger', attrs: { role: 'alert' }, text: 'This AnnZarro sent a value the Connect text cannot use safely, so no text is shown. Reload the page; if it stays, tell the administrator.' }));
            }
        } else {
            if (live) parts.push(h('p', { class: 'small', attrs: { id: 'agents-code-live', role: 'status' }, text: liveSentence(live.expires) }));
            parts.push(h('button', { class: 'btn btn-sm btn-primary', text: 'Make a pairing code', attrs: { type: 'button', id: 'agents-make-code' }, data: { focusKey: 'make-code' }, on: { click: makeCode } }));
        }
        if (message) parts.push(h('div', { class: 'small text-danger mt-1', attrs: { role: 'alert' }, text: message }));
        repaint(el, () => parts);
        startCountdown(pairing);
    }

    function promptBlock(text) {
        const pre = h('pre', { class: 'agents-prompt', text, attrs: { tabindex: '0', 'aria-label': 'Text to give your agent' } });
        const status = h('span', { class: 'small text-muted', attrs: { role: 'status' } });
        const countdown = h('span', { class: 'small', attrs: { id: 'agents-countdown' } });
        const row = h('div', { class: 'd-flex align-items-center gap-2 mt-1' },
            button('Copy', async () => { status.textContent = (await copyText(text)) ? 'Copied.' : 'Could not copy: select the text and copy it.'; }, { kind: 'primary', focusKey: 'copy-prompt' }),
            button('Cancel code', async () => { const code = shown; message = ''; try { await env.api.voidPairing(); if (shown === code) shown = null; } catch { message = 'Could not cancel the code.'; } env.onChanged(); }, { focusKey: 'void-code', attrs: { 'data-stops': '' } }),
            countdown, status);
        return h('div', {}, pre, row, h('div', { class: 'small text-muted mt-1', text: 'This code is not a password. It works once, and you still have to allow the agent here.' }));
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

    return { el, refresh: render };
}
