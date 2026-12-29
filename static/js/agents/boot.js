/**
 * Entry of the Agents interface. The page loads this module only when the server says agent connections are on (templates/index.html);
 * off, the page holds no agent script, button, lock icon or polling.
 *
 * Start: ask `hello` for the instance id (no proof needed; a 404 means no agent interface, and nothing is shown), take an unlock key
 * from the address when one is there (`#owner=`), exchange it for an owner token kept in this page's storage under the instance id,
 * take the key out of the address, and start the state polling. A page with no sign-in and no token is locked; where `hello` says that
 * visitors may have agents, its user can go on as a visitor (visitor.js).
 */
import { addedFrom } from './drawn-add.js';
import { appUrl } from '../utils/app-url.js';
import { ownNavigation } from '../utils/own-navigation.js';
import { DatasetState } from '../utils/dataset-state.js';
import { createAgentApi } from './api.js';
import { mountAgentsButton } from './button.js';
import { createController } from './controller.js';
import { createProposals, acceptProposal, compareViews } from './proposal-apply.js';
import { proposalCard } from './proposal-card.js';
import { createWaitingNotice } from './waiting-notice.js';
import { proposalHost } from '../app/proposal-host.js';
import { createOwnerStore, ownerKeyFromFragment, withoutOwnerKey } from './owner.js';
import { createVisitorStore, proofHeaders } from './visitor.js';
import { setOwnerProof } from '../utils/python-script.js';
import { isLoopbackHost } from './connect-prompt.js';
import { appRoot } from '../utils/app-url.js';
import { registerDrawLane } from './draw-boot.js';
import { SessionManager } from '../session-manager.js';
import { isDesktop } from '../utils/host-words.js';
import { createLaneReporter } from './desktop-page.js';
import { createPageIdentity } from './page-identity.js';
import { createTold } from './told.js';

/** The stage document (the drawing lane's hidden frame) never runs this interface: it would poll, start a second stage and upload the stage's view. */
const inStage = (doc) => !!doc.querySelector('meta[name="annzarro-stage"]');

/** Under a mount path other instances may share this origin and its local storage: the token then lives in this tab's own storage (L18). */
const defaultStorage = (root) => (root ? globalThis.sessionStorage : globalThis.localStorage);

/** A storage of the browser, or null where it refuses. */
const area = (name) => { try { return globalThis[name]; } catch { return null; } };
/** The other tabs of this browser, told of each stop (api.js); null where the browser has no such channel. */
const otherTabs = () => { try { return new globalThis.BroadcastChannel('annzarro-agent-stops'); } catch { return null; } };

async function startAgents({ doc = document, loc = globalThis.location, storage = defaultStorage(appRoot(doc)), fetchImpl } = {}) {
    if (inStage(doc)) return null;
    const anchor = doc.getElementById('btn-open-link');
    if (!anchor) return null;
    // the unlock key leaves the address at once, before anything is awaited: it must not stay for the life of the key in an address
    // the app copies into every history entry, whatever `hello` answers; it is kept in this variable for the exchange
    let key = ownerKeyFromFragment(loc.hash);
    // the desktop app holds the owner token itself and adds it to this page's requests: the page takes no key and stores nothing
    const desktop = isDesktop(doc);
    const clean = withoutOwnerKey(loc.href);       // whenever the address holds an `owner`, well formed or not (L26)
    // an own navigation: the view history takes any other address change for a link the user opened, and would reload the page
    if (clean) ownNavigation(() => loc.replace(clean));
    // a key in an address that is plain HTTP beyond loopback is never sent: the connection is open to everyone on the way (L2)
    if (desktop || (key && loc.protocol === 'http:' && !isLoopbackHost(loc.hostname))) key = null;
    let store = null;
    let visitor = null;            // the store of a visitor's secret, where visitors may have agents
    const areas = { tab: area('sessionStorage'), browser: area('localStorage') };
    let identity = null;
    const openDataset = () => { const host = proposalHost(); return host && DatasetState.get().status === 'open' ? host.dataset() : null; };
    const api = createAgentApi({ fetchImpl, getOwner: () => (store ? store.get() : null), getVisitor: () => (visitor ? visitor.get() : null), getPage: () => (identity ? identity.id() : null), getOpen: openDataset, url: appUrl, tabs: otherTabs() });
    let hello;
    try { hello = await api.hello(); } catch { return null; }
    if (!hello || !hello.annzarro || typeof hello.instance !== 'string') return null;
    store = desktop ? null : createOwnerStore(storage, hello.instance, appRoot(doc));
    setOwnerProof(() => proofHeaders(store && store.get()));      // "Copy Python": where visitors are on, the path is the owner's alone
    if (!desktop && hello.visitors === true) visitor = createVisitorStore(storage, hello.instance, appRoot(doc));
    let controller = null;
    identity = createPageIdentity({ storage: areas.tab, instance: hello.instance, onChange: (old) => controller && controller.moved(old) });
    const left = () => identity.rest();      // page-life.js hears of it only from the controller on
    const back = (event) => { if (event.persisted) identity.wake(); };
    globalThis.addEventListener('pagehide', left);
    globalThis.addEventListener('pageshow', back);
    await identity.settle();       // before the first question to the server, which names the page
    globalThis.removeEventListener('pagehide', left);
    globalThis.removeEventListener('pageshow', back);
    registerDrawLane();   // the drawing lane's hooks, before the controller first draws the panel

    const button = mountAgentsButton(anchor);
    controller = createController({
        api, button, ownerStore: store, visitorStore: visitor, unlockOff: hello.unlock === false, instance: hello.instance, location: loc, identity,
        told: { request: createTold(areas.tab, hello.instance), agent: createTold(areas.browser, hello.instance) },
        desktop, reportLane: createLaneReporter(globalThis.api),
        proposalPage: { createProposals, proposalCard, createWaitingNotice, proposalHost, acceptProposal, compareViews },
        notify: (...said) => { const host = proposalHost(); return host ? host.notify(...said) : null; },
        onDataset: (fn) => DatasetState.subscribe(fn),
        readView: () => SessionManager.captureView(),
        readDrawn: addedFrom,
        ready: () => SessionManager.isReady(),
        cardShowing: () => !!doc.querySelector('#open-link-modal.show'),     // the card that asks "open this?" (a link, a set): its view is not the user's yet
        openDatasets: () => { const d = DatasetState.get(); return d && d.path && d.status === 'open' ? [{ path: d.path, label: d.label || d.path }] : []; },
    });

    // File ▸ Agents… of the desktop app's menu (desktop/electron/dataset-open.js): taken once the interface is ready
    doc.addEventListener('annzarro:open-agents', (event) => { if (controller.openPanel()) event.preventDefault(); });

    if (key) {
        try { await controller.unlock(key); return controller; } catch { /* locked below */ }
    }
    await controller.start();
    return controller;
}

startAgents().catch((error) => console.warn('Agents interface did not start:', error));
