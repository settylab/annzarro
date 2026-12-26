/**
 * The page of a guest of a share link: one dataset, no lists, nothing kept on the server. The server says it on <body> (routes/static_routes.py) and
 * holds it; this only leaves out what would be refused, and says when the link does not open any more.
 */
import { Config } from '../config.js';
import { readJson, sleep } from './load-scope.js';

export const isGuest = (doc = globalThis.document) => !!(doc && doc.body && doc.body.classList && doc.body.classList.contains('az-guest'));

const OVER = new Set(['share_ended', 'share_waits', 'login_required']);
const ENDED = 'This link has ended.';

/** Seconds between two times the page asks for a dataset that is being read again: the server may take a minute (share_links.py, ANEW_S). */
const WAITS_S = [2, 4, 8, 10, 10, 10, 10, 10, 10];
let waiting = 0;

function put(doc, id, role, text) {
    if (doc.getElementById(id)) return;
    const bar = doc.createElement('div');
    bar.id = id;
    bar.className = 'build-notice';
    bar.setAttribute('role', role);
    bar.textContent = text;
    doc.querySelector('header').insertAdjacentElement('afterend', bar);
}

const say = (doc, text) => put(doc, 'share-over', 'alert', `${text} What is on this page stays until you close it.`);

/** The answer once the dataset can be read, or the last refusal. From the second wait on the page says that it goes on by itself. */
async function whenRead(doc, again, response, signal) {
    let said = false;
    try {
        for (const seconds of WAITS_S) {
            if (response.status !== 503 || (await readJson(response.clone(), { fallback: {} })).reason !== 'busy') break;
            if (seconds !== WAITS_S[0] && !said) {
                said = true;
                waiting += 1;
                put(doc, 'share-busy', 'status', 'AnnZarro is reading this dataset again. The page goes on by itself.');
            }
            await sleep(seconds * 1000, signal);
            response = await again();
        }
    } finally {
        if (said) waiting -= 1;
        const bar = !waiting && doc.getElementById('share-busy');
        if (bar) bar.remove();
    }
    return response;
}

/** In place of the way back to the sign-in page: a guest has none. */
export function installGuestPage(win = globalThis) {
    for (const key of ['SAVE_SESSION', 'LOAD_SESSION', 'LOAD_SESSION_KEY', 'OPEN_DATASET']) delete Config.KEYBOARD_SHORTCUTS[key];
    const ask = win.fetch.bind(win);
    win.fetch = async (input, init) => {
        const response = await whenRead(win.document, () => ask(input, init), await ask(input, init), init && init.signal);
        if (response.status === 401) {
            const { reason, error } = await readJson(response.clone(), { fallback: {} });
            if (OVER.has(reason)) say(win.document, reason === 'login_required' ? ENDED : error);
        }
        return response;
    };
}
