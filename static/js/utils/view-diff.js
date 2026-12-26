/**
 * What opening one view in place of another would change: a pure comparison, with no DOM, no data and no fetch (design 0.10.0, "Preview
 * with highlights"). The cards of Open link… and Load show it to everyone ("what will change"); a proposal's preview reuses it.
 *
 *   diffViews(before, after) -> {
 *     dataset: {old, new}|null,                 the dataset changes: stated on a line of its own, first
 *     view:    [{key, label, old, new}],        focus (gene, cell, species) and subset, in that order, only what differs
 *     panels:  [{id, type, title, status, changes: [{label, old, new}], closed?}],   `closed`: Changed, in the closed list before and after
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
 * now and not open in the incoming view; it goes to the closed list, as Load does). A closed panel whose settings the incoming view replaces is
 * listed with them too, whether it stays closed (Changed), opens (New) or closes with the view. Any other panel that arrives closed and is not
 * open now changes nothing on screen: it is counted in `arrivesClosed` and not listed. What a panel's summary does not show is not compared: a live panel
 * carries runtime state that a saved one does not, and calling identical views Changed would teach people to ignore the card.
 */
import { linkPanels } from './portable-link.js';
import { summarizeConfig, setTitleOf } from './panel-summary.js';
import { sameDatasetPath } from './deeplink.js';
import { takeNames, withoutKeptNames } from './names-of-dataset.js';
import { givenChanges } from './names-given.js';
import { describeCondition, sameSubset } from './subset.js';
import { arrangement } from './url-history.js';
import { referencesWithin } from './panel-references.js';
import { isLookKey, viewStyleChange } from './session-style.js';

// What a panel is once opened, and how two such forms compare: the page registers them (panels/registrations.js), as it does the summaries, because
// utils/ may not import panels/ (panels/schema/opened-form.js).
const unregistered = () => { throw new Error('view-diff: registerOpenedForm was not called (panels/registrations.js is imported by the page)'); };
let openedForm = unregistered, compareOpened = unregistered, classOf = unregistered, defaultTitle = unregistered;
let labelOf = unregistered, viewKeyLabel = unregistered, focusKeys = unregistered, fillKindOf = unregistered, tableSourceTypes = unregistered, leavesOut = unregistered;

/**
 * @param {{openedForm: Function, compareOpened: Function, classOf: Function, defaultTitle: Function, labelOf: Function, viewKeyLabel: Function,
 *   fillKindOf: Function, tableSourceTypes: Function, leavesOut: Function, focusKeys: Function}} api - from the descriptors (panels/schema/index.js): the words of a key, the kind of
 *   fill a type has (`entity` of a type that has `filledAtOpen` keys), and the types a table filter may name (`via: 'filter'`)
 */
export function registerOpenedForm(api) {
    ({ openedForm, compareOpened, classOf, defaultTitle, labelOf, viewKeyLabel, focusKeys, fillKindOf, tableSourceTypes, leavesOut } = api);
}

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

/** The arrangement of a view's layout, `{shape, ids}`: which panels sit in which splits, in order (url-history.js `arrangement`: sizes and the tile selector do not count). */
function layoutOf(view) {
    const hierarchy = view && view.layout && view.layout.hierarchy;
    if (!Array.isArray(hierarchy)) return null;
    const ids = [];
    const shape = (node) => {
        if (node && node.type === 'split') return [node.direction, (node.children || []).map(shape).filter(x => x !== null)];
        if (node && node.id) { ids.push(node.id); return node.id; }
        return null;
    };
    return { shape: arrangement(JSON.parse(JSON.stringify(hierarchy))).map(shape).filter(x => x !== null), ids: ids.sort() };
}

