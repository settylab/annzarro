/**
 * What the user chose of the subset, carried from dataset to dataset: the intent `{size, where?, balance?}`.
 *
 * The intent is the user's choice, kept apart from the subset applied to the
 * open dataset (which is the intent as far as that dataset allows: a filter on a column the dataset lacks does not apply there, and
 * applies again on one that has it). Its size is: `undefined` (never chosen: the server's default applies),
 * `'all'` (every cell) or a number of cells. Only the user's own choice in
 * the subset dialog changes it (a part step does not, nor does a share link,
 * a panel set or a restored session, which apply their own subset as saved).
 *
 * Every dataset the user switches to (DatasetState isUserSource: the
 * browser, the back button, the desktop app) opens on that size: a subset of
 * `n` cells when it has more, every cell when it has as many or fewer. The
 * size is not changed by a dataset too small for it, so the next larger one
 * is subsampled to it again. Only the size travels: a filter, a balance
 * column and a part belong to the dataset they were chosen on, and the seed
 * is the server's default, as for a size chosen by hand on a fresh dataset.
 * (Keep-growth-guard S2: the intent now also holds the filter and balance, `intentAfterChoice` rewrites them only when the user changed
 * them, `preflightSpec` is what a switch asks the server, and `carryNotice` says what was kept. The part and the seed still do not travel.)
 *
 * Kept in the tab's own storage (main.js passes it) per server and user:
 * key `annzarro.subsetSize:<origin>|<user>`, value `{"size": <n>|"all", "where": [...], "balance": "<column>"}` (each optional;
 * an old value is `{"size": ...}` alone).
 * It lasts while the tab does: a reload of the tab keeps it, and a fresh
 * visit to the bare address (a new tab, the address typed, a bookmark)
 * starts on the server's default (dropSubsetSizes). Nothing here throws:
 * storage may be missing, full or blocked.
 */

import { canonicalSubset, describeCondition } from './subset.js';

/** The obs column of the cell names: in every dataset. */
const CELL_NAMES = '_index';

export const SUBSET_SIZE_KEY_PREFIX = 'annzarro.subsetSize:';

const fmt = (n) => Number(n).toLocaleString('en-US');

const knownSize = (n) => typeof n === 'number' && Number.isFinite(n) && n >= 0;

/** A size as kept: a whole number of at least 1, `'all'`, or undefined for anything else. */
export function cleanSize(size) {
    if (size === 'all') return 'all';
    return Number.isInteger(size) && size >= 1 ? size : undefined;
}

export function subsetSizeKey(origin, user) {
    return `${SUBSET_SIZE_KEY_PREFIX}${origin || ''}|${user || 'local'}`;
}

/** A filter as kept: the canonical `where` of a valid spec, or undefined (anything the spec cannot hold is not carried). */
function cleanWhere(where) {
    if (!Array.isArray(where) || !where.length) return undefined;
    try {
        const canonical = canonicalSubset({ n: null, seed: 0, where });
        return canonical && canonical.where && canonical.where.length ? canonical.where : undefined;
    } catch {
        return undefined;
    }
}

/**
 * An intent as kept: `{size?, where?, balance?}` with each field valid or absent.
 * @param {*} raw
 * @returns {{size?: number|'all', where?: Object[], balance?: string}}
 */
export function cleanIntent(raw) {
    const out = {};
    if (!raw || typeof raw !== 'object') return out;
    const size = cleanSize(raw.size);
    if (size !== undefined) out.size = size;
    const where = cleanWhere(raw.where);
    if (where) out.where = where;
    if (typeof raw.balance === 'string' && raw.balance) out.balance = raw.balance;
    return out;
}

/** The intent kept for `user` on `origin`: `{}` when there is none. */
export function loadSubsetIntent(storage, origin, user) {
    try {
        const raw = storage.getItem(subsetSizeKey(origin, user));
        if (raw === null || raw === undefined) return {};
        return cleanIntent(JSON.parse(raw));
    } catch {
        return {};
    }
}

