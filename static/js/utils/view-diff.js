/**
 * What opening one view in place of another would change: a pure comparison, with no DOM, no data and no fetch (design 0.10.0, "Preview
 * with highlights"). The cards of Open link… and Load show it to everyone ("what will change"); a proposal's preview reuses it.
 *
 *   diffViews(before, after) -> {
 *     dataset: {old, new}|null,                 the dataset changes: stated on a line of its own, first
 *     view:    [{key, label, old, new}],        focus (gene, cell, species) and subset, in that order, only what differs
 *     panels:  [{id, type, title, status, changes: [{label, old, new}]}],
 *     counts:  {new, changed, unchanged, closed, arrivesClosed},
 *     same:    boolean }                        nothing at all differs
 *
 * `before` and `after` are `{dataset?: string, view?: Object|null, panels?: Array}` (`before.dormant`: what the user's kept filter holds for other
 * datasets, from `findDormant`; `after.origin`: `'view'` (a link, a set, a session) or `'proposal'` (an agent's), which decides what the card
 * says of those kept parts): the view is a normalised view (the page's capture, a
 * link's, a saved set's); `panels` gives a panel list directly (`{id, type, title, config}`) where only the legacy `panelConfigs` of a
 * set is known. A panel is the same panel when its id is the same: a view opened from a link of one's own work keeps its tile ids, and an
 * unrelated view shares none, so all of its panels are New and all of the open ones Closed by this. That is true, and it is what Load does.
 *
 * Status of a panel: New (not open now, open in the incoming view), Changed (open in both, its settings differ: each difference as
 * `{label, old, new}`, read through the panel summaries so the words are the ones the panel's own card uses), Unchanged, Closed by this (open
 * now and not open in the incoming view; it goes to the closed list, as Load does). A panel that arrives closed and is not open now changes
 * nothing on screen: it is counted in `arrivesClosed` and not listed. What a panel's summary does not show is not compared: a live panel
 * carries runtime state that a saved one does not, and calling identical views Changed would teach people to ignore the card.
 */
import { linkPanels } from './portable-link.js';
import { summarizeConfig, setTitleOf } from './panel-summary.js';
import { sameDatasetPath } from './deeplink.js';
import { describeCondition } from './subset.js';
import { savedFormOf } from './saved-form.js';
import { savedLayout } from './layout-tree.js';

/** The words a panel's status is shown with. */
export const STATUS_WORDS = Object.freeze({ new: 'New', changed: 'Changed', unchanged: 'Unchanged', closed: 'Closed by this' });

/** JSON with sorted keys, so two settings that mean the same compare equal whatever order they were written in. */
function canon(value) {
    if (Array.isArray(value)) return `[${value.map(canon).join(',')}]`;
    if (value && typeof value === 'object') {
        return `{${Object.keys(value).sort().filter(k => value[k] !== undefined).map(k => `${JSON.stringify(k)}:${canon(value[k])}`).join(',')}}`;
    }
    return JSON.stringify(value === undefined ? null : value);
}

const same = (a, b) => canon(a) === canon(b);

/** A value in the form a person means it: numbers as text ("0" is 0), an empty text or null as absent. */
function loose(value) {
    if (Array.isArray(value)) return value.map(loose);
    if (value && typeof value === 'object') {
        return Object.fromEntries(Object.entries(value).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => [k, loose(v)]));
    }
    return typeof value === 'number' ? String(value) : value;
}

/** The settings a data reference may carry beyond its source (panels/schema/vocabulary.js DATA_REF_KEYS, held to it by a Node test): omitted, one reads as off or unset, as the page opens the reference without it. */
const REFERENCE_SETTINGS = Object.freeze(['locked', 'log', 'logFloor', 'layer', 'stat']);
const unset = (v) => (v === undefined || v === null || v === false || v === '' ? null : v);

/**
 * Whether the open panel's `live` value says what the incoming `wanted` one says: an object is compared on the keys `wanted` writes (a live panel
 * keeps state of its own inside a setting, such as the `history` of a source), plus the settings of a data reference, which read as unset when omitted; a list
 * element by element; anything else as `loose` text. Only for comparing a live panel with an incoming one, never for what is written.
 */
function covers(live, wanted) {
    if (wanted && typeof wanted === 'object' && !Array.isArray(wanted)) {
        if (!live || typeof live !== 'object' || Array.isArray(live)) return !Object.keys(loose(wanted)).length;
        if (typeof wanted.type === 'string' && REFERENCE_SETTINGS.some(k => !same(unset(live[k]), unset(wanted[k])))) return false;
        return Object.keys(wanted).every(k => covers(live[k], wanted[k]));
    }
    if (Array.isArray(wanted)) return Array.isArray(live) && live.length === wanted.length && wanted.every((w, i) => covers(live[i], w));
    return same(loose(live ?? null), loose(wanted ?? null));
}

