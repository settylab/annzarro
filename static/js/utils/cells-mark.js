/**
 * The page asks for values by the place of a cell or a gene in the file. A file written anew may hold another cell there.
 *
 * So every such request carries the mark the server gave with the names the page shows (annzarro/core/axis_marks.py), and
 * the server answers `cells_changed` when the places mean other cells or genes now. This is the one place in the page for
 * both: the mark into the address, and the sentence with its button. Where there is no mark (a store on the network, an
 * older server) the length of the values is still held against the number of cells or genes asked for.
 */
import { heldAs, sameFile, stillShown } from './held-dataset.js';
import { sleep } from './load-scope.js';
import { notify } from './notify.js';

const CHANGED = 'The dataset has changed. Refresh it.';
const REASON = 'cells_changed', COMPARED = 'cells_compared';
/** So long a request asks again while the server compares the cells of a file written anew; then it counts as changed. */
const COMPARE_MS = 120000;

/** The routes that name cells or genes by place, are answered by place, or give the names. */
const BY_PLACE = /\/data\/(cells|genes|names|obs|var|X|layer|obsm|varm|obsp|varp|gene_score|cell_groups|subset)(?:\/|$)/;

export function changedError() {
    return Object.assign(new Error(CHANGED), { status: 409, data: { error: CHANGED, reason: REASON } });
}

/** The marks a page holds: with the names themselves, so whatever puts the names of before back puts their mark back too. */
export function createMarks() {
    const known = new WeakMap(), names = (mark) => `${mark.split('.')[0]}.`;
    let openings = 0;
    return {
        /** The mark of each part this page has met of the open dataset: its key says which filter, not which cells. */
        parts: new Map(),
        keep(cells, datasetPath, reply) { if (cells) known.set(cells, { datasetPath, mark: reply ? reply.mark : undefined, as: (reply && reply.mark) || `#${openings}` }); },
        /** The open dataset with what its cells are shown by (utils/held-dataset.js). */
        held: (dataset, cells) => heldAs(dataset, ((cells && known.get(cells)) || {}).as),
        /** What a request by the places of `cells` says of them; null where nothing can be said and the page shows a file read since. */
        byPlace(cells, shown) {
            const own = known.get(cells);
            return own && own.mark ? { mark: own.mark } : own && own.as !== ((shown && known.get(shown)) || {}).as ? null : {};
        },
        opened(reply) { openings++; this.parts = new Map(); this.sameCells(reply); },
        /** Whether the part of a /data/subset reply holds the cells it held when this page met it first. */
        sameCells(reply) {
            if (!reply || !reply.mark) return true;
            const key = reply.key || '', before = this.parts.get(key);
            if (!before) this.parts.set(key, reply.mark);
            return !before || before === reply.mark;
        },
        /** For a request on `datasetPath` for the cells of `subset` (null: all), with what is shown; null for another dataset. */
        places(shows, datasetPath, subset) {
            const own = shows.cells && known.get(shows.cells);
            if (!own || own.datasetPath !== datasetPath) return null;
            const shown = (subset || null) === shows.subset;
            return { as: own.as, mark: shown || !own.mark ? own.mark : names(own.mark), cells: shows.cells.length, genes: shows.genes && shows.genes.length, shown };
        }
    };
}

/** Say it (or `why`, of values that do not fit the same cells), with the way out: Refresh, or Reload where Refresh is turned off. A notice that stands is not said twice (main.js), and goes as the dataset is read again. */
export function tellChanged(why = '', doc = document, win = window) {
    const button = doc.getElementById('refresh-dataset'), refresh = !!button && !button.hidden;
    const close = notify(why ? 'Not shown' : 'Dataset changed', why || (refresh ? CHANGED : 'The dataset has changed. Reload the page.'), 'warning', 0,
        { label: refresh ? 'Refresh' : 'Reload', run: () => (refresh ? button.click() : win.location.reload()) });
    doc.addEventListener('datasetChanged', close, { once: true });
}

const refusedReply = () => new Response(JSON.stringify(changedError().data), { status: 409, headers: { 'Content-Type': 'application/json' } });
const _reason = (response) => response.clone().json().then((body) => body && body.reason, () => null);

let _comparing = 0, _comparingSaid = null;

/** `ask()`, again and again while the server compares the cells; its load's Cancel ends it. */
async function askUntilCompared(ask, signal, limit) {
    let response = await ask();
    if (response.status !== 503 || await _reason(response) !== COMPARED) return response;
    const end = Date.now() + limit;
    if (!_comparing++) _comparingSaid = notify('Dataset changed', 'The dataset\'s file has changed. Checking whether its cells are the same…', 'info', 0);
    try {
        while (Date.now() < end) {
            await sleep((Number(response.headers.get('Retry-After')) || 1) * 1000, signal);
            response = await ask();
            if (response.status !== 503 || await _reason(response) !== COMPARED) return response;
        }
    } finally {
        if (!--_comparing) _comparingSaid();
    }
    return refusedReply();
}