/** Keep `intent` for `user` on `origin` (an intent with nothing in it forgets the key). */
export function saveSubsetIntent(storage, origin, user, intent) {
    const clean = cleanIntent(intent);
    try {
        if (!Object.keys(clean).length) storage.removeItem(subsetSizeKey(origin, user));
        else storage.setItem(subsetSizeKey(origin, user), JSON.stringify(clean));
    } catch { /* storage full or blocked */ }
}

/**
 * Whether this document is the hidden frame a drawing for an agent runs in (the stage route sets the meta tag). That frame shares the tab's
 * sessionStorage with the user's page, and what the user kept of a filter is theirs: it neither reads nor writes it there.
 */
export function inStage(doc = globalThis.document) {
    return !!(doc && doc.querySelector && doc.querySelector('meta[name="annzarro-stage"]'));
}

/** The intent of the user of this tab (`loadSubsetIntent` on the tab's storage); `{}` in the stage frame. */
export function loadKept(user) {
    return inStage() ? {} : loadSubsetIntent(window.sessionStorage, window.location.origin, user || 'local');
}

/** Keep `intent` as the user's (`saveSubsetIntent` on the tab's storage); nothing in the stage frame. */
export function saveKept(user, intent) {
    if (!inStage()) saveSubsetIntent(window.sessionStorage, window.location.origin, user || 'local', intent);
}

/** The size kept for `user` on `origin`, or undefined. */
export function loadSubsetSize(storage, origin, user) {
    return loadSubsetIntent(storage, origin, user).size;
}

/** Keep `size` for `user` on `origin` (undefined forgets it); the filter and balance already kept stay. */
export function saveSubsetSize(storage, origin, user, size) {
    const { where, balance } = loadSubsetIntent(storage, origin, user);
    saveSubsetIntent(storage, origin, user, { size: cleanSize(size), where, balance });
}

/** Forget every size kept in `storage` (any origin, any user). Returns how many were removed. */
export function dropSubsetSizes(storage) {
    let removed = 0;
    try {
        const keys = [];
        for (let i = 0; i < storage.length; i++) keys.push(storage.key(i));
        for (const key of keys) {
            if (typeof key === 'string' && key.startsWith(SUBSET_SIZE_KEY_PREFIX)) {
                storage.removeItem(key);
                removed++;
            }
        }
    } catch { /* storage blocked */ }
    return removed;
}

/**
 * Does `size` show every cell of a dataset of `nTotal` cells? `defaults` is
 * the server's ({threshold}) for a size never chosen.
 */
export function showsAll(size, nTotal, defaults = null) {
    if (size === 'all') return true;
    if (size === undefined) {
        const threshold = defaults && Number.isFinite(defaults.threshold) ? defaults.threshold : Infinity;
        return !(nTotal > threshold);
    }
    return !(nTotal > size);
}

/**
 * What the next dataset load asks the server for (DataManager.setSubsetRequest):
 * 'auto' (the server's default), null (every cell) or a spec `{n, seed}`.
 * @param {number|'all'|undefined} size - the size kept
 * @param {number} nTotal - the cells of the dataset opening
 * @param {{seed?: number, maxCells?: number}} [opts] - the server's default
 *   seed; the most cells the browser's memory guard lets through (a size it
 *   refuses falls back to the server's default)
 */
export function carriedRequest(size, nTotal, { seed = 0, maxCells = Infinity } = {}) {
    const kept = cleanSize(size);
    if (kept === undefined || !knownSize(nTotal)) return 'auto';
    const all = showsAll(kept, nTotal);
    if ((all ? nTotal : kept) > maxCells) return 'auto';
    return all ? null : { n: kept, seed: Number.isInteger(seed) ? seed : 0 };
}

/**
 * The size kept after the user applied `spec` (null or `n: null`: every
 * cell) on a dataset of `nTotal` cells. A number is kept as chosen. Every
 * cell where the size kept already shows every cell keeps it (the dataset is
 * just small). Every cell on a dataset the server would show in full anyway
 * (no more cells than its threshold, else its default size) says nothing
 * about large datasets: the kept size is forgotten and the server's default
 * applies again. Only every cell on a dataset above that is a new intent:
 * 'all'. Without the server's defaults there is no threshold to compare to.
 */