const sameLoose = covers;

/** The settings of a panel that count for a comparison: all but the marker of "closed". */
function settingsOf(config) {
    const out = {};
    for (const [key, value] of Object.entries(config && typeof config === 'object' ? config : {})) {
        if (key !== '_closed') out[key] = value;
    }
    return out;
}

const isOpen = (panel) => !(panel.config && (panel.config._closed || panel.config.active === false));

/** The panels of one side: given directly, else those of its view. */
function panelsOf(side) {
    const list = Array.isArray(side.panels) ? side.panels : linkPanels(side.view || null);
    return list.filter(p => p && p.id && !(p.config && p.config.isSelectionTile));
}

/** The last part of a dataset path: what the dataset is called. */
function nameOf(path) {
    return String(path).replace(/[\\/]+$/, '').split(/[\\/]/).pop() || String(path);
}

/** A short text for a focus value (a name, or an object that names a cell). */
function focusText(value) {
    if (value === null || value === undefined || value === '') return 'none';
    if (typeof value !== 'object') return String(value);
    const named = value.name ?? value.label ?? value.id ?? value.cell;
    return named !== undefined && named !== null ? String(named) : 'a cell';
}

/** The conditions of a filter as words: the first three, then "and n more". */
function conditionsText(where) {
    const list = (Array.isArray(where) ? where : []).filter(c => c && typeof c === 'object');
    if (!list.length) return '';
    const shown = list.slice(0, 3).map(describeCondition).join('; ');
    return list.length > 3 ? `${shown} and ${list.length - 3} more` : shown;
}

/** A short text for a subset: null shows every cell. */
function subsetText(subset) {
    if (subset === null) return 'every cell';
    if (subset === undefined) return 'the default';
    if (typeof subset !== 'object') return String(subset);
    const parts = [Number.isFinite(subset.n) ? `${Number(subset.n).toLocaleString('en-US')} cells` : 'a subset of cells'];
    const where = conditionsText(subset.where);
    if (where) parts.push(`filtered by ${where}`);
    else if (subset.where) parts.push('filtered');
    if (subset.balance) parts.push('balanced');
    return parts.join(', ');
}

/** True when a subset sets a filter (a condition or a balance column). */
const setsFilter = (subset) => !!subset && typeof subset === 'object' && ((Array.isArray(subset.where) && subset.where.length > 0) || !!subset.balance);

const FOCUS = [['focusedGene', 'Focused gene'], ['focusedCell', 'Focused cell'], ['taxonomyId', 'Species']];

/** The arrangement of a view's layout, `{shape, ids}`: which panels sit in which splits, in order, and the panels. Sizes follow the screen and the tile selector is the page's own, so neither counts. */
function layoutOf(view) {
    const hierarchy = view && view.layout && view.layout.hierarchy;
    if (!Array.isArray(hierarchy)) return null;
    const ids = [];
    const shape = (node) => {
        if (node && node.type === 'split') return [node.direction, (node.children || []).map(shape).filter(x => x !== null)];
        if (node && node.id) { ids.push(node.id); return node.id; }
        return null;
    };
    const out = savedLayout(JSON.parse(JSON.stringify(hierarchy))).map(shape).filter(x => x !== null);
    return { shape: out, ids: ids.sort() };
}

function viewChanges(before, after) {
    const out = [];
    const was = (before.view && before.view.constants) || {};
    const will = (after.view && after.view.constants) || {};
    for (const [key, label] of FOCUS) {
        // only what the incoming view says: a view that is silent about a focus does not claim to clear it
        if (!(key in will)) continue;
        if (!same(was[key] ?? null, will[key] ?? null)) out.push({ key, label, old: focusText(was[key]), new: focusText(will[key]) });
    }
    if (after.view && 'subset' in after.view && !same(before.view ? before.view.subset : undefined, after.view.subset)) {
        const old = subsetText(before.view ? before.view.subset : undefined);
        const now = subsetText(after.view.subset);
        // the same words for two different filters (the same count of cells): say so on the new side (review r2 L7)
        out.push({ key: 'subset', label: 'Cells shown', old, new: old === now ? `${now} (different cells)` : now });
    }
    const was2 = layoutOf(before.view);
    const will2 = layoutOf(after.view);
    // only the same panels arranged otherwise: panels that come or go are already New or Closed by this
    if (was2 && will2 && same(was2.ids, will2.ids) && !same(was2.shape, will2.shape)) out.push({ key: 'layout', label: 'Layout: arrangement changed', old: null, new: null });
    // the user's kept filter holds parts for other datasets: an incoming filter replaces them (a view) or leaves them (a proposal)
    const kept = Array.isArray(before.dormant) ? before.dormant.length : 0;
    if (kept && after.view && setsFilter(after.view.subset)) {
        out.push({ key: 'filter-kept', label: 'Kept for other datasets', old: `${kept} condition${kept === 1 ? '' : 's'}`,
            new: after.origin === 'proposal' ? 'kept' : "replaced by this view's filter" });
    }
    return out;
}

