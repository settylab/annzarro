/**
 * Names, colours and places given to groups by hand belong to the dataset they were given on: cluster "1" of another dataset is
 * another cluster. The ones in use (`groupOverrides`, a factor's `labels` and `colors.overrides`, the anchors of the order) are always
 * the open dataset's; those of other datasets are kept beside them, in the same settings, under the dataset's mark (`datasetMark`: its
 * file name and a digest of its path, so that a saved set names no folder). In a Cell Count these are the `labels` and
 * `colors.overrides` of its inputs and the `name` of a set, in a table the names of columns that show one group (names-of-columns.js):
 *
 *     namesOf: { here: '<mark>', kept: { '<other mark>': { groups?, factors?, anchors?, mode?, sets?, columns? } } }
 *
 * They are MOVED, so no reader of a grouping needs to know of this. A grouping with nothing kept has no such field, and its names
 * belong to the dataset the panel set or link names. Which groups are off and which levels are ticked are no names: they stay.
 *
 * Pure, so Node tests cover it.
 */

import { hashString } from './last-sessions.js';
import { putColumnNames, readsGroups, takeColumnNames } from './names-of-columns.js';

/** What happens to names given on another dataset: 'aside' (kept, not used, offered) or 'use'. The one place that decides it. */
const OTHER_DATASET_NAMES = 'aside';

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const filled = (v) => (isObject(v) ? Object.keys(v).length > 0 : Array.isArray(v) && v.length > 0);
const isGrouping = (s) => isObject(s) && Array.isArray(s.partitionings);
const sourced = (p) => isObject(p) && isObject(p.source);
/** The inputs of a Cell Count that have levels (their settings are a factor's). */
const INPUTS = ['x', 'y', 'split'];
const isCount = (s) => isObject(s) && (INPUTS.some((k) => sourced(s[k])) || Array.isArray(s.sets) || (isObject(s.value) && sourced(s.value.factor)));
/** A table that ever kept names stays one, also when the column is gone: what it holds next belongs to the dataset open then. */
const isTable = (s) => isObject(s) && Array.isArray(s.columns) && (isObject(s.namesOf) || readsGroups(s.columns));
const holdsNames = (s) => isGrouping(s) || isCount(s) || isTable(s);
const entryId = (o) => (Array.isArray(o.key) ? `k${JSON.stringify(o.key)}` : `n${o.name}`);
const sourceId = (p) => JSON.stringify(['type', 'key', 'column', 'layer'].map((k) => (p && p.source && p.source[k]) || ''));
/** What a set is, whatever it is called; of one that follows the focus, not which gene that is now. */
const setId = (set) => {
    const { levels, group, op, value } = set.member || {};
    const source = set.follows === true && set.locked !== true ? { ...set.source, column: '' } : set.source;
    return JSON.stringify([sourceId({ source }), levels || group || null, op || null, value === undefined ? null : value]);
};
/** Tells equal ones apart, in order: `count(id)` is how many of `id` came before (nothing for the first). */
const counter = () => { const seen = new Map(); return (id) => { const n = seen.get(id) || 0; seen.set(id, n + 1); return n ? { nth: n } : {}; }; };
const isOf = (id, { nth = 0 }) => (entry) => entry.of === id && (entry.nth || 0) === nth;
const named = (o) => isObject(o) && (o.label !== undefined || o.color !== undefined);

