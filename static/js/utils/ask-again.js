/**
 * A dataset whose storage does not answer in time is refused with a 503 `storage_silent` before anything of it was read or
 * changed (annzarro/server/storage_look.py), and the server goes on waiting for the disk, once for all who ask. One that only had
 * to wake answers later: so what reads is asked again by itself until then, for a minute, and the page says what it waits for;
 * `annzarro export`, where nobody could press again, asks as long as its own time lasts.
 *
 * What writes is sent once: it would count seconds after the press, over what the user has done since.
 */
import { abortError, sleep } from './load-scope.js';
import { notify } from './notify.js';

const SILENT = 'storage_silent', MOST_S = 10;
export const LONGEST_S = 60;
/** The requests that read, or let the server read anew, though they are no GET. */
const READS = /^[^?]*\/data\/(cell_groups|gene_score|refresh)(\?|$)/;
const _given = new WeakSet();       // answers that came after asking again
const _under = new Set();            // the requests under way that read one dataset
let _waiting = 0, _said = null;

/** Whether `response` is the answer to a request that was asked again here: nobody asks once more. */
export const askedAgain = (response) => _given.has(response);

/** The dataset `next` has opened: what was asked of another waits no longer, and nothing more is asked for it. */
export function leaveOthers(next) { for (const one of _under) if (one.path !== next) one.leave(); }

const _datasetOf = (address) => (typeof address === 'string' ? new URLSearchParams(address.split('?')[1]).get('dataset_path') : null);

const _reason = (response) => response.clone().json().then((body) => body && body.reason, () => null);

/** Wrap `win.fetch`; what reads is asked again for `longest()` seconds. The signal of a request ends its waiting at once, and then nothing more is asked. */
export function installAskAgain({ win = globalThis, tell = notify, longest = () => LONGEST_S }) {
    const original = win.fetch.bind(win);
    win.fetch = async function patient(input, init) {
        const one = { path: _datasetOf(input) }, left = new Promise((_, end) => { one.leave = () => end(abortError('Another dataset is open')); });
        left.catch(() => {});       // it may be left while its first answer is awaited, or have that already
        if (one.path) _under.add(one);
        try { return await asked(input, init, left); } finally { _under.delete(one); }
    };
    async function asked(input, init, left) {
        const began = Date.now(), silent = async (reply) => reply.status === 503 && await _reason(reply) === SILENT;
        let response = await original(input, init);
        if (typeof input !== 'string' || ((init && init.method) || 'GET') !== 'GET' && !READS.test(input) || !await silent(response)) return response;
        if (!_waiting++) _said = tell('Storage', 'Waiting for the storage of this dataset.', 'info', 0);
        try {
            do {
                await Promise.race([sleep(Math.min(Number(response.headers.get('Retry-After')) || 1, MOST_S) * 1000, init && init.signal), left]);
                response = await original(input, init);
            } while (Date.now() - began < longest() * 1000 && await silent(response));
            _given.add(response);
            return response;
        } finally {
            if (!--_waiting && _said) _said();
        }
    }
    return () => { win.fetch = original; };
}