export function sizeAfterChoice(spec, nTotal, size, defaults = null) {
    const n = spec ? spec.n : null;
    if (Number.isInteger(n) && n >= 1) return n;
    if (showsAll(size, nTotal, defaults)) return size;
    const limit = defaults ? [defaults.threshold, defaults.size].find(Number.isFinite) : undefined;
    return limit !== undefined && nTotal <= limit ? undefined : 'all';
}

/**
 * The subset with half the cells of the one shown (every cell when none is),
 * keeping its seed, balance and filter: the panel's way out when the browser
 * ran out of memory. `info` is the subset in effect (DataManager.getSubset),
 * `reply` the /data/subset reply of the open dataset, `defaults` the server's.
 * Null when there is nothing to halve (one cell, or no dataset).
 */
export function halfSubset(info, reply, defaults = null) {
    const shown = info ? info.n : (reply ? reply.n_total : null);
    if (!knownSize(shown) || shown < 2) return null;
    return subsetOfSize(info, reply, defaults, Math.ceil(shown / 2));
}

/**
 * The subset with `n` cells (fewer than the one shown), keeping the seed,
 * balance and filter of the subset in effect; null when `n` is not a whole
 * number of at least one cell below what is shown. halfSubset's general form.
 */
export function subsetOfSize(info, reply, defaults, n) {
    const spec = info && info.subset;
    const shown = info ? info.n : (reply ? reply.n_total : null);
    if (!knownSize(shown) || !Number.isInteger(n) || n < 1 || n >= shown) return null;
    if (!spec) return { n, seed: defaults && Number.isInteger(defaults.seed) ? defaults.seed : 0 };
    const half = { ...spec, n };
    delete half.part;   // part 1 of the new partition
    return half;
}

/**
 * What the subset badge adds when every cell is shown because the dataset
 * is no larger than the size kept: a short note for the badge and a line for
 * its tooltip. Null when there is nothing to add.
 */
export function carryNote(size, nTotal) {
    if (!Number.isInteger(size) || !knownSize(nTotal) || nTotal > size) return null;
    return {
        badge: `≤ ${fmt(size)}`,
        title: `This dataset has no more cells than your subset size (${fmt(size)}). `
            + `Larger datasets you open show a subset of ${fmt(size)} cells.`
    };
}


// ------------------------------------------------------------------------------------------ the filter that travels

/** The filter and balance of a spec, canonical, for comparing: `{where?, balance?}` (a null or filterless spec has neither). */
function filterOf(spec) {
    if (!spec) return {};
    try {
        const canonical = canonicalSubset({ n: spec.balance ? 1 : null, seed: 0, where: spec.where, balance: spec.balance });
        const out = {};
        if (canonical && canonical.where) out.where = canonical.where;
        if (canonical && canonical.balance) out.balance = canonical.balance;
        return out;
    } catch {
        return {};
    }
}

const TEXT_OPS = new Set(['in', 'not_in']);
const isGroup = (c) => !!c && (Array.isArray(c.any) || Array.isArray(c.all));
const columnsOf = (c) => (isGroup(c) ? (c.any || c.all).flatMap(columnsOf) : [c.col]);

/**
 * The dormant parts of a filter on a dataset: what the filter holds that the dataset's own columns and levels lack, so it cannot apply here
 * but stays in the intent for a dataset that has it. A condition on a column the dataset lacks (a group naming one too) is dormant whole;
 * a text condition (`in`, `not_in`) is dormant for its values the column lacks, as a condition of just those values.
 * @param {Object[]} where - the filter (the intent's)
 * @param {{has: (col: string) => boolean, levels: (col: string) => Set<string>|null}} dataset - whether it has the column, and its
 *   levels as strings (null when they are not known: a column with too many to list; its values are then taken as present)
 * @returns {Object[]}
 */
