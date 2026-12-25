/**
 * The user pastes a request code (contract 0.10.0, 6.3 step 3): it is read, the dialog asks what the agent may have, and the code goes to the
 * server with the version of the state the user saw. An accepted one waits for its agent; a refused one says why beside the field.
 *
 * The version is the request's own where this code waits already, else the state's. A code the user decided on before needs one that only the
 * refusal tells (`409 state_moved`): it is kept for the next press, as long as the state is the one shown after that refusal.
 */
import { readRequestCode } from './request-code.js';
import { askPaste } from './paste-dialog.js';
import { PASTE_REFUSED } from './connect-words.js';
import { allowWithDatasets } from './choose-datasets.js';

/**
 * @param {object} env
 * @param {() => object|null} env.state - the state shown
 * @param {() => {path: string, label: string}[]} env.datasets
 * @param {() => string} env.page
 * @param {(call: Function) => Promise<any>} env.ask - sends a decision and gives its answer (`controller.js`)
 * @param {() => Promise<any>} env.look - asks for the state
 * @param {(error: Error) => string} env.notDone
 * @param {() => () => boolean} env.watch - its result says whether the page still shows the same user's agents, unlocked
 * @param {(id: string) => void} env.shown - the request's id, once the panel shows it
 * @returns {(text: string) => Promise<string|null>} what to say where the code was not taken ('' where there is nothing to say), null where it was
 */
export function createPasting({ state, datasets, page, ask, look, notDone, shown, watch = () => () => true }) {
    const refused = new Map();      // code -> {version, seen}

    const shownVersion = (code) => {
        const now = state() || {};
        const held = (now.requests || []).find((r) => r.request === code);
        return held ? held.version : now.version;
    };

    return async function paste(text) {
        const read = readRequestCode(text);
        if (read.error) return PASTE_REFUSED[read.error];
        const now = state();
        if (!now || document.querySelector('.agents-dialog')) return '';      // one question at a time
        const { code } = read;
        const seen = shownVersion(code);
        const told = refused.get(code);
        const version = told && told.seen === seen ? told.version : seen;
        let said = '';
        await allowWithDatasets(datasets(), {
            still: watch(),
            ask: (kept) => askPaste({ code, policy: now.policy || {}, agents: (now.grants || []).filter((g) => g.status === 'allowed'), ...kept }),
            send: async (answer) => {
                try { said = await send(code, version, answer); return null; } catch (error) { return error.refused; }
            },
        });
        return said;
    };

    /** What to say of it, null where it was taken; throws `{refused}` where the server named datasets that cannot be opened. */
    async function send(code, version, answer) {
        try {
            const row = await ask((api) => api.paste({ request: code, page: page(), version, ...answer }));
            refused.delete(code);
            await look();
            shown(row.id);
            return null;
        } catch (error) {
            if (error.code === 'locked') return '';
            if (error.data && error.data.refused) throw error.data;
            await look();
            if (error.data && typeof error.data.version === 'string') refused.set(code, { version: error.data.version, seen: shownVersion(code) });
            return PASTE_REFUSED[error.code] || notDone(error);
        }
    }
}
