/**
 * The remembered choice of levels on a partitioning (a Cell Grouping's factor), design-091-cgene-levels.md Amendments 3 to 3c: its stored keys
 * (`levels` of older links, `unticked`, `ticked`, `fixed`), the normaliser of them, and the part of a factor that decides what the server computes.
 * The model itself (`levelState`, `effectiveOf`, `change`, `swapTo`) is utils/plot-levels.js. Pure.
 */
import { effectiveOf, levelState } from './plot-levels.js';
import { stableStringify } from './url-history.js';

const unique = (list) => [...new Set(list)];

/**
 * The level keys of a partitioning as `normalizePartitioning` keeps them: `levels` (an older link's kept list, read as a fixed list and kept as it is),
 * `unticked` and `ticked` (lists of ids, each level in at most one: an id in both stays unticked, and empty lists are not written) and `fixed`
 * (only `true` is written). `ticked` is the newer key: an older `levels` beside it is not read.
 * @param {Object} raw - the stored partitioning
 * @param {Object} out - the normalised partitioning, written to
 * @param {(field: string, reason: string) => void} bad - the problem report
 */
export function normalizeLevelFields(raw, out, bad) {
    if (raw.levels !== undefined) {
        if (Array.isArray(raw.levels)) {
            const ids = raw.levels.filter((id) => typeof id === 'string');
            if (ids.length !== raw.levels.length) bad('levels', 'bad_levels');
            out.levels = unique(ids);
        } else {
            bad('levels', 'bad_levels');
        }
    }
    for (const field of ['unticked', 'ticked']) {
        if (raw[field] === undefined) continue;
        if (Array.isArray(raw[field])) {
            const ids = raw[field].filter((id) => typeof id === 'string' && id !== '');
            if (ids.length !== raw[field].length) bad(field, 'bad_levels');
            if (unique(ids).length) out[field] = unique(ids);
        } else {
            bad(field, 'bad_levels');
        }
    }
    if (out.unticked && out.ticked) { const off = new Set(out.unticked); out.ticked = out.ticked.filter((id) => !off.has(id)); if (!out.ticked.length) delete out.ticked; }
    if (raw.ticked !== undefined) delete out.levels;
    if (raw.fixed === true) out.fixed = true;
    else if (raw.fixed !== undefined && raw.fixed !== false) bad('fixed', 'bad_levels');
}

/** The part of a factor that decides what the server computes from its levels: the effective list, `levels` of a fixed list or `unticked`, never both. */
function levelBody(p) {
    const e = effectiveOf(p);
    return { levels: e.levels || null, unticked: e.unticked || null };
}

/** A factor's identity for the request and the cache: its source, the effective levels, `rest` and `binning`; a rename or a color is not in it. */
export function factorBody(p) {
    return stableStringify({ source: p.source, ...levelBody(p), rest: p.rest || 'other', binning: p.binning || null });
}

/** The ids the factor remembers as ticked or unticked, in either set. */
export function rememberedIds(p) {
    const { ticked, unticked } = levelState(p);
    return new Set([...ticked, ...unticked]);
}
