/**
 * The owner proof of the page (amendment 4, "Unlocking a page").
 *
 * With login off a page proves it is the owner's by an unlock key: it arrives in the address as `#owner=<key>` (from `annzarro start`)
 * or is pasted from `annzarro agent unlock`. The page exchanges it once for an owner token, keeps the token in its own storage under the
 * instance id, removes the key from the address, and sends the token as the header `X-AnnZarro-Owner`. Never a cookie: browsers send a
 * cookie for 127.0.0.1 to every port of the machine, page storage is separate for each port.
 *
 * Pure apart from the storage and the address passed in.
 */

import { headers, pattern } from './contract.js';

export const OWNER_HEADER = headers.owner; // export-unused-ok: held to the contract by agents-contract-connect.test.mjs
const KEY_SHAPE = /^[A-Za-z0-9_-]{16,128}$/;
export const INSTANCE_SHAPE = pattern('instance'); // export-unused-ok: held to the contract by agents-contract-connect.test.mjs
const PREFIX = 'annzarro-agent-owner:';

/** The unlock key in a fragment (`#owner=KEY&…`), or null when absent or not shaped like a key. */
export function ownerKeyFromFragment(hash) {
    // the first value shaped like a key: `#owner=bad&owner=<key>` is read as the key (L26), and the address is cleaned of every `owner`
    const key = new URLSearchParams(String(hash || '').replace(/^#/, '')).getAll('owner').find((value) => KEY_SHAPE.test(value));
    return key || null;
}

/** What the user pasted into the unlock field: the key itself, or the whole address with `#owner=`; null when neither fits. */
export function ownerKeyFromPaste(text) {
    const trimmed = String(text || '').replace(/\s+/g, '');
    const inUrl = /#(?:[^#]*&)?owner=([A-Za-z0-9_-]+)/.exec(trimmed);
    const key = inUrl ? inUrl[1] : trimmed;
    return KEY_SHAPE.test(key) ? key : null;
}

/** The address with the `owner` fragment parameter removed, every other part kept; null when the address holds none. */
export function withoutOwnerKey(href) {
    const url = new URL(href);
    const params = new URLSearchParams(url.hash.replace(/^#/, ''));
    if (!params.has('owner')) return null;
    params.delete('owner');
    url.hash = params.toString();
    return url.pathname + url.search + (url.hash || '#');
}

/**
 * The owner token of one instance (under `root`, the mount path, when there is one), in the page's storage (a map when the storage refuses, so the page still works until it closes).
 * @param {Storage|null} storage
 * @param {string} instance - 32 hex characters
 * @param {string} [prefix] - what the store's names begin with (visitor.js keeps its secret in one of these too)
 */
export function createOwnerStore(storage, instance, root = '', prefix = PREFIX) {
    if (!INSTANCE_SHAPE.test(String(instance))) throw new Error('owner store: the instance id has an unexpected form');
    // Under a root path other AnnZarro instances may share this origin, so page storage: the key names the root, and what is dropped at
    // an unlock is only what this root's earlier runs kept (M2-CONTRACT 3h L18). At the root the key is as it always was.
    const scope = root ? `${prefix}${root}:` : prefix;
    const name = scope + instance;
    const ownRun = (key) => key.startsWith(scope) && INSTANCE_SHAPE.test(key.slice(scope.length));
    let memory = null;
    return {
        get() {
            // the memory copy serves a storage that refuses; with a working storage, what another tab cleared stays cleared (Lock)
            if (!storage) return memory;
            try { return storage.getItem(name) || null; } catch { return memory; }
        },
        set(token) {
            memory = token;
            try { if (storage) storage.setItem(name, token); } catch { /* kept in memory */ }
        },
        clear() {
            memory = null;
            try { if (storage) storage.removeItem(name); } catch { /* nothing to clear */ }
        },
        /** At unlock: the tokens kept for other instances belong to servers that are gone (or another run of this one). */
        dropOthers() {
            try {
                if (!storage) return;
                const stale = [];
                for (let i = 0; i < storage.length; i++) { const k = storage.key(i); if (k && ownRun(k) && k !== name) stale.push(k); }
                for (const k of stale) storage.removeItem(k);
            } catch { /* storage refused */ }
        },
        /** Another tab of this browser cleared the token (its Lock): `onCleared` runs here too. The event is raised in the other tabs only. */
        watch(onCleared, target = globalThis) {
            const handler = (event) => { if (event.key === name && !event.newValue) { memory = null; onCleared(); } };
            target.addEventListener('storage', handler);
            return () => target.removeEventListener('storage', handler);
        },
    };
}