export function dormantOf(where, { has, levels }) {
    const out = [];
    for (const c of where || []) {
        // `_index` (the cell names) is in every dataset and the server applies it: never dormant, its levels never listed (M2-CONTRACT 3c)
        if (columnsOf(c).some((col) => col !== CELL_NAMES && !has(col))) { out.push(c); continue; }
        if (isGroup(c) || !TEXT_OPS.has(c.op)) continue;
        const known = c.col === CELL_NAMES ? null : levels(c.col);
        const gone = known ? (c.values || []).filter((v) => !known.has(String(v))) : [];
        if (gone.length) out.push({ col: c.col, op: c.op, values: gone });
    }
    return out;
}

/**
 * Whether the subset `applied` (what the server answered with: the spec in its canonical form) is what a document's `requested` spec asked for.
 * The one comparison of the two: the spec is put through the same `canonicalSubset` (values sorted and de-duplicated, numbers as text on a text
 * column, an empty `where` dropped) and compared on the keys the document wrote, so a spelling is not a difference; the server adds the keys the
 * document left out (the seed, the part). A spec the page would refuse was not applied. A document that asks for nothing (no object) is
 * satisfied by anything. Python mirrors it (`filter_intent.same_subset`), held to this by annzarro/tests/data/subset_match_vectors.json.
 * @param {*} requested - the document's `subset`
 * @param {?Object} applied - the canonical spec in effect (null: every cell)
 * @returns {boolean}
 */
export function sameSubset(requested, applied) { // export-unused-ok: the one comparison; held by the shared vectors (Node), imported by the drawing lane
    if (!requested || typeof requested !== 'object' || Array.isArray(requested)) return true;
    if (!applied || typeof applied !== 'object') return false;
    let canonical;
    try { canonical = canonicalSubset(requested) || {}; } catch { return false; }
    return Object.keys(requested).every((key) => JSON.stringify(canonical[key] ?? null) === JSON.stringify(applied[key] ?? null));
}

/**
 * The filter the user applied with the dormant parts they left in it: a dormant text condition joins the applied one on the same column and
 * operator (its values added), any other dormant condition is added whole. Pure; the result is not canonical (cleanIntent makes it so).
 * @param {Object[]|undefined} where - the filter applied
 * @param {Object[]|undefined} dormant - the dormant parts that stay
 * @returns {Object[]}
 */
export function mergeDormant(where, dormant) {
    const out = (where || []).map((c) => ({ ...c }));
    for (const d of dormant || []) {
        const same = !isGroup(d) && TEXT_OPS.has(d.op) ? out.find((c) => !isGroup(c) && c.col === d.col && c.op === d.op) : null;
        if (same) same.values = [...new Set([...(same.values || []), ...d.values])];
        else out.push(isGroup(d) ? d : { ...d });
    }
    return out;
}

/**
 * The intent after the user applied `spec` (null: every cell) on a dataset of `nTotal` cells. The size follows `sizeAfterChoice`. The filter
 * and balance are rewritten only when they differ from the ones in effect before the Apply (`effective`, the subset spec shown, or null):
 * changing the size alone on a dataset that applied a pruned filter must not shrink the intent to it.
 * A rewritten filter is the applied one plus the dormant parts the user left standing (`carry.dormant`, from `dormantOf`, as the dialog showed and
 * the user edited them): a change of the filter here never drops what the dataset lacks, only the user's own removal does. A change of the
 * dormant parts alone (`carry.before` is what the dialog opened with) rewrites it too. Every cell (a null spec) is an explicit "no filter":
 * it clears the dormant parts with the rest. Without `carry` (no dialog) the applied filter replaces the intent's.
 * @param {{intent: Object, spec: Object|null, nTotal: number, defaults?: Object|null, effective?: Object|null,
 *   carry?: {dormant: Object[], before?: Object[]}|null}} o
 */
export function intentAfterChoice({ intent, spec, nTotal, defaults = null, effective = null, carry = null }) {
    const kept = cleanIntent(intent);
    const size = sizeAfterChoice(spec, nTotal, kept.size, defaults);
    const applied = filterOf(spec);
    const dormant = spec && carry && Array.isArray(carry.dormant) ? carry.dormant : [];
    const moved = !!carry && JSON.stringify(dormant) !== JSON.stringify(carry.before || []);
    const changed = moved || JSON.stringify(applied) !== JSON.stringify(filterOf(effective));
    const from = changed ? { ...applied, ...(dormant.length ? { where: mergeDormant(applied.where, dormant) } : {}) } : kept;
    const out = {};
    if (size !== undefined) out.size = size;
    const where = cleanWhere(from.where);
    if (where) out.where = where;
    if (from.balance) out.balance = from.balance;
    return out;
}

