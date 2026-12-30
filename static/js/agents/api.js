/**
 * The page's calls to the agent routes (M2 contract, section 3; every route is under `<root>/api/v1/agent/`).
 *
 * Page routes take the session (login on) or, with login off, the owner token or a visitor's secret in a header of its own (visitor.js), never a bearer token and
 * never a cookie of ours: this module sets no `Authorization` header and stores nothing in a cookie. Every call that changes state goes
 * through `csrfFetch`, which adds the CSRF token. A `403 {"error": "locked"}` is raised as an `AgentApiError` with `code: 'locked'`.
 */
import { appUrl } from '../utils/app-url.js';
import { csrfFetch } from '../utils/csrf.js';
import { readJson } from '../utils/load-scope.js';
import { proofHeaders } from './visitor.js';
import { enums, headers, contract, routes } from './contract.js';
import { heldAgainst } from './open-dataset.js';

export const INSTANCE_HEADER = headers.instance; // export-unused-ok: held to the contract by agents-contract-connect.test.mjs
/** Whether AnnZarro itself has said nothing: no answer came, or one of a proxy before it, where the request may still wait. AnnZarro's own refusals have a code. Without a status a
 *  code is the browser's (an aborted request, which may have left): the page has none of its own there. */
export const noAnswer = (error) => error.status === undefined || (error.status >= 500 && !error.code);
/** With these a busy AnnZarro says that nothing was kept. */
const BUSY = [502, 503, 504];
const LATE_MS = 1500;         // chosen: less than the panel takes to say that a stop has no answer (stop-line.js), which draws the cards anew

/** Whom a stop is for, where it is for all. */
const EVERY = 'all';
/** Pause, Resume and Revoke, of one agent or all: their answer says how the agents stand. */
const ABOUT_STOPPING = ['pause', 'revoke', 'pauseAll', 'revokeAll'];
const ID_SHAPE = /^[A-Za-z0-9_-]{1,64}$/;

/** Whether this AnnZarro has the route of New key (contract 0.10.0, 5.5). */
export const canMakeKey = !!routes.new_key;

class AgentApiError extends Error {
    constructor(status, code, message, data = null) {
        super(message || code || `HTTP ${status}`);
        this.data = data;
        this.name = 'AgentApiError';
        this.status = status;
        this.code = code || null;
    }
}

/**
 * @param {object} [env]
 * @param {Function} [env.fetchImpl] - defaults to the page's fetch
 * @param {() => string|null} [env.getOwner] - the owner token, or null
 * @param {() => string|null} [env.getVisitor] - the visitor's secret, or null
 * @param {() => string|null} [env.getPage] - the page's id (page-identity.js): what an answer says of an agent's page is as seen from it
 * @param {() => string|null} [env.getOpen] - the dataset this page has open: the server says of every row of the state whether it is of that one
 * @param {BroadcastChannel|null} [env.tabs] - the other tabs of this browser: a stop pressed in one of them holds in each
 * @param {(path: string) => string} [env.url] - turns `/api/v1/agent/...` into this page's address
 */
