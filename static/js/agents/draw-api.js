/**
 * The drawing lane's calls to the page routes (M2 contract section 3, `renders/<id>/…`). Same rules as agents/api.js: the session cookie or
 * the header of the owner or the visitor, the CSRF token on every change, never a bearer token. The claim holder adds its claim token in `X-AnnZarro-Claim`.
 */
import { appUrl } from '../utils/app-url.js';
import { csrfFetch } from '../utils/csrf.js';
import { readJson } from '../utils/load-scope.js';
import { proofHeaders } from './visitor.js';
import { headers as contractHeaders, contract } from './contract.js';

const CLAIM_HEADER = contractHeaders.claim;
const ID = /^[A-Za-z0-9_.-]{1,80}$/;

export class DrawApiError extends Error {
    constructor(status, code, retryAfter = null) {
        super(code || `HTTP ${status}`);
        this.retryAfter = Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null;      // seconds the server asked to wait
        this.name = 'DrawApiError';
        this.status = status;
        this.code = code || null;
    }
}

/** `load`: the load of the page that draws (page-identity.js). @param {{load?: string|null, getOwner?: () => string|null, getVisitor?: () => string|null, fetchImpl?: Function, url?: Function}} env */
export function createDrawApi({ load = null, getOwner = () => null, getVisitor = () => null, fetchImpl = (...a) => globalThis.fetch(...a), url = appUrl } = {}) {
    const headers = (extra = {}) => ({ Accept: 'application/json', ...proofHeaders(getOwner(), getVisitor()), ...extra });
    const path = (render, tail = '') => {
        if (!ID.test(String(render))) throw new Error('render id has an unexpected form');
        return url(`${contract.api}/renders/${encodeURIComponent(render)}${tail}`);
    };

    async function send(method, target, body, claim) {
        const init = { method, credentials: 'same-origin', cache: 'no-store',
            headers: headers({ ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(claim ? { [CLAIM_HEADER]: claim } : {}) }) };
        if (body !== undefined) init.body = JSON.stringify(body);
        const response = await csrfFetch(target, init, { fetchImpl });
        const data = await readJson(response);
        if (!response.ok) throw new DrawApiError(response.status, data && typeof data.error === 'string' ? data.error : null, Number(response.headers && response.headers.get && response.headers.get('Retry-After')));
        return data;
    }

    return {
        claim: (render, kind) => send('POST', path(render, '/claim'), { kind, ...(load ? { load } : {}) }),
        heartbeat: (render, claim, { phase, current }) => send('POST', path(render, '/heartbeat'), { phase, current }, claim),
        upload: (render, claim, panel, body) => send('PUT', path(render, `/panels/${encodeURIComponent(panel)}`), body, claim),
        done: (render, claim) => send('POST', path(render, '/done'), {}, claim),
        /** A drawing. */
        get: async (render) => {
            const response = await fetchImpl(path(render), { credentials: 'same-origin', cache: 'no-store', headers: headers() });
            const data = await readJson(response);
            if (!response.ok) throw new DrawApiError(response.status, data && data.error);
            return data;
        },
        /** An image of a drawing as a Blob: a thumbnail is fetched with the headers, so it works with login off too. */
        image: async (address) => {
            const response = await fetchImpl(address, { credentials: 'same-origin', cache: 'no-store', headers: headers({ Accept: '*/*' }) });
            if (!response.ok) throw new DrawApiError(response.status, null);
            return response.blob();
        },
    };
}