/**
 * The intent after a view (a share link, a panel set, a restored session) applied `spec`: its filter and balance become the ones the next
 * switch carries (the size stays the user's own choice). Null when the spec has neither, so a view that shows every cell leaves the intent alone.
 * @param {Object} intent - the intent kept now
 * @param {Object|null} spec - the subset the view applied
 * @returns {{size?: number|'all', where?: Object[], balance?: string}|null}
 */
export function intentAfterView(intent, spec) {
    const applied = filterOf(spec);
    if (!applied.where && !applied.balance) return null;
    const out = { ...cleanIntent(intent) };
    delete out.where;
    delete out.balance;
    return { ...out, ...applied };
}

/**
 * The intent after the user kept or accepted an agent's proposal whose carried subset is `pruned` (null: every cell; filter-intent section 4,
 * R3): what was applied, plus what this dataset lacks of the intent (`dormantOf`). The size stays the user's. Null when the pruned spec has
 * neither a filter nor a balance: leave the intent alone.
 * @param {Object} intent - the intent kept now
 * @param {Object|null} pruned - the carried spec the page applied
 * @param {{has: Function, levels: Function}} dataset - `dormantOf`'s
 * @returns {{size?: number|'all', where?: Object[], balance?: string}|null}
 */
export function intentAfterProposal(intent, pruned, dataset) {
    const applied = filterOf(pruned);
    if (!applied.where && !applied.balance) return null;
    const kept = cleanIntent(intent);
    const where = cleanWhere(mergeDormant(applied.where, dormantOf(kept.where, dataset)));
    const out = {};
    if (kept.size !== undefined) out.size = kept.size;
    if (where) out.where = where;
    if (applied.balance) out.balance = applied.balance;
    return out;
}

/**
 * What a dataset switch asks the server before it loads (`GET /data/subset?carry=1`): the kept size with the kept filter and balance, or null
 * when the intent has neither (the size-only path, `carriedRequest`). `n` is the kept number, null for every cell (a balance needs a number of
 * cells, so it is left out then), the server's default size for a size never chosen.
 * @param {{size?: number|'all', where?: Object[], balance?: string}} intent
 * @param {{size?: number, seed?: number}|null} defaults - the server's
 */
export function preflightSpec(intent, defaults = null) {
    const kept = cleanIntent(intent);
    if (!kept.where && !kept.balance) return null;
    const seed = defaults && Number.isInteger(defaults.seed) ? defaults.seed : 0;
    let n;
    if (kept.size === 'all') n = null;
    else if (kept.size !== undefined) n = kept.size;
    else n = defaults && Number.isInteger(defaults.size) ? defaults.size : null;
    const out = { n, seed };
    if (kept.balance && n !== null) out.balance = kept.balance;
    if (kept.where) out.where = kept.where;
    return out;
}

const list = (values, more = 0) => {
    const total = values.length + more;
    if (total <= 4 && !more) return values.join(', ');
    const shown = values.slice(0, 3);
    return `${shown.join(', ')} and ${total - shown.length} more`;
};

const NUMBER_OPS = new Set(['>', '>=', '<', '<=', '==', '!=', 'between']);

/**
 * One sentence per thing the dataset did not take of the intent, from the server's carry report (`GET /data/subset?carry=1`):
 * `{dropped: [{col, op, reason, values?}], missing_values: [{col, values, more}], balance: null|{col, reason, categories?, limit?}}`.
 * `ctx.intentWhere` names the conditions, for "No cell passes ...".
 * @returns {string[]}
 */