/** The file name of a dataset's path or address. */
const fileName = (path) => String(path).replace(/[?#].*$/, '').replace(/[\\/]+$/, '').split(/[\\/]/).pop();

/** One spelling of a path: no `./` before it, no doubled or closing `/`, no `\\`. */
const oneSpelling = (path) => String(path).replace(/\\/g, '/').replace(/^(?:\.\/)+/, '').replace(/([^:/])\/{2,}/g, '$1/').replace(/\/+$/, '');

/** What a dataset is known by in saved settings: its file name and a digest of its path (one for all its spellings). Only ever compared; no folder can be read from it. */
// export-unused-ok: the Node tests write settings with it
export const datasetMark = (path) => `${fileName(path)}#${hashString(oneSpelling(path))}`;

/** The file name in a mark; the last part alone, should a mark hold a path. */
export const nameInMark = (mark) => String(mark).replace(/#[0-9a-f]+$/, '').replace(/^.*[\\/]/s, '');

/**
 * Whether the dataset open at `path` (`relPath`: the same within the data folder, null outside it) is the one a view was saved on. Strict:
 * a file that only has the same name is another dataset, so a link that names one outside the data folder by its file name is not enough.
 * @param {{path?: string, abs?: string, outside?: boolean}} store - what the view says of its dataset
 */
export function isStoreOf(store, path, relPath = null) {
    if (!store || !path) return false;
    if ([store.abs, store.path].some((p) => p && oneSpelling(p) === oneSpelling(path))) return true;
    return !!store.path && !!relPath && !store.outside && oneSpelling(store.path) === oneSpelling(relPath);
}

/** The settings with `change` made to every factor: a grouping's partitionings, a Cell Count's inputs. */
function eachFactor(settings, change) {
    const next = { ...settings };
    if (isGrouping(settings)) next.partitionings = settings.partitionings.map(change);
    for (const k of INPUTS) if (sourced(settings[k])) next[k] = change(settings[k]);
    if (isObject(settings.value) && sourced(settings.value.factor)) next.value = { ...settings.value, factor: change(settings.value.factor) };
    return next;
}

/** The settings without their names, and the names (null when there are none). */
function takeNames(settings) {
    if (isTable(settings)) {
        const { rest, columns } = takeColumnNames(settings);
        return { rest, names: columns.length ? { columns } : null };
    }
    const names = {};
    const factors = [];
    const nth = counter();
    const rest = eachFactor(settings, (p) => {
        const overrides = isObject(p.colors) ? p.colors.overrides : undefined;
        const which = nth(sourceId(p));
        if (!filled(p.labels) && !filled(overrides)) return p;
        factors.push({ of: sourceId(p), ...which, ...(filled(p.labels) ? { labels: p.labels } : {}), ...(filled(overrides) ? { overrides } : {}) });
        const { labels, colors, ...bare } = p;
        const { overrides: _, ...look } = colors || {};
        return filled(look) ? { ...bare, colors: look } : bare;
    });
    if (Array.isArray(settings.groupOverrides)) {
        const groups = settings.groupOverrides.filter(named);
        const others = settings.groupOverrides.filter((o) => !named(o));      // a group added and not named stays
        if (groups.length) names.groups = groups;
        if (others.length) rest.groupOverrides = others; else delete rest.groupOverrides;
    }
    if (factors.length) names.factors = factors;
    if (Array.isArray(settings.sets) && settings.sets.some((set) => isObject(set) && set.name)) {
        const which = counter();
        names.sets = settings.sets.filter(isObject).map((set) => ({ of: setId(set), ...which(setId(set)), name: set.name })).filter((n) => n.name);
        rest.sets = settings.sets.map((set) => { if (!isObject(set)) return set; const { name: _, ...bare } = set; return bare; });
    }
    if (isObject(settings.order) && filled(settings.order.anchors)) {
        const { anchors, mode, ...rule } = settings.order;
        names.anchors = anchors;
        if (mode !== undefined) names.mode = mode;
        if (filled(rule)) rest.order = rule; else delete rest.order;
    }
    return { rest, names: filled(names) ? names : null };
}

/** The settings with these names in use; what the settings name themselves wins. */
export function putNames(settings, names) {
    if (!names) return settings;
    let next = { ...settings };
    if (filled(names.columns) && Array.isArray(settings.columns)) next.columns = putColumnNames(settings.columns, names.columns);
    if (filled(names.factors)) {
        const nth = counter();
        next = eachFactor(settings, (p) => {
            const f = names.factors.find(isOf(sourceId(p), nth(sourceId(p))));
            if (!f) return p;
            const out = { ...p };
            if (f.labels) out.labels = { ...f.labels, ...p.labels };
            if (f.overrides) out.colors = { ...p.colors, overrides: { ...f.overrides, ...(p.colors && p.colors.overrides) } };
            return out;
        });
    }
    if (filled(names.sets) && Array.isArray(settings.sets)) {
        const nth = counter();
        next.sets = settings.sets.map((set) => {
            const found = isObject(set) ? names.sets.find(isOf(setId(set), nth(setId(set)))) : null;
            return !found || set.name ? set : { ...set, name: found.name };
        });
    }
    if (filled(names.groups)) {
        const mine = settings.groupOverrides || [];
        const has = new Set(mine.filter(named).map(entryId));
        const coming = names.groups.filter((o) => !has.has(entryId(o)));
        const replaced = new Set(coming.map(entryId));
        next.groupOverrides = [...mine.filter((o) => !replaced.has(entryId(o))), ...coming];
    }
    if (filled(names.anchors) && !(settings.order && filled(settings.order.anchors))) {
        next.order = { ...settings.order, anchors: names.anchors, ...(names.mode !== undefined ? { mode: names.mode } : {}) };
    }
    return next;
}

/**
 * The settings of a panel for the dataset that opens: the names of the dataset they come from are kept aside, the ones kept for
 * this dataset are in use again. The same object when there is nothing to do, else another one: the input is not changed.
 * @param {Object} settings - a panel's configuration
 * @param {?string} from - the path of the dataset the settings belong to, when they do not say it themselves
 * @param {?string} to - the path of the dataset that opens
 */
export function namesFor(settings, from, to) {
    if (!holdsNames(settings) || !to) return settings;
    const mark = isObject(settings.namesOf) ? settings.namesOf : null;
    const here = (mark && mark.here) || (from ? datasetMark(from) : null);
    const there = datasetMark(to);
    if (!here || here === there) return settings;
    const { rest, names } = takeNames(settings);
    const kept = { ...(mark && mark.kept) };
    if (names) kept[here] = names;
    const mine = kept[there] || null;
    delete kept[there];
    if (!names && !mine && !mark) return settings;
    let next = { ...putNames(rest, mine) };      // never the settings given: the mark is written here, and the caller hands on only another object
    delete next.namesOf;
    if (Object.keys(kept).length) next.namesOf = { here: there, kept };
    if (OTHER_DATASET_NAMES === 'use' && names && !mine) next = putNames(next, names);
    return next;
}

/** The settings of a dataset that is now at `path` (a server moved, another spelling): the names in use are that dataset's. */
export function namesMoved(settings, path) {
    const mark = holdsNames(settings) && isObject(settings.namesOf) ? settings.namesOf : null;
    if (!mark || !path || mark.here === datasetMark(path)) return settings;
    return { ...settings, namesOf: { ...mark, here: datasetMark(path) } };
}

/** The names kept of other datasets: `[{from, names}]` (`from`: a mark), the last one kept first. */
export function keptNames(settings) {
    const kept = holdsNames(settings) && isObject(settings.namesOf) ? settings.namesOf.kept : null;
    return isObject(kept) ? Object.entries(kept).map(([from, names]) => ({ from, names })).reverse() : [];
}

/** The settings with the names kept under the mark `from` in use here too (they stay kept for their own). */
export function useNames(settings, from) {
    const found = keptNames(settings).find((k) => k.from === from);
    return found ? putNames(settings, found.names) : settings;
}

/**
 * A view without the names kept of other datasets, for what leaves the page (a copied link, a figure): they are not of the dataset it
 * shows, and their datasets are named. The names in use stay. The input is not changed; the same object when nothing is kept.
 */
export function withoutKeptNames(view) {
    const bare = (config) => {
        if (!isObject(config) || !('namesOf' in config)) return config;
        const { namesOf: _, ...rest } = config;
        return rest;
    };
    if (!isObject(view)) return view;
    const has = (config) => isObject(config) && 'namesOf' in config;
    const laid = isObject(view.layout) && isObject(view.layout.panelConfigs) ? Object.values(view.layout.panelConfigs) : [];
    if (!laid.some(has) && !(Array.isArray(view.panels) && view.panels.some((p) => isObject(p) && has(p.config)))) return view;
    const next = { ...view };
    if (isObject(view.layout) && isObject(view.layout.panelConfigs)) {
        next.layout = { ...view.layout, panelConfigs: Object.fromEntries(Object.entries(view.layout.panelConfigs).map(([id, c]) => [id, bare(c)])) };
    }
    if (Array.isArray(view.panels)) next.panels = view.panels.map((p) => (isObject(p) && p.config ? { ...p, config: bare(p.config) } : p));
    return next;
}

/**
 * A view that an agent wrote, with the names the page keeps of other datasets: the agent is not told of them (server/agent/view_form.py),
 * so a panel it sends back lacks them, and would lose them. The names in use are the view's.
 * @param {Object} view - the view that opens
 * @param {Object} shown - the view on screen
 */
export function withKeptNamesOf(view, shown) {
    const configs = isObject(view) && isObject(view.layout) ? view.layout.panelConfigs : null;
    const held = isObject(shown) && isObject(shown.layout) ? shown.layout.panelConfigs : null;
    if (!isObject(configs) || !isObject(held)) return view;
    const lost = Object.keys(configs).filter((id) => isObject(configs[id]) && !('namesOf' in configs[id]) && keptNames(held[id]).length);
    if (!lost.length) return view;
    const panelConfigs = { ...configs };
    for (const id of lost) panelConfigs[id] = { ...configs[id], namesOf: held[id].namesOf };
    return { ...view, layout: { ...view.layout, panelConfigs } };
}
