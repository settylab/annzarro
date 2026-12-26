/**
 * The page of a guest of a share link: one dataset, no lists, nothing kept on the server. The server says it on <body> (routes/static_routes.py) and
 * holds it; this only leaves out what would be refused, and says when the link does not open any more.
 */
import { Config } from '../config.js';
import { readJson } from './load-scope.js';

export const isGuest = (doc = globalThis.document) => !!(doc && doc.body && doc.body.classList && doc.body.classList.contains('az-guest'));

const OVER = new Set(['share_ended', 'share_waits', 'login_required']);
const ENDED = 'This link has ended.';

function say(doc, text) {
    if (doc.getElementById('share-over')) return;
    const bar = doc.createElement('div');
    bar.id = 'share-over';
    bar.className = 'build-notice';
    bar.setAttribute('role', 'alert');
    bar.textContent = `${text} What is on this page stays until you close it.`;
    doc.querySelector('header').insertAdjacentElement('afterend', bar);
}

/** In place of the way back to the sign-in page: a guest has none. */
export function installGuestPage(win = globalThis) {
    for (const key of ['SAVE_SESSION', 'LOAD_SESSION', 'LOAD_SESSION_KEY', 'OPEN_DATASET']) delete Config.KEYBOARD_SHORTCUTS[key];
    const ask = win.fetch.bind(win);
    win.fetch = async (input, init) => {
        const response = await ask(input, init);
        if (response.status === 401) {
            const { reason, error } = await readJson(response.clone(), { fallback: {} });
            if (OVER.has(reason)) say(win.document, reason === 'login_required' ? ENDED : error);
        }
        return response;
    };
}
