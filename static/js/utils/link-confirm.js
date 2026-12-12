/**
 * The confirmation before a link opens from the address bar (design-next/portable-links.md, Amendment 1). Pure, apart from the two
 * small storage helpers, so the Node suite tests the rule the page runs.
 *
 * A fresh visit to an address with `#view=` shows what it would open, and asks. "Don't ask again in this browser" is the user's own
 * choice, kept in this browser (localStorage `annzarro.linkConfirm` = 'off'), undone from Open link…; a site can switch the question off
 * (`ui.defaults.confirm_links: off`); a heavy link (utils/growth-guard.js heavyLink) asks whatever either says. Nothing in an address can
 * switch the question off: no query or fragment parameter is read for it.
 */

/** localStorage key of the user's "Don't ask again": the value 'off'. */
// export-unused-ok: the conftest of the browser tests and the Node test hold the key's name
export const LINK_CONFIRM_KEY = 'annzarro.linkConfirm';

/** Whether the user ticked "Don't ask again in this browser". Storage that cannot be read says no. */
export function linkConfirmTicked(storage) {
    try { return storage.getItem(LINK_CONFIRM_KEY) === 'off'; } catch { return false; }
}

/** Keep the user's choice: `ask` true removes the tick, false ticks it. Blocked storage keeps nothing (the next link asks). */
export function setLinkConfirm(storage, ask) {
    try {
        if (ask) storage.removeItem(LINK_CONFIRM_KEY); else storage.setItem(LINK_CONFIRM_KEY, 'off');
    } catch { /* storage blocked */ }
}

/**
 * The site's `ui.defaults.confirm_links`: 'off' switches the question off for ordinary links; anything else asks. An unquoted `off` in the
 * site's YAML is read as the boolean false: that means off too.
 */
export function siteConfirmsLinks(value) {
    if (value === false) return false;
    return !['off', 'false', 'no'].includes(String(value === undefined || value === null || value === '' ? 'ask' : value).toLowerCase());
}

/**
 * Whether a link in the address bar asks before it opens.
 * @param {Object} o
 * @param {string} o.navigation - 'navigate', 'reload', 'back_forward' or 'prerender' (utils/last-sessions.js navigationType)
 * @param {boolean} o.hasView - the link has `#view=` (a link with none opens the dataset at the server's default, which the server bounds)
 * @param {boolean} o.ticked - the user's "Don't ask again"
 * @param {boolean} o.siteAsks - the site's setting (siteConfirmsLinks)
 * @param {boolean} o.heavy - heavyLink says so
 * @param {boolean} [o.declined] - the user cancelled this link in this tab (`wasDeclined`)
 */
export function shouldConfirmLink({ navigation, hasView, ticked, siteAsks, heavy, declined = false }) {
    if (!hasView) return false;
    if (declined) return true;      // the user said Cancel to this very link: a reload or Back is not a yes (M2-CONTRACT 3h item 2)
    if (navigation === 'reload' || navigation === 'back_forward') return false;
    if (heavy) return true;
    return siteAsks && !ticked;
}

/**
 * The cells a link would show, and of how many, from the link itself (no dataset is opened): `view.store.fp` has the counts; the cells
 * shown come from `view.subset` (null is every cell; absent is the server's default subset: `size` cells when the store has more than
 * `threshold`, else every cell).
 * @param {Object|null} view - a normalised view
 * @param {{n_obs?: number, n_var?: number}|null} [counts] - another source of the counts (the probe of a store that is here), when the view has none
 * @param {{threshold?: number, size?: number}|null} [defaults] - the server's subset defaults
 * @returns {{shown: number, total: number, genes: number|null}|null} null when the counts are not known
 */
export function linkSize(view, counts = null, defaults = null) {
    const fp = view && view.store && view.store.fp;
    const total = fp && Number.isFinite(fp.n_obs) ? fp.n_obs : (counts && Number.isFinite(counts.n_obs) ? counts.n_obs : null);
    if (total === null) return null;
    const genes = fp && Number.isFinite(fp.n_var) ? fp.n_var : (counts && Number.isFinite(counts.n_var) ? counts.n_var : null);
    let shown = total;
    if (view && 'subset' in view) {
        const subset = view.subset;
        if (subset && typeof subset === 'object' && Number.isFinite(subset.n)) shown = Math.min(subset.n, total);
    } else if (defaults && Number.isFinite(defaults.threshold) && total > defaults.threshold) {
        shown = Math.min(Number.isFinite(defaults.size) ? defaults.size : total, total);
    }
    return { shown, total, genes };
}

const fmt = (n) => Number(n).toLocaleString('en-US');

/** "8,090 of 8,090 cells × 17,226 genes"; "size not recorded" when it is not known. */
export function sizeText(size) {
    if (!size) return 'size not recorded';
    return `${fmt(size.shown)} of ${fmt(size.total)} cells${size.genes === null ? '' : ` × ${fmt(size.genes)} genes`}`;
}

/**
 * The view of a link that opens `n` cells instead (the guard's "Open N cells"): its subset becomes `n` cells, keeping the seed, filter and
 * balance it had. The input is not changed.
 */
export function withSubsetSize(view, n, seed = 0) {
    const base = view && view.subset && typeof view.subset === 'object' ? view.subset : {};
    return { ...view, subset: { ...base, n, seed: Number.isFinite(base.seed) ? base.seed : seed } };
}

const DECLINED_KEY = 'annzarro.declinedLinks';
const DECLINED_KEEP = 8;

/** A short fingerprint of a link's view: enough to know it again, never the view itself. */
function fingerprint(view) {
    let h = 0x811c9dc5;
    const text = view ? JSON.stringify(view) : '';
    for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
    return `${text.length}:${h.toString(16)}`;
}

function readDeclined(storage) {
    try { const list = JSON.parse(storage.getItem(DECLINED_KEY) || '[]'); return Array.isArray(list) ? list.filter((x) => typeof x === 'string') : []; } catch { return []; }
}

/** What the link's question was answered: the tick is kept (the reader's, in `localStorage`); a Cancel is remembered for this tab, an Open forgotten. */
export function noteAnswer(win, answer, view) {
    if (answer.tick) setLinkConfirm(win.localStorage, false);
    if (answer.pick === 'cancel') rememberDeclined(win.sessionStorage, view); else forgetDeclined(win.sessionStorage, view);
}

/** Remember in this tab (`sessionStorage`) that the user cancelled this link (its view); it asks again on a reload or Back. */
function rememberDeclined(storage, fragment) {
    try { storage.setItem(DECLINED_KEY, JSON.stringify([...readDeclined(storage).filter((x) => x !== fingerprint(fragment)), fingerprint(fragment)].slice(-DECLINED_KEEP))); } catch { /* blocked: the link then follows the old rule */ }
}

/** Forget it (the user opened the link after all). */
function forgetDeclined(storage, fragment) {
    try { storage.setItem(DECLINED_KEY, JSON.stringify(readDeclined(storage).filter((x) => x !== fingerprint(fragment)))); } catch { /* nothing to forget */ }
}

/** Whether the user cancelled the link with this fragment in this tab. */
export function wasDeclined(storage, fragment) {
    return readDeclined(storage).includes(fingerprint(fragment));
}
