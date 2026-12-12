/**
 * Entry of the Agents interface. The page loads this module only when the server says agent connections are on (templates/index.html);
 * off, the page holds no agent script, button, lock icon or polling.
 *
 * Start: ask `hello` for the instance id (no proof needed; a 404 means no agent interface, and nothing is shown), take an unlock key
 * from the address when one is there (`#owner=`), exchange it for an owner token kept in this page's storage under the instance id,
 * take the key out of the address, and start the state polling. A page with no sign-in and no token is locked.
 */
import { appUrl } from '../utils/app-url.js';
import { DatasetState } from '../utils/dataset-state.js';
import { createAgentApi } from './api.js';
import { mountAgentsButton } from './button.js';
import { createController } from './controller.js';
import { createOwnerStore, ownerKeyFromFragment, withoutOwnerKey } from './owner.js';

export async function startAgents({ doc = document, loc = globalThis.location, storage = globalThis.localStorage, fetchImpl } = {}) {
    const anchor = doc.getElementById('btn-open-link');
    if (!anchor) return null;
    let store = null;
    const api = createAgentApi({ fetchImpl, getOwner: () => (store ? store.get() : null), url: appUrl });
    let hello;
    try { hello = await api.hello(); } catch { return null; }
    if (!hello || !hello.annzarro || typeof hello.instance !== 'string') return null;
    store = createOwnerStore(storage, hello.instance);

    const button = mountAgentsButton(anchor);
    const controller = createController({
        api, button, ownerStore: store, instance: hello.instance, location: loc,
        openDatasets: () => { const d = DatasetState.get(); return d && d.path && d.status === 'open' ? [{ path: d.path, label: d.label || d.path }] : []; },
    });

    const key = ownerKeyFromFragment(loc.hash);
    if (key) {
        // the key is single use: spend it now, and take it out of the address whatever the answer
        const clean = withoutOwnerKey(loc.href);
        if (clean) loc.replace(clean);
        try { await controller.unlock(key); return controller; } catch { /* locked below */ }
    }
    await controller.start();
    return controller;
}

startAgents().catch((error) => console.warn('Agents interface did not start:', error));