/** Whether `error` is that refusal: then its own sentence stands, with its button, and no other is said over it. */
export function saidChanged(error) {
    if (!error || (error.reason || (error.data && error.data.reason)) !== REASON) return false;
    tellChanged();
    return true;
}

/** The subset a computed answer is asked for: it stands in the body. */
function subsetInBody(init) {
    try {
        return JSON.parse(init.body).subset || null;
    } catch {
        return null;
    }
}

/** How many values one line of the reply has to have, and along which side of its shape; null where the request does not say. */
function due(kind, params, places) {
    const rows = params.has('rows'), cols = params.has('cols'), last = (shape) => shape[shape.length - 1], first = (shape) => shape[0];
    if (params.has('dataset_rows') || (rows && cols)) return null;
    if (kind === 'obs' || kind === 'obsm') return rows ? null : [places.cells, first];
    if (kind === 'var' || kind === 'varm') return rows ? null : [places.genes, first];
    if (kind === 'X' || kind === 'layer') return rows ? [places.genes, last] : cols ? [places.cells, first] : null;
    if (kind === 'obsp') return rows ? [places.cells, last] : cols ? [places.cells, first] : null;
    return null;
}

/** Of a file whose cells and genes are the ones shown, as the server has compared, and which holds more or fewer values for them. */
function otherLength(kind, params, input, has, wanted) {
    const of = kind.startsWith('var') || (params.has('rows') && /^(X|layer)$/.test(kind)) ? 'genes' : 'cells';
    const name = params.get('columns') || decodeURIComponent(input.split('?')[0].split('/').pop());
    return `${name} holds ${has} values for ${wanted} ${of}, so it cannot be shown.`;
}

/**
 * Wrap `win.fetch`; the last wrapper of the page, so that every other one sees the address as it is sent.
 * @param {Object} options
 * @param {function(string, string|null): ({mark: string|undefined, cells: number|null, genes: number|null, shown: boolean}|null)} options.placesOf -
 *   what the page knows of a dataset's cells and genes, for a subset key: data-manager.js
 */
export function installCellsMark({ win = globalThis, placesOf, tell = tellChanged, compareMs = COMPARE_MS }) {
    const original = win.fetch.bind(win);
    win.fetch = async function marked(input, init) {
        const kind = typeof input === 'string' ? (input.split('?')[0].match(BY_PLACE) || [])[1] : undefined;
        const params = kind ? new URLSearchParams(input.slice(input.indexOf('?') + 1)) : null;
        if (!kind || !params.get('dataset_path')) return original(input, init);
        const subset = init && init.body ? subsetInBody(init) : params.get('subset');
        const places = placesOf(params.get('dataset_path'), subset);
        // which cells a part holds is what /data/subset itself is asked: the names alone are held there
        const mark = places && (/\/data\/subset(\?|$)/.test(input) ? places.mark && `${places.mark.split('.')[0]}.` : places.mark);
        const address = mark && !params.has('mark') ? `${input}&mark=${encodeURIComponent(mark)}` : input;
        const response = await askUntilCompared(() => original(address, init), init && init.signal, compareMs);
        // the page may show other cells by now: what comes for those of before is said by nobody, and a cell's place in it is none
        const now = placesOf(params.get('dataset_path'), subset), same = !!places && !!now && sameFile(now.as, places.as);
        const said = (why) => { if (same && (!params.has('mark') || stillShown(params.get('mark'), now.mark)) && params.get('priority') !== 'low' && (places.shown || !subset || kind === 'subset')) tell(why); };
        if (response.status === 409) {
            if (await _reason(response) === REASON) said();
            return response;
        }
        if (places && !same && (kind === 'names' || kind === 'subset')) return refusedReply();
        const shape = response.ok && places && places.shown && response.headers.get('X-Annzarro-Shape');
        const wanted = shape && due(kind, params, places), has = wanted && wanted[1](shape.split(',').map(Number));
        if (wanted && wanted[0] && has !== wanted[0]) {
            const why = mark && otherLength(kind, params, input, has, wanted[0]);
            said(why);
            return why ? new Response(JSON.stringify({ error: why }), { status: 422, headers: { 'Content-Type': 'application/json' } }) : refusedReply();
        }
        return response;
    };
    return () => { win.fetch = original; };
}