export function createAgentApi({ fetchImpl = (...a) => globalThis.fetch(...a), getOwner = () => null, getVisitor = () => null, getPage = () => null, getOpen = () => null, url = appUrl, tabs = null } = {}) {
    let instance = null;
    const sent = new WeakMap();      // of an answer: the proof its request carried, which may not be the one this browser keeps by then

    let states = 0;                  // how often the state was asked for
    const pressed = new Set();       // {whom, since}: the stops that no state shows yet; `since`: `states` at the answer, none until then
    const late = (it) => Date.now() - it.asked >= LATE_MS;
    let seen = null, account = null;          // the last state's sign-in, and the account's name where there is one
    /**
     * Whose agents this tab decides about, or null while that is not known: two tabs of one browser can be two visitors, or a visitor and whoever started
     * AnnZarro. Of a visitor's secret only a sum is told.
     */
    const whose = () => {
        if (getOwner()) return 'owner';
        if (getVisitor()) return `visitor ${[...`${instance} ${getVisitor()}`].reduce((sum, letter) => (Math.imul(sum, 31) + letter.charCodeAt(0)) | 0, 0)}`;
        if (seen && !seen.login && !seen.visitor) return 'owner';
        return seen && seen.login && account ? `account ${account}` : null;
    };
    const tellTabs = (who, what) => { try { if (who) tabs?.postMessage({ ...what, instance, whose: who }); } catch (error) { console.warn('The other tabs are not told of a stop:', error); } };
    /**
     * The server has answered about `whom`: a stop before that never had an answer of its own is in the next state. One of another tab that is out for
     * long, and whose tab may be closed, goes by an answer about stopping alone.
     */
    const answeredHere = (whom, kind) => {
        const over = (it) => !it.out || (it.key && late(it) && ABOUT_STOPPING.includes(kind));
        for (const it of pressed) if (it.whom === whom && over(it)) it.since = Math.min(it.since, states);
    };
    const answered = (who, whom, kind) => { answeredHere(whom, kind); if (whom && (whom !== EVERY || ABOUT_STOPPING.includes(kind))) tellTabs(who, { answered: whom, kind }); };
    /** What another tab says: `asked`, a stop from its press on, `over` with whether the server refused or answered it, `answered` as above. No time that runs out ends a stop. */
    const hear = ({ data }) => {
        if (!data || data.instance !== instance) return;
        const it = [...pressed].find((one) => one.key && one.key === data.key);
        if (!it && (!data.whose || data.whose !== whose())) return;          // how a stop ended that holds here is heard whoever this tab is by now
        if (data.asked) pressed.add({ whom: data.asked, key: data.key, since: Infinity, out: true, asked: Date.now() });
        else if (data.answered) answeredHere(data.answered, data.kind);
        else if (it && data.refused) pressed.delete(it);
        else if (it) { it.out = false; if (data.said) it.since = states; }
    };
    if (tabs) tabs.onmessage = hear;
    /** A state has come, the `asked`-th that was asked for: the stops answered before that are in it. */
    const shows = (asked) => { for (const it of pressed) if (it.since < asked) pressed.delete(it); };

    async function call(method, path, body, extra = {}, more = {}) {
        const proof = { owner: getOwner(), visitor: getVisitor() };
        const init = { ...more, method, credentials: 'same-origin', cache: 'no-store',
            headers: { Accept: 'application/json', ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...extra, ...proofHeaders(proof.owner, proof.visitor) } };
        if (body !== undefined) init.body = JSON.stringify(body);
        const target = url(`${contract.api}/${path}`);
        const response = method === 'GET' ? await fetchImpl(target, init) : await csrfFetch(target, init, { fetchImpl });
        const told = response.headers && response.headers.get ? response.headers.get(INSTANCE_HEADER) : null;
        if (told) instance = told;
        sent.set(response, proof);
        return response;
    }

    async function json(response) {
        const data = await readJson(response);
        if (!response.ok) {
            const code = data && typeof data.error === 'string' ? data.error : null;
            throw Object.assign(new AgentApiError(response.status, code, data && typeof data.message === 'string' ? data.message : null, data), { sent: sent.get(response) });
        }
        return data;
    }

    /** Whether the server says that agents are off: at the address anybody may read, which answers also then. */
    async function agentsOff() {
        const response = await fetchImpl(url('/agent'), { method: 'GET', credentials: 'same-origin', cache: 'no-store' });
        return response.ok && (await response.text()).includes('Agents are off on this AnnZarro');
    }

    const post = async (path, body = {}) => json(await call('POST', path, body));
    let begun = () => () => {};
    const again = new Set();          // the stops that are out and may be pressed again for the same thing (`about`)
    /** The server has said how it stands with it: that another press for the same has no answer leaves nothing unknown, and nothing more is said of it. */
    const isKnown = (about) => { for (const it of again) if (it.about === about) { it.known = true; it.over?.(); } };
    const own = () => !!seen && seen.login === false && !seen.visitor;
    /**
     * What stops an agent or takes something from it: told from the moment it is asked until its answer (stop-line.js). `whom`: an agent's id, or EVERY,
     * where it may do or have less from then on (a dataset taken away: a change on it could come before the answer; fewer images or values open nothing): `stopping()` says so until the server has refused, or a state asked for after its answer has come. With no answer
     * nobody knows, and it stays so until the server answers another decision of the user's about the same.
     */
    const stop = async (kind, ask, whom = null, about = null) => {
        const it = { whom, about, since: Infinity, out: true, asked: Date.now() }, who = whose(), key = tabs && whom ? `${Date.now()}-${Math.random()}` : null;
        const answer = ask();       // first: a stop is sent whatever becomes of the line that tells of it; one that throws here has not left, and holds nothing
        if (whom) pressed.add(it);
        if (about) again.add(it);
        if (key) tellTabs(who, { asked: whom, key });
        const told = (tell) => { try { return tell(); } catch (error) { console.warn('A stop is not told of:', error); return null; } };
        const over = told(() => begun(kind, own(), about));
        it.over = () => { if (over) told(over); };
        try {
            const said = await answer;
            it.out = false;
            if (key) tellTabs(who, { said: true, key });
            answered(who, whom, kind);
            isKnown(about);
            return said;
        } catch (error) {
            it.out = false;
            if (it.known && noAnswer(error)) return null;
            const refused = error.status >= 400 && error.status < 500, said = !refused && !noAnswer(error) && !BUSY.includes(error.status);
            if (key) tellTabs(who, { refused, said, key });
            if (refused) pressed.delete(it);
            else if (said) answered(who, whom, kind);
            if (error.status === 404 && error.code) isKnown(about);        // it is gone. Any other refusal says nothing of it (signed out meanwhile)
            throw Object.assign(error, { stop: { kind, own: own() } });
        } finally { again.delete(it); if (!it.known || !about) it.over(); }
    };
    /** What gives something to `whom`. */
    const give = async (ask, whom, kind) => { const who = whose(), said = await ask(); answered(who, whom, kind); return said; };
    const stopIf = (stops, kind, ask, whom = null) => (stops ? stop(kind, ask, whom) : give(ask, whom, kind));
    /** Images: only "Always" takes nothing away for certain. */
    const lessImages = (images) => images !== undefined && images !== 'on';
    const asPage = (path, more = {}) => {
        const said = new URLSearchParams(Object.entries({ page: getPage(), ...more }).filter(([, value]) => value)).toString();
        return said ? `${path}?${said}` : path;
    };
    /** A decision about an agent, or all: the answer shows them as this page sees them. */
    const decide = (path, body) => post(asPage(path), body);
    const id = (value) => {
        if (!ID_SHAPE.test(String(value))) throw new Error('agent id has an unexpected form');
        return encodeURIComponent(value);
    };

    /** `auth/me` (an existing route, not an agent one): who the filter the user kept belongs to. null when it cannot answer. */
    async function me() {
        try {
            const response = await fetchImpl(url('/api/v1/auth/me'), { method: 'GET', credentials: 'same-origin', headers: { Accept: 'application/json' } }); // contract-value-ok: the sign-in route, not the agent interface
            return response.ok ? await readJson(response) : null;
        } catch { return null; }
    }

    return {
        instance: () => instance,
        /** @param {(kind: string, own: boolean) => () => void} begin - called as a stop is asked for (stop-line.js); what it returns, at its answer */
        watchStops(begin) { begun = begin; },
        /** Whether the user pressed a stop for this agent, or for all, that no state shows yet. */
        stopping: (grant) => [...pressed].some(({ whom }) => whom === EVERY || whom === grant),
        /** The same of a stop that had no answer, or has none for long: its agent's cards say so. */
        unanswered: (grant) => [...pressed].some((it) => (it.whom === EVERY || it.whom === grant) && it.since === Infinity && (!it.out || late(it))),
        me,
        /** `hello`: no proof, nothing secret. null when the route is absent (agents off). */
        async hello() {
            const response = await call('GET', 'hello');
            if (response.status === 404) return null;
            return json(response);
        },
        /** Why agents are switched on and could not start (the route exists only then). null when there is no answer to show. */
        async cannotStart() {
            const response = await call('GET', 'cannot-start');
            return response.ok ? readJson(response) : null;
        },
        /** The state answer, with the ETag sent back; `unchanged` on 304. */
        async state(etag, load = null) {
            const open = getOpen(), asked = states += 1;
            const response = await call('GET', asPage('state', { load: getPage() && load, open }), undefined, etag ? { 'If-None-Match': etag } : {});
            if (response.status === 304) { shows(asked); return { status: 'unchanged' }; }
            if (response.status === 404 && await agentsOff()) return { status: 'off' };
            if (response.status === 503) {
                const data = await readJson(response);
                if (data && data.error === 'state_unreadable') return { status: 'off', unreadable: data };
                throw new AgentApiError(503, data && data.error);
            }
            if (response.status === 403) {
                const data = await readJson(response);
                if (data && data.error === 'locked') return { status: 'locked', sent: sent.get(response) };
                throw new AgentApiError(403, data && data.error);
            }
            const state = heldAgainst(await json(response), open);
            shows(asked);
            seen = state;
            if (tabs && state.login && !account) me().then((who) => { account = (who && who.username) || null; });
            return { status: 'changed', state, etag: response.headers.get('ETag') };
        },
        /** Trade an unlock key for an owner token (login off). */
        exchangeKey: (key) => give(() => post('owner', { key }), EVERY),
        /** A visitor's secret for this browser, where visitors may have agents. */
        makeVisitor: async () => (await post('visitor')).visitor,
        /** Lock (contract 3b): ends the token this request carries, on the server. */
        lockOwner: () => stop('lock', async () => { await json(await call('DELETE', 'owner')); }, EVERY),
        makePairing: () => post('pairing'),
        voidPairing: () => stop('cancelPairing', async () => { await json(await call('DELETE', 'pairing')); }),
        // `version`, where a call takes it: the state the user saw when they chose. The server refuses to widen anything from an older one.
        // `page`: the page an agent with a key belongs to from then on
        allow: (grant, { datasets, seeView, version, page }) => decide(`grants/${id(grant)}/allow`, { datasets, see_view: !!seeView, version, ...(page ? { page } : {}) }),
        /** The connect string of a prompt, with an invitation that lives long enough: asked anew at every Copy. */
        makePrompt: () => post('prompt'),
        /** The request code the user pasted: that is the Allow for the agent that comes with it. */
        paste: ({ request, page, datasets, seeView, replaces, version }) => post('requests', { request, page, datasets, see_view: !!seeView, replaces: replaces || null, version }),
        /** Use here and Move here. */
        usePage: (grant, page, version) => decide(`grants/${id(grant)}/page`, { page, version }),
        /** This load of the page closes, for the `count`-th time. The request outlives the page. */
        bye: async (page, load, count) => json(await call('POST', `pages/${id(page)}/bye`, { load, count }, {}, { keepalive: true })),
        /** A new key for AnnZarro: every agent ends. The route's name is the contract's, once there is one (`canMakeKey`). */
        newKey: () => stop('newKey', () => post(routes.new_key.path), EVERY),
        deny: (grant) => stop('deny', () => decide(`grants/${id(grant)}/deny`)),
        revoke: (grant) => stop('revoke', () => decide(`grants/${id(grant)}/revoke`), grant),
        pause: (grant) => stop('pause', () => decide(`grants/${id(grant)}/pause`), grant),
        resume: (grant, version) => give(() => decide(`grants/${id(grant)}/resume`, { version }), grant, 'pause'),
        /** A level for this page, or keeping the one it holds or giving back that one alone (`renew`); `keepalive` for the request a closing page sends. */
        level: (grant, level, page, { version, images = false, renew = false, keepalive = false, less = false } = {}) => stopIf((level === enums.levels[0] || less) && !renew, 'alter', async () => json(await call('POST', asPage(`grants/${id(grant)}/level`),
            { level, page, version, ...(images ? { images: true } : {}), ...(renew ? { renew: true } : {}) }, {}, keepalive ? { keepalive: true } : {})), renew ? null : grant),
        /** "Add this dataset": the one way a grant gains a dataset. */
        addDataset: (grant, dataset, version) => decide(`grants/${id(grant)}/scope`, { dataset, add: true, version }),
        /** "Choose datasets…" of an allowed agent: all of them in one change, or none (`refused` names those that cannot be opened). */
        addDatasets: (grant, datasets, version) => decide(`grants/${id(grant)}/scope`, { datasets, add: true, version }),
        /** "Take away": the agent loses this dataset, given by name or not; it always applies. */
        takeAway: (grant, mark, version) => stop('take', () => decide(`grants/${id(grant)}/scope`, { mark, remove: true, version }), grant),
        /** Datasets kept out of that rule, also before it is set: all of them or none. */
        keepOut: (grant, datasets, version) => stop('take', () => decide(`grants/${id(grant)}/scope`, { datasets, keep_out: true, version }), grant),
        /** Datasets kept out, by the marks of their rows, are no longer. */
        letBack: (grant, marks, version) => decide(`grants/${id(grant)}/scope`, { let_back: marks, version }),
        /** The one choice of Images for all that the agent has under every dataset. */
        everyImages: (grant, images, version) => stopIf(lessImages(images), 'alter', () => decide(`grants/${id(grant)}/scope`, { every_images: images, version })),
        /** The datasets the agent used under the rule, the last one first, and those kept out: the state only counts them. */
        everyLists: (grant) => call('GET', `grants/${id(grant)}/every`).then(json),
        /** Every dataset the user can open, for 7 days from now, or only the ones they name. */
        everyDataset: (grant, every, version) => stopIf(!every, 'take', () => decide(`grants/${id(grant)}/every`, { every: !!every, version }), grant),
        /** What that would reach now. */
        everyFound: () => call('GET', 'every').then(json),
        /** The row's tick after Allow: `{see_view}` alone (contract C9). */
        seeView: (grant, seeView, version) => stopIf(!seeView, 'take', () => decide(`grants/${id(grant)}/scope`, { see_view: !!seeView, version })),
        scope: (grant, { dataset, images, values, version }) => stopIf(values === false || lessImages(images), 'alter', () => decide(`grants/${id(grant)}/scope`, { dataset, images, values, version })),
        consent: (render) => post(`renders/${id(render)}/consent`),
        cancelRender: (render) => stop('cancel', () => post(`renders/${id(render)}/cancel`), null, `drawing ${render}`),
        decline: (render) => stop('decline', () => post(`renders/${id(render)}/decline`)),
        /** The page form of a proposal: the card form with `document` (text) and `findings`. */
        proposal: (pid) => call('GET', `proposals/${id(pid)}`).then(json),
        async proposalImage(pid) {
            const response = await call('GET', `proposals/${id(pid)}/image`);
            if (!response.ok) throw new AgentApiError(response.status, null);
            return response.blob();
        },
        acceptProposal: (pid, body) => post(`proposals/${id(pid)}/accept`, body),
        declineProposal: (pid, body) => stop('decline', () => post(`proposals/${id(pid)}/decline`, body)),
        startGuide: (gid, body) => post(`guides/${id(gid)}/start`, body),
        declineGuide: (gid) => stop('decline', () => post(`guides/${id(gid)}/decline`)),
        /** `keepalive` for the request a closing page sends. */
        endGuide: async (gid, body, keepalive = false) => json(await call('POST', `guides/${id(gid)}/end`, body, {}, keepalive ? { keepalive: true } : {})),
        proposalResult: (pid, body) => post(`proposals/${id(pid)}/result`, body),
        /** Upload the current view while a grant with the tick is active (M2 contract 3a). */
        putView: async (body) => { await json(await call('PUT', 'view', body)); },
        /** `paused: false` is Resume all (contract 3b): resuming each grant leaves the user's switch on. */
        pauseAll: (paused = true, version = undefined) => stopIf(paused, 'pauseAll', () => decide('pause-all', { paused: !!paused, version }), EVERY),
        revokeAll: () => stop('revokeAll', () => decide('revoke-all'), EVERY),
        /** The owner's, where visitors have agents of their own: all of theirs, and none of the owner's. */
        revokeVisitors: () => stop('revokeVisitors', () => decide('revoke-visitors')),
        /** Later on the notice of what waits: whom it says nothing of for a while; and the end of it. */
        later: (body) => post('later', body),
        async endLater() { await json(await call('DELETE', 'later')); },
        activity: ({ agent, before } = {}) => {
            const q = new URLSearchParams();
            if (agent) q.set('agent', agent);
            if (before) q.set('before', before);
            return call('GET', `activity${q.toString() ? `?${q}` : ''}`).then(json);
        },
    };
}
