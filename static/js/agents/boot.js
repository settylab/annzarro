/**
 * Entry of the Agents interface. The page loads this module only when the server says agent connections are on (templates/index.html);
 * off, the page holds no agent script, button, lock icon or polling.
 *
 * Start: ask `hello` for the instance id (no proof needed; a 404 means no agent interface, and nothing is shown), take an unlock key
 * from the address when one is there (`#owner=`), exchange it for an owner token kept in this page's storage under the instance id,
 * take the key out of the address, and start the state polling. A page with no sign-in and no token is locked.
 */
import { appUrl } from '../utils/app-url.js';
import { ownNavigation } from '../utils/own-navigation.js';
import { DatasetState } from '../utils/dataset-state.js';
import { createAgentApi } from './api.js';
import { mountAgentsButton } from './button.js';
import { createController } from './controller.js';
import { createOwnerStore, ownerKeyFromFragment, withoutOwnerKey } from './owner.js';
import { registerDrawLane } from './draw-boot.js';

/** The stage document (the drawing lane's hidden frame) never runs this interface: it would poll, start a second stage and upload the stage's view. */
const inStage = (doc) => !!doc.querySelector('meta[name="annzarro-stage"]');

async function startAgents({ doc = document, loc = globalThis.location, storage = globalThis.localStorage, fetchImpl } = {}) {
    if (inStage(doc)) return null;
    const anchor = doc.getElementById('btn-open-link');
    if (!anchor) return null;
    // the unlock key leaves the address at once, before anything is awaited: it must not stay for the 5 minutes of its life in an address
    // the app copies into every history entry, whatever `hello` answers; it is kept in this variable for the exchange
    const key = ownerKeyFromFragment(loc.hash);
    if (key) {
        const clean = withoutOwnerKey(loc.href);
        // an own navigation: the view history takes any other address change for a link the user opened, and would reload the page
        if (clean) ownNavigation(() => loc.replace(clean));
    }
    let store = null;
    const api = createAgentApi({ fetchImpl, getOwner: () => (store ? store.get() : null), url: appUrl });
    let hello;
    try { hello = await api.hello(); } catch { return null; }
    if (!hello || !hello.annzarro || typeof hello.instance !== 'string') return null;
    store = createOwnerStore(storage, hello.instance);
    registerDrawLane();   // the drawing lane's hooks, before the controller first draws the panel

    const button = mountAgentsButton(anchor);
    const controller = createController({
        api, button, ownerStore: store, instance: hello.instance, location: loc,
        openDatasets: () => { const d = DatasetState.get(); return d && d.path && d.status === 'open' ? [{ path: d.path, label: d.label || d.path }] : []; },
    });

    if (key) {
        try { await controller.unlock(key); return controller; } catch { /* locked below */ }
    }
    await controller.start();
    return controller;
}

startAgents().catch((error) => console.warn('Agents interface did not start:', error));