export function lossSentences(report, ctx = {}) {
    const out = [];
    if (!report) return out;
    for (const m of report.missing_values || []) out.push(`Not in this dataset: ${list(m.values || [], m.more || 0)} (${m.col}).`);
    for (const d of report.dropped || []) {
        if (d.reason === 'no_column') out.push(`No column '${d.col}' here.`);
        else if (d.reason === 'kind') out.push(NUMBER_OPS.has(d.op) ? `'${d.col}' is not a number column here.` : `'${d.col}' is a number column here.`);
        else if (d.reason === 'no_values') out.push(Array.isArray(d.values) && d.values.length ? `Not in this dataset: ${list(d.values)} (${d.col}).` : `No value of '${d.col}' is in this dataset.`);
        else if (d.reason === 'no_cells') {
            const cond = (ctx.intentWhere || []).find((c) => c.col === d.col && c.op === d.op);
            out.push(`No cell passes ${cond ? describeCondition(cond) : `the condition on '${d.col}'`}.`);
        } else if (d.reason === 'group') out.push('A group of conditions does not fit this dataset.');
    }
    const b = report.balance;
    if (b) {
        out.push(b.reason === 'no_column' ? `Sampling is uniform: no column '${b.col}' here.`
            : (Number.isFinite(b.categories) && Number.isFinite(b.limit)
                ? `Sampling is uniform: '${b.col}' has ${fmt(b.categories)} categories (over ${fmt(b.limit)}).`
                : `Sampling is uniform: '${b.col}' has too many categories.`));
    }
    return out;
}

/**
 * The toast of a switch whose intent has a filter or balance (design 2.4), or null when there is nothing to say (an old server, no filter to
 * lose). `ctx`: `name` (the dataset), `appliedWhere` (the conditions kept), `intentWhere` (the conditions the intent holds), `eligible`,
 * `total`, `after` (the cells shown).
 * @returns {{type: 'info'|'warning', title: string, message: string}|null}
 */
export function carryNotice(report, ctx) {
    if (!report) return null;
    const losses = lossSentences(report, ctx);
    const conds = (ctx.appliedWhere || []).map(describeCondition).join(' and ');
    const showing = `Showing ${fmt(ctx.after)} of ${fmt(ctx.total)} cells.`;
    if (report.empty) {
        const wanted = (ctx.intentWhere || []).map(describeCondition).join(' and ');
        return { type: 'warning', title: 'Filter not kept', message: `No cell of ${ctx.name} passes ${wanted}. ${showing}` };
    }
    const keptAny = (ctx.appliedWhere || []).length > 0;
    if (!keptAny && (ctx.intentWhere || []).length) return { type: 'warning', title: 'Filter not kept', message: [...losses, showing].join(' ') };
    if (!losses.length) {
        if (!keptAny) return null;
        return { type: 'info', title: 'Filter kept', message: `${conds}: ${fmt(ctx.eligible)} of ${fmt(ctx.total)} cells pass.` };
    }
    return { type: 'warning', title: 'Filter partly kept', message: [keptAny ? `Kept: ${conds}.` : null, ...losses].filter(Boolean).join(' ') };
}

/**
 * What a switch asks the dataset to load, from the pre-flight answer (`GET /data/subset?carry=1`): `{request}` (the pruned subset the server
 * resolved, null for every cell, or 'auto' when the memory guard refuses that many cells, as the size-only path falls back), or null when the
 * answer has no carry report (an old server, a failed pre-flight): the size-only path.
 * @param {Object|null} reply
 * @param {{maxCells?: number}} [opts] - the most cells the memory guard lets through
 * @returns {{request: Object|null|'auto'}|null}
 */
export function requestFromPreflight(reply, { maxCells = Infinity } = {}) {
    if (!reply || !reply.carry) return null;
    const shown = Number.isFinite(reply.n) ? reply.n : reply.n_total;
    if (shown > maxCells) return { request: 'auto' };
    return { request: reply.subset || null };
}

/** The `ctx` of `carryNotice` from the pre-flight answer, the intent and the dataset's name. */
export function noticeContext(reply, intent, name) {
    return {
        name,
        appliedWhere: reply && reply.subset && Array.isArray(reply.subset.where) ? reply.subset.where : [],
        intentWhere: intent && intent.where ? intent.where : [],
        eligible: reply ? reply.n_eligible : undefined,
        total: reply ? reply.n_total : undefined,
        after: reply ? reply.n : undefined
    };
}