/** The differences between two summaries, row by row: inputs, then settings. */
function summaryChanges(was, will) {
    const out = [];
    for (const [kind, absent] of [['inputs', 'none'], ['settings', 'default']]) {
        const old = new Map(was[kind].map(r => [r.label, String(r.value)]));
        const now = new Map(will[kind].map(r => [r.label, String(r.value)]));
        for (const label of [...now.keys(), ...[...old.keys()].filter(k => !now.has(k))]) {
            const a = old.has(label) ? old.get(label) : absent;
            const b = now.has(label) ? now.get(label) : absent;
            if (a !== b) out.push({ label, old: a, new: b });
        }
    }
    return out;
}

function changed(was, will, titles) {
    const out = [];
    if ((was.title || was.id) !== (will.title || will.id)) out.push({ label: 'Title', old: was.title || was.id, new: will.title || will.id });
    const a = settingsOf(was.config), b = settingsOf(will.config);
    const rows = summaryChanges(summarizeConfig(was.type, a, { titleOf: titles.old }), summarizeConfig(will.type, b, { titleOf: titles.new }));
    if (rows.length) return [...out, ...rows];
    // no summary row names a difference: compare the saved forms (declared keys, no transient state, every key at its schema default when not
    // written), because opening a view builds the panel again from the defaults: a setting the incoming panel omits is reset to its default, and
    // that is a change when the open panel has it otherwise (design D1; review r2 M3, re-review H1). A key with no default that the incoming panel
    // omits (the axes the panel fills itself) is not in its saved form.
    const before = savedFormOf(was.type, a);
    const after = savedFormOf(will.type, b);
    if (before && after) {
        const keys = Object.keys(after).filter(k => !sameLoose(before[k], after[k])).sort();
        if (keys.length) {
            const named = keys.slice(0, 5).join(', ') + (keys.length > 5 ? ` and ${keys.length - 5} more` : '');
            out.push({ label: `Other settings: ${named}`, old: null, new: null });
        }
    }
    return out;
}

/**
 * @param {{dataset?: ?string, view?: ?Object, panels?: Array}} before - what is on screen
 * @param {{dataset?: ?string, view?: ?Object, panels?: Array}} after - what would open
 */
export function diffViews(before, after) {
    const a = before || {}, b = after || {};
    // the same store by another spelling (a relative path against an absolute one) is not a change of dataset
    const moved = !!(a.dataset && b.dataset) && !sameDatasetPath(a.dataset, b.dataset);
    const dataset = moved ? (nameOf(a.dataset) === nameOf(b.dataset) ? { old: a.dataset, new: b.dataset } : { old: nameOf(a.dataset), new: nameOf(b.dataset) }) : null;
    const was = panelsOf(a), will = panelsOf(b);
    const titles = { old: setTitleOf(was), new: setTitleOf(will) };
    const byId = new Map(was.map(p => [p.id, p]));
    const incoming = new Map(will.map(p => [p.id, p]));
    const counts = { new: 0, changed: 0, unchanged: 0, closed: 0, arrivesClosed: 0 };
    const panels = [];
    const add = (p, status, changes = []) => {
        counts[status] += 1;
        panels.push({ id: p.id, type: p.type, title: p.title || p.id, status, changes });
    };
    for (const p of will) {
        const now = byId.get(p.id);
        const nowOpen = !!now && isOpen(now);
        if (!isOpen(p)) { if (!nowOpen) counts.arrivesClosed += 1; continue; }
        if (!nowOpen) { add(p, 'new'); continue; }
        const changes = changed(now, p, titles);
        add(p, changes.length ? 'changed' : 'unchanged', changes);
    }
    for (const p of was) {
        // open now, and not open in the incoming view (absent, or arriving closed): Load closes it
        const next = incoming.get(p.id);
        if (isOpen(p) && !(next && isOpen(next))) add(p, 'closed');
    }
    const view = viewChanges(a, b);
    return { dataset, view, panels, counts, same: !dataset && !view.length && !counts.new && !counts.changed && !counts.closed };
}

/** One change as a line: `Point size: 6 → 9`. */
export function changeText(change) {
    return change.old === null && change.new === null ? change.label : `${change.label}: ${change.old} → ${change.new}`;
}