function viewChanges(before, after) {
    const out = [];
    const was = (before.view && before.view.constants) || {};
    const will = (after.view && after.view.constants) || {};
    for (const key of focusKeys()) {
        const label = viewKeyLabel(key);
        // a row only for a value that is there and differs: null, an empty text or an absent key says nothing (opening does not clear a focus)
        const v = will[key];
        if (v === undefined || v === null || v === '') continue;
        if (!same(was[key] ?? null, v)) out.push({ key, label, old: focusText(was[key]), new: focusText(v) });
    }
    // the row is the page's own comparison (main.js applyView: utils/subset.js sameSubset), so the card says "changes" exactly when opening applies a subset
    if (after.view && after.view.subset !== undefined && !sameSubset(before.view ? before.view.subset : undefined, after.view.subset)) {
        const old = subsetText(before.view ? before.view.subset : undefined);
        const now = subsetText(after.view.subset);
        // the same words for two different filters (the same count of cells): say so on the new side (review r2 L7)
        out.push({ key: 'subset', label: viewKeyLabel('subset'), old, new: old === now ? `${now} (different cells)` : now });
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

/** What chooses the rows of a table: a change of one carries the key `rows`. */
const CHOOSES_ROWS = ['searchBuilderConfig', 'searchText', 'searchRegex', 'searchSmart', 'searchCaseInsensitive'];
const rowsKey = (keys) => (keys.some((k) => CHOOSES_ROWS.includes(k)) ? { key: 'rows' } : {});

/** The differences between two summaries, row by row: inputs, then settings. Each carries the `keys` of the row that says it. */
function summaryChanges(was, will) {
    const out = [];
    for (const [kind, absent] of [['inputs', 'none'], ['settings', 'default']]) {
        const old = new Map(was[kind].map(r => [r.label, r]));
        const now = new Map(will[kind].map(r => [r.label, r]));
        for (const label of [...now.keys(), ...[...old.keys()].filter(k => !now.has(k))]) {
            const a = old.has(label) ? String(old.get(label).value) : absent;
            const b = now.has(label) ? String(now.get(label).value) : absent;
            if (a !== b) out.push({ label, old: a, new: b, keys: (now.get(label) || old.get(label)).keys || [] });
        }
    }
    return out;
}

/** The words of the keys that no summary row accounts for, as "Other settings: a, b and n more". A key that is neither the type's nor the look's is counted: its name can be any text. */
function otherSettings(all, type) {
    const keys = all.filter(k => classOf(type, k) !== 'K12' || isLookKey(type, k));
    const unknown = all.length - keys.length;
    const named = [keys.slice(0, 5).join(', ') + (keys.length > 5 ? ` and ${keys.length - 5} more` : ''), unknown ? `${unknown} unknown setting${unknown === 1 ? '' : 's'}` : '']
        .filter(Boolean).join('; ');
    return { label: `Other settings: ${named}`, old: null, new: null };
}

const rank = (row) => (row.key === 'name' ? 0 : row.hides ? 1 : 2);

/** The rows of the names and colours given by hand that differ (names-given.js), each a sentence. */
const givenRows = (given) => (given ? [...given.names.map((label) => ({ key: 'name', label, old: null, new: null })),
    ...given.colours.map((label) => ({ key: given.asks ? 'name' : 'colour', label, old: null, new: null }))] : []);

/** Settings without the names and colours given by hand, and with the order of the groups. */
function namelessForm(form) {
    const { rest } = takeNames(form);
    const plain = Array.isArray(rest.sets) ? { ...rest, sets: rest.sets.map((set) => ({ ...set, color: undefined })) } : rest;
    return { ...plain, order: form.order, ...(rest.groupOverrides ? {} : { groupOverrides: [] }) };      // none and no list are one
}

/**
 * The names and colours given by hand that opening `after` in place of `before` would change (names-given.js `givenChanges`): `Map id -> {names, colours, asks}`.
 * A panel the view does not name stays, closed: a name of it can come to stand on other cells. `before.shown(panel)`: the colours on screen of its groups.
 */
export function givenByHand(before, after) {
    const [was, will] = [panelsOf(before || {}), panelsOf(after || {})];
    const named = new Set(will.map(p => p.id));
    return givenChanges(was, [...will, ...was.filter(p => !named.has(p.id))], { read: (p) => openedForm(p.type, p.config, {}) || p.config, shown: before && before.shown });
}

/**
 * What differs between an open panel and its incoming settings (design 0100-view-diff, sections 3 and 4): both are read through `openedForm`, the
 * settings the panel has once it is built, so what the card says is what opening does. Summary rows first, in the panel's own words; then the zoom;
 * then every differing key no differing summary row accounts for.
 */
function changed(was, will, titles, env) {
    const out = givenRows(env.given.get(will.id));
    const named = (p) => (p.config && typeof p.config.title === 'string' && p.config.title) || (p.title && p.title !== p.id ? p.title : '') || defaultTitle(p.type) || p.id;
    if (named(was) !== named(will)) out.push({ label: 'Title', old: named(was), new: named(will) });
    const a = openedForm(was.type, was.config, env.old);
    const b = openedForm(will.type, will.config, env.new);
    if (!a || !b) return out;
    const found = compareOpened(will.type, a, b, env.leaving);
    // a key the page chooses when it opens is not a difference to show in numbers: the card says so in words (the summary rows of it go)
    const chosen = found.chosen;
    const rows = summaryChanges(summarizeConfig(was.type, a, { titleOf: titles.old }), summarizeConfig(will.type, b, { titleOf: titles.new }))
        .filter(r => !r.keys.some(k => chosen.includes(k)) && !(r.label === 'Groups' && out.length));      // its rows say which group and what
    const bareNames = [a, b].map(namelessForm);
    const onlyNames = (k) => out.length > 0 && !same(a[k], b[k]) && same(bareNames[0][k], bareNames[1][k]);
    const hides = (k) => leavesOut(will.type, k, [a, b]);
    out.push(...rows.map(({ label, old, new: now, keys }) => ({ label, old, new: now, ...(keys.some(hides) ? { hides: true } : {}), ...rowsKey(keys) })));
    for (const k of chosen) out.push({ label: `${labelOf(will.type, k)}: chosen when it opens`, old: null, new: null });
    // every other differing key is named, unless a differing summary row says it (a row without `keys` accounts for nothing: it errs to naming twice)
    const said = new Set(rows.flatMap(r => r.keys));
    const others = found.keys.filter(k => !chosen.includes(k) && !said.has(k) && classOf(will.type, k) !== 'K9' && !onlyNames(k));
    const onOff = (form, k) => (typeof (a[k] ?? b[k]) === 'boolean' ? (form[k] ? 'on' : 'off') : null);
    out.push(...others.filter(hides).map(k => ({ label: onOff(a, k) ? labelOf(will.type, k) : `${labelOf(will.type, k)}: changed`, old: onOff(a, k), new: onOff(b, k), hides: true, ...rowsKey([k]) })));
    const rest = others.filter(k => !hides(k));
    if (rest.length) out.push(otherSettings(rest, will.type));
    if (found.zoom) out.push({ label: found.zoom === 'reset' ? 'Zoom: reset' : 'Zoom: changed', old: null, new: null });
    // a name that says something else comes first, then what leaves cells, genes or groups out: a plot with fewer points looks like another result
    return out.sort((x, y) => rank(x) - rank(y));
}

/** The environment `openedForm` reads for one side: the built-in look, that side's default look table, and (when the page has the dataset) its own fill. */
function envOf(siteStyle, table, fill) {
    return {
        card: true,
        siteDefaults: siteStyle ? { style: siteStyle } : undefined,
        sessionStyle: (type) => (table && table[type]) || null,
        fill: typeof fill === 'function' ? (type, config) => (fillKindOf(type) ? fill(type, config) : {}) : null
    };
}

/** The session default look before and after the open (design 11.2): the incoming table is what the page will set, which `viewStyleChange` says. */
function lookTables(before, after) {
    const live = (before.sessionStyles && typeof before.sessionStyles === 'object') ? before.sessionStyles : {};
    const change = viewStyleChange(after.view);
    return { live, incoming: change ? change.styles : live, differs: !!change && JSON.stringify(change.styles) !== JSON.stringify(live) };
}

/**
 * The panels there are to follow once the incoming view is open, in the page's registration order (design 12.3): the live panels the view does not name (they
 * survive, closed; `sourceOrder` is the registry's order), then the view's closed entries, then its tiles.
 */
function sourcesAfter(was, will, sourceOrder) {
    const named = new Set(will.map(p => p.id));
    const rank = (id) => { const i = Array.isArray(sourceOrder) ? sourceOrder.indexOf(id) : -1; return i < 0 ? Infinity : i; };
    const survivors = was.filter(p => tableSourceTypes().includes(p.type) && !named.has(p.id)).sort((x, y) => rank(x.id) - rank(y.id));
    const from = (list, open, survivor = false) => list.filter(p => tableSourceTypes().includes(p.type)).map(p => ({ id: p.id, type: p.type, open, survivor }));
    return [...from(survivors, false, true), ...from(will.filter(p => !isOpen(p)), false), ...from(will.filter(isOpen), true)];
}

/** The ids a panel follows (K8): its table filter as settled, and every panel it reads (`env.uses`: a grouping, a signature, another table's score). */
const followsOf = (panel, env) => {
    const settled = openedForm(panel.type, panel.config || {}, env).tableFilter;   // the settled id (design 12.3), not the written one
    const id = typeof settled === 'string' ? settled : panel.config && panel.config.tableFilter;
    return [...(typeof id === 'string' && id && id !== 'none' ? [id] : []), ...(env.uses.get(panel.id) || [])];
};

/** A side without the names the page keeps for other datasets: it looks after them itself. The server takes them out of a view an agent wrote, so there none are left out here: one that came would count. */
const bare = (side) => ({ ...side, view: withoutKeptNames(side.view), ...(side.panels ? { panels: withoutKeptNames({ panels: side.panels }).panels } : {}) });

/**
 * @param {{dataset?: ?string, view?: ?Object, panels?: Array, sessionStyles?: Object, siteStyle?: Object, fill?: Function}} before - what is on screen
 *   (`sessionStyles`: the session's default look; `siteStyle`: the built-in look; `fill(type, config)`: what the dataset fills in, when the page has it)
 * @param {{dataset?: ?string, view?: ?Object, panels?: Array, styleOnly?: boolean}} after - what would open
 */
export function diffViews(before, after) {
    const a = bare(before || {}), b = after && after.origin === 'proposal' ? after : bare(after || {});
    // the same store by another spelling (a relative path against an absolute one) is not a change of dataset
    const moved = !!(a.dataset && b.dataset) && !sameDatasetPath(a.dataset, b.dataset);
    const dataset = moved ? (nameOf(a.dataset) === nameOf(b.dataset) ? { old: a.dataset, new: b.dataset } : { old: nameOf(a.dataset), new: nameOf(b.dataset) }) : null;
    const was = panelsOf(a), will = panelsOf(b);
    const titles = { old: setTitleOf(was), new: setTitleOf(will) };
    const looks = lookTables(a, b);
    // `fill` reads the open dataset: only when the incoming view is for it (the page passes it then)
    const viewRows = viewChanges(a, b);
    // the live side is a capture: it already holds what the page chose, so its colour is as captured and only the axes are read as the page's choice (design 3)
    const env = { old: { ...envOf(a.siteStyle, looks.live, a.fill), live: true }, new: envOf(a.siteStyle, looks.incoming, a.fill) };
    env.new.cellsRow = viewRows.some(r => r.key === 'subset');
    env.new.sources = sourcesAfter(was, will, a.sourceOrder);
    env.new.survivorsUnordered = !Array.isArray(a.sourceOrder);
    const byId = new Map(was.map(p => [p.id, p]));
    const incoming = new Map(will.map(p => [p.id, p]));
    env.given = givenByHand(a, b);
    env.leaving = b.origin === 'proposal' ? a.siteStyle || {} : null;
    env.new.uses = referencesWithin([...new Map([...byId, ...incoming]).values()]).uses;
    const counts = { new: 0, changed: 0, unchanged: 0, closed: 0, arrivesClosed: 0 };
    const panels = [];
    const add = (p, status, changes = []) => {
        counts[status] += 1;
        panels.push({ id: p.id, type: p.type, title: p.title || p.id, status, changes });
    };
    const differing = new Set();            // ids whose settings differ (for what follows them)
    const closing = new Map();              // id -> what changes in a panel that is open now and arrives closed
    const viaFollow = new Set();            // ids that differ only because they follow one that does
    if (b.styleOnly) {
        // a set that is only a style opens no panel: each open plot on Default of a type the table changes shows its look rows
        for (const p of was.filter(isOpen)) {
            const now = { ...p, config: { ...p.config } };
            const changes = p.config && p.config.styleDefault === true ? changed(now, now, titles, env) : [];
            if (changes.length) add(p, 'changed', changes); else counts.unchanged += 1;
        }
        const viewRows = looks.differs ? [{ key: 'look', label: 'Default plot look', old: null, new: null }] : [];
        return { dataset, view: viewRows, panels, counts: { ...counts, unchanged: 0 }, same: !viewRows.length && !counts.changed };
    }
    for (const p of will) {
        const now = byId.get(p.id);
        const nowOpen = !!now && isOpen(now);
        if (!isOpen(p)) {
            const changes = now ? changed(now, p, titles, env) : [];
            if (changes.length) differing.add(p.id);
            if (nowOpen) closing.set(p.id, changes);
            else if (changes.length) { add(p, 'changed', changes); panels[panels.length - 1].closed = true; }
            else if (!now && b.origin === 'proposal' && env.given.has(p.id)) { add(p, 'new', givenRows(env.given.get(p.id))); panels[panels.length - 1].closed = true; }
            else counts.arrivesClosed += 1;
            continue;
        }
        if (!nowOpen) {
            // a panel that was not there brings the names it holds: said of a view an agent wrote
            const changes = now ? changed(now, p, titles, env) : b.origin === 'proposal' ? givenRows(env.given.get(p.id)) : [];
            if (now && changes.length) differing.add(p.id);
            add(p, 'new', changes);
            continue;
        }
        // a tile listed without a `panelConfigs` entry is the entry {}: both ways of opening a view remove every id it names, and the panel is built from nothing (design 12.1)
        const changes = changed(now, p, titles, env);
        if (changes.length) differing.add(p.id);
        add(p, changes.length ? 'changed' : 'unchanged', changes);
    }
    // a panel that follows a closed panel which differs is changed with it, along the chain (K8)
    for (let moved2 = true; moved2;) {
        moved2 = false;
        for (const entry of panels) {
            if (entry.status === 'new' || entry.status === 'closed') continue;
            const p = incoming.get(entry.id);
            const target = p && followsOf(p, env.new).find(id => differing.has(id) && (viaFollow.has(id) || !(isOpen(byId.get(id) || { config: { _closed: true } }) && incoming.get(id) && isOpen(incoming.get(id)))));
            if (!target || entry.changes.some(c => c.key === 'follows')) continue;
            const t = incoming.get(target) || byId.get(target);
            entry.changes.unshift({ key: 'follows', hides: true, label: `Follows ${(t && (t.title || t.id)) || target}, which changes`, old: null, new: null });
            if (entry.status === 'unchanged') { entry.status = 'changed'; counts.unchanged -= 1; counts.changed += 1; }
            if (!differing.has(entry.id)) { differing.add(entry.id); viaFollow.add(entry.id); moved2 = true; }
        }
    }
    for (const p of was) {
        // open now, and not open in the incoming view (absent, or arriving closed): Load closes it
        const next = incoming.get(p.id);
        if (isOpen(p) && !(next && isOpen(next))) add(p, 'closed', closing.get(p.id) || (next ? [] : givenRows(env.given.get(p.id))));
        else if (!next && env.given.has(p.id)) { add(p, 'changed', givenRows(env.given.get(p.id))); panels[panels.length - 1].closed = true; }
    }
    const view = viewRows;
    if (looks.differs) view.push({ key: 'look', label: 'Default plot look', old: null, new: null });
    return { dataset, view, panels, counts, same: !dataset && !view.length && !counts.new && !counts.changed && !counts.closed };
}

/** One change as a line: `Point size: 6 → 9`. */
export function changeText(change) {
    return change.old === null && change.new === null ? change.label : `${change.label}: ${change.old} → ${change.new}`;
}
