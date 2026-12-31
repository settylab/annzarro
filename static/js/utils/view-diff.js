/**
 * What opening one view in place of another would change: a pure comparison, with no DOM, no data and no fetch (design 0.10.0, "Preview
 * with highlights"). The cards of Open link… and Load show it to everyone ("what will change"); a proposal's preview reuses it.
 *
 *   diffViews(before, after) -> {
 *     dataset: {old, new}|null,                 the dataset changes: stated on a line of its own, first
 *     view:    [{key, label, old, new}],        focus (gene, cell, species) and subset, in that order, only what differs
 *     panels:  [{id, type, title, status, changes: [{label, old, new}], closed?}],   `closed`: Changed, in the closed list before and after
 *              (`replaces`, `replacedBy`: a New one and one Closed by this that are the same in type, title and every setting: the other's id)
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
import { AUTO, summarizeConfig, setTitleOf } from './panel-summary.js';
import { sameDatasetPath } from './deeplink.js';
import { takeNames, withoutKeptNames } from './names-of-dataset.js';
import { holdsText, givenChanges } from './names-given.js';
import { describeCondition, sameSubset } from './subset.js';
import { arrangement } from './url-history.js';
import { referencesWithin } from './panel-references.js';
import { isLookKey, viewStyleChange } from './session-style.js';
import { valueDiff, valueText, keyWords, isOurs, AUTO_IF_EMPTY } from './value-diff.js';
import { cutApart } from './one-line.js';

// What a panel is once opened, and how two such forms compare: the page registers them (panels/registrations.js), as it does the summaries, because
// utils/ may not import panels/ (panels/schema/opened-form.js).
const unregistered = () => { throw new Error('view-diff: registerOpenedForm was not called (panels/registrations.js is imported by the page)'); };
let openedForm = unregistered, compareOpened = unregistered, isKnown = unregistered, classOf = unregistered, defaultTitle = unregistered;
let labelOf = unregistered, viewKeyLabel = unregistered, focusKeys = unregistered, fillKindOf = unregistered, tableSourceTypes = unregistered, leavesOut = unregistered, isKeyName = unregistered, switchedBy = unregistered;

/**
 * @param {{openedForm: Function, compareOpened: Function, isKnown: Function, classOf: Function, defaultTitle: Function, labelOf: Function, viewKeyLabel: Function,
 *   fillKindOf: Function, tableSourceTypes: Function, leavesOut: Function, focusKeys: Function, isKeyName: Function, switchedBy: Function}} api - from the descriptors (panels/schema/index.js): the words of a key, the kind of
 *   fill a type has (`entity` of a type that has `filledAtOpen` keys), and the types a table filter may name (`via: 'filter'`)
 */
export function registerOpenedForm(api) {
    ({ openedForm, compareOpened, isKnown, classOf, defaultTitle, labelOf, viewKeyLabel, focusKeys, fillKindOf, tableSourceTypes, leavesOut, isKeyName, switchedBy } = api);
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

/** The conditions of a filter as words: three, then "and n more"; the ones `beside` (the other side's) lacks come first, and so do their values. */
function conditionsText(where, beside) {
    const listOf = (given) => (Array.isArray(given) ? given : []).filter(c => c && typeof c === 'object');
    const others = listOf(beside), first = (items, isThere) => [...items.filter((v) => !isThere(v)), ...items.filter(isThere)];
    const list = first(listOf(where), (c) => others.some((o) => same(o, c))).map((c) => {
        const twin = Array.isArray(c.values) && others.find((o) => o.col === c.col && o.op === c.op && Array.isArray(o.values));
        return twin ? { ...c, values: first(c.values, (v) => twin.values.includes(v)) } : c;
    });
    if (!list.length) return '';
    const shown = list.slice(0, 3).map(describeCondition).join('; ');
    return list.length > 3 ? `${shown} and ${list.length - 3} more` : shown;
}

/** A short text for a subset: null shows every cell. `beside`: the other side's, so that what differs is said. */
function subsetText(subset, beside) {
    const other = beside && typeof beside === 'object' ? beside : {};
    if (subset === null) return 'every cell';
    if (subset === undefined) return 'the default';
    if (typeof subset !== 'object') return String(subset);
    const parts = [Number.isFinite(subset.n) ? `${Number(subset.n).toLocaleString('en-US')} cells` : 'a subset of cells'];
    const where = conditionsText(subset.where, other.where);
    if (where) parts.push(`filtered by ${where}`);
    else if (subset.where) parts.push('filtered');
    if (subset.balance) parts.push(`balanced by ${subset.balance}`);
    if (subset.seed !== undefined && other.seed !== undefined && !same(subset.seed, other.seed)) parts.push(`seed ${subset.seed}`);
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
        if (!same(was[key] ?? null, v)) out.push({ key, label, old: focusText(was[key]), new: focusText(v), ours: [isOurs(was[key]) && typeof was[key] !== 'number', false] });
    }
    // the row is the page's own comparison (main.js applyView: utils/subset.js sameSubset), so the card says "changes" exactly when opening applies a subset
    if (after.view && after.view.subset !== undefined && !sameSubset(before.view ? before.view.subset : undefined, after.view.subset)) {
        const was = before.view ? before.view.subset : undefined, will = after.view.subset;
        const [old, now] = [subsetText(was, will), subsetText(will, was)];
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
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
/** Which settings a row tells (`of`), and whether they choose a table's rows. */
const rowsKey = (keys) => ({ of: keys, ...(keys.some((k) => CHOOSES_ROWS.includes(k)) ? { key: 'rows' } : {}) });

/**
 * The rows of the settings a switch puts out of force (`switchedBy` of the schema): one for a setting and its switch, with what was on screen, never a value that
 * is only stored: a size the page works out is "auto", with the size where the open panel has it, and what it will be is not known. `keys`: those that differ.
 */
function switchedRows(type, keys, was, a, b) {
    const out = [];
    for (const [key, { by, word }] of Object.entries(switchedBy(type))) {
        if (![key, by].some((k) => keys.includes(k))) continue;
        // a number beside the word: the size the open panel has, or, where only what is kept under the switch differs, what that is
        const kept = a[by] === true && b[by] === true, shown = word === AUTO && !was._closed ? was[key] : undefined;
        const [old, now] = [[a, kept ? a[key] : shown], [b, kept ? b[key] : undefined]]
            .map(([form, beside]) => (form[by] !== true ? valueText(form[key]) : Number.isFinite(beside) ? `${word} (${valueText(beside)})` : word));
        out.push({ label: wordsOf(type, key), old, new: now, ours: [a, b].map((form) => form[by] === true || isOurs(form[key])), ...rowsKey([by, key]) });
    }
    return out;
}

/** The differences between two summaries, row by row: inputs, then settings. Each carries the `keys` of the row that says it. */
function summaryChanges(was, will) {
    const out = [];
    for (const [kind, absent] of [['inputs', 'none'], ['settings', 'default']]) {
        const old = new Map(was[kind].map(r => [r.label, r]));
        const now = new Map(will[kind].map(r => [r.label, r]));
        for (const label of [...now.keys(), ...[...old.keys()].filter(k => !now.has(k))]) {
            const keys = (now.get(label) || old.get(label)).keys || [], empty = keys.some((k) => AUTO_IF_EMPTY.includes(k)) ? AUTO : absent;
            const [a, b] = [old, now].map((side) => (side.has(label) ? String(side.get(label).value) : empty));
            // a row that is not there is told by our word
            if (a !== b) out.push({ label, old: a, new: b, ours: [!old.has(label), !now.has(label)], keys });
        }
    }
    return out;
}

/** The parts of a setting that decide which cells or groups there are, wherever they stand. */
const LEAVES_OUT = ['unticked', 'ticked', 'levels', 'rest', 'binning', 'hiddenLevels', 'member'];

/** The two values of a setting nobody declared, each as one text. */
const unknownValues = (key, a, b) => {
    const [old, now] = cutApart(...[a, b].map((v) => (v === undefined ? 'none' : `${key}: ${valueText(v)}`)), Infinity);
    return { old, new: now, ours: [a, b].map((v) => v === undefined) };
};
/** A list of the names given by hand in the order of what they are of: another order of it is no change. */
const inOrder = (v) => (Array.isArray(v) && v.every((o) => o && o.name !== undefined) ? [...v].sort((x, y) => (JSON.stringify(x) < JSON.stringify(y) ? -1 : 1)) : v);
/** Every text in a setting that can be the id of a panel. */
const panelIdsIn = (v) => (typeof v === 'string' ? [v] : v && typeof v === 'object' ? Object.values(v).flatMap(panelIdsIn) : []);

/** What a setting is called: its label in the panel, else its key in words. */
function wordsOf(type, key) {
    const label = labelOf(type, key), words = keyWords(label);
    return label === key ? words[0].toUpperCase() + words.slice(1) : label;
}

const rank = (row) => (row.key === 'name' ? 0 : row.hides ? 1 : 2);

/** The rows of the names and colours given by hand that differ (names-given.js), each a sentence. */
const givenRows = (given) => (given ? [...given.names.map((label) => ({ key: 'name', label, old: null, new: null })),
    ...given.colours.map((label) => ({ key: given.asks ? 'name' : 'colour', label, old: null, new: null }))] : []);

/** Settings without the names and colours given by hand (and, with `palettes`, without the palettes of groups), and with the order of the groups. */
function namelessForm(form, palettes = false) {
    const { rest } = takeNames(form);
    if (palettes) {
        const bare = (colors) => { if (!isObject(colors)) return colors; const more = Object.entries(colors).filter(([k]) => !['palette', 'start', 'by'].includes(k)); return more.length ? Object.fromEntries(more) : undefined; };
        const factor = (f) => (isObject(f) && f.colors ? { ...f, colors: bare(f.colors) } : f);
        for (const k of ['x', 'y', 'split']) if (isObject(rest[k])) rest[k] = factor(rest[k]);
        if (Array.isArray(rest.partitionings)) Object.assign(rest, { partitionings: rest.partitionings.map(factor), colors: bare(rest.colors) });
        else if (isObject(rest.x)) rest.color = bare(rest.color);
    }
    const plain = Array.isArray(rest.sets) ? { ...rest, sets: rest.sets.map((set) => ({ ...set, color: undefined })) } : rest;
    return { ...plain, order: form.order, ...(rest.groupOverrides ? {} : { groupOverrides: [] }) };      // none and no list are one
}

/**
 * The names and colours given by hand that opening `after` in place of `before` would change (names-given.js `givenChanges`): `Map id -> {names, colours, asks}`.
 * A panel the view does not name stays, closed: a name of it can come to stand on other cells. `before.shown(panel)`: the colours on screen of its groups; `before.adds`: `after` is a
 * set to add.
 */
export function givenByHand(before, after) {
    // a set to add: every name in it is new, and the panels that are there stay
    const there = panelsOf(before || {}), [was, will] = [before && before.adds ? [] : there, panelsOf(after || {})];
    const named = new Set(will.map(p => p.id));
    return givenChanges(was, [...will, ...was.filter(p => !named.has(p.id))], { there, read: (p) => openedForm(p.type, p.config, {}) || p.config, shown: before && before.shown });
}

/**
 * What differs between an open panel and its incoming settings (design 0100-view-diff, sections 3 and 4): both are read through `openedForm`, the
 * settings the panel has once it is built, so what the card says is what opening does. Summary rows first, in the panel's own words; then the zoom;
 * then every differing key no differing summary row accounts for.
 */
function changed(was, will, titles, env) {
    const out = givenRows(env.given.get(will.id));
    const named = (p) => (p.config && typeof p.config.title === 'string' && p.config.title) || (p.title && p.title !== p.id ? p.title : '') || defaultTitle(p.type) || p.id;
    // what a name's or a palette's line says is not said again as a setting
    const { names: givenNames = [], colours: givenColours = [], titled: isTitled = false } = env.given.get(will.id) || {};
    const isList = isTitled, palettes = givenColours.some((line) => /^Palette of |^Groups colored by/.test(line));
    const isSaid = (k) => (isList && ['genes', 'down'].includes(k) && givenNames.some((line) => line.includes('other genes'))) || (palettes && k === 'categoryPalette');
    if (named(was) !== named(will) && !isList) out.push({ label: 'Title', old: named(was), new: named(will), of: ['title'] });
    const a = openedForm(was.type, was.config, env.old);
    const b = openedForm(will.type, will.config, env.new);
    if (!a || !b) return out;
    const found = compareOpened(will.type, a, b, env.leaving);
    // a key the page chooses when it opens is not a difference to show in numbers: the card says so in words (the summary rows of it go)
    const chosen = found.chosen;
    const bareNames = [a, b].map((form) => namelessForm(form, palettes));
    const onlyNames = (k) => out.length > 0 && !same(a[k], b[k]) && same(bareNames[0][k], bareNames[1][k]);
    // a line about a color says which settings hold it, as every other line does
    const ofGiven = out.filter((row) => givenColours.includes(row.label));
    const held = !ofGiven.length ? [] : found.keys.filter((k) => (palettes && k === 'categoryPalette') || (!same(a[k], b[k]) && [a, b].some((form, i) => !same(form[k], bareNames[i][k]))));
    if (held.length) for (const row of ofGiven) row.of = held;
    const zooms = found.zoom ? [...new Set([...Object.keys(a), ...Object.keys(b)])].filter(k => classOf(will.type, k) === 'K9') : [];
    const differing = found.keys.filter(k => !chosen.includes(k) && classOf(will.type, k) !== 'K9' && !onlyNames(k) && !isSaid(k));
    // a plain value is said as the panel's own summary says it; whatever has parts, by the part that differs (value-diff.js), never by how many there are
    const plain = (v) => v === null || !['object', 'boolean'].includes(typeof v);
    const rows = summaryChanges(summarizeConfig(was.type, a, { titleOf: titles.old }), summarizeConfig(will.type, b, { titleOf: titles.new }))
        .filter(r => r.keys.length && !r.keys.some(isSaid) && !r.keys.some(k => chosen.includes(k)) && r.keys.every(k => plain(a[k]) && plain(b[k])));
    const hides = (k, path = []) => leavesOut(will.type, k, [a, b]) || path.some(part => LEAVES_OUT.includes(part));
    out.push(...rows.map(({ label, old, new: now, ours, keys }) => ({ label, old, new: now, ours: [a, b].map((form, i) => ours[i] || (keys.length === 1 && typeof form[keys[0]] === 'number')), ...(keys.some((k) => hides(k)) ? { hides: true } : {}), ...rowsKey(keys) })));
    for (const k of chosen) out.push({ label: `${labelOf(will.type, k)}: chosen when it opens`, old: null, new: null, of: [k] });
    const switched = switchedRows(will.type, differing, was.config || {}, a, b);
    out.push(...switched);
    const said = new Set([...rows.flatMap(r => r.keys), ...switched.flatMap((r) => r.of)]);
    // two panels of one title are not one source: its id says which
    const twice = (id) => { const title = titles.new(id) || titles.old(id); return title && env.titled(title) > 1 ? `${title} (${id})` : title; };
    const ctx = { titleOf: twice, known: isKeyName };
    for (const k of differing.filter(key => !said.has(key))) {
        // a look is compared as it opens: with what the page fills in
        const [x, y] = classOf(will.type, k) === 'K7' || !isKnown(will.type, k) || isLookKey(will.type, k) ? found.values.get(k) : [a[k], b[k]];
        const rowsOf = (label, one, two) => valueDiff(one, two, label, { ...ctx, key: k, named: a[k] }).map(({ path, ...row }) => ({ ...row, ...(hides(k, path) ? { hides: true } : {}), ...rowsKey([k]) }));
        // what nobody declared is one value, and its name is not repeated: it can be any text
        if (!isKnown(will.type, k)) { out.push({ label: 'A setting AnnZarro does not know', ...unknownValues(k, x, y), of: [k] }); continue; }
        // an agent's own words stand in the user's figure: the line says whose they are
        const label = wordsOf(will.type, k) + (env.leaving && /axisTitle$/.test(k) && y ? ', written by the agent' : '');
        const bareRows = rowsOf(label, x === a[k] ? bareNames[0][k] : x, y === b[k] ? bareNames[1][k] : y);
        const parts = bareRows.length ? bareRows : rowsOf(label, inOrder(x), inOrder(y));
        // a setting that differs is never passed over in silence, whatever part of it nobody words
        const told = parts.length ? parts : [{ label: `${label}: changed`, old: null, new: null, of: [k] }];
        // a title that was not there: no word stands for it, as any word could be one
        out.push(...(/axisTitle$/.test(k) && !x ? told.map((row) => ({ ...row, old: null })) : told));
    }
    if (found.zoom === 'reset') out.push({ label: 'Zoom: reset', old: null, new: null, of: zooms });
    // points can go out of sight with a zoom
    else for (const k of zooms) out.push(...valueDiff(a[k], b[k], 'Zoom', { unset: 'the whole plot' }).map((row) => ({ label: row.label, old: row.old, new: row.new, hides: true, of: [k] })));
    // a source that moves to another panel: what that one holds, as its title says nothing sure
    const come = new Map([...new Set(out.flatMap((row) => row.of || []))].map((k) => {
        const there = new Set(panelIdsIn(a[k]));
        return [k, [...new Set(panelIdsIn(b[k]))].filter((id) => env.byId.has(id) && !there.has(id))];
    }));
    for (const row of out) {
        const ids = (row.of || []).flatMap((k) => come.get(k));
        const holds = [...new Set(ids)].map((id) => holdsText(env.byId.get(id))).filter(Boolean);
        if (row.new !== null && holds.length) row.holds = `holds ${holds.join('; ')}`;
    }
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
    env.byId = new Map([...byId, ...incoming]);
    env.given = givenByHand(a, b);
    env.titled = (title) => new Set([...was, ...will].filter(p => titles.new(p.id) === title || titles.old(p.id) === title).map(p => p.id)).size;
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
            else if (!now && b.origin === 'proposal') { add(p, 'new', givenRows(env.given.get(p.id))); panels[panels.length - 1].closed = true; }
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
    // the same panel under another id: a panel that goes and one that comes, alike in type, title and every setting (never on another dataset)
    for (const gone of dataset ? [] : panels.filter(p => p.status === 'closed' && !p.changes.length)) {
        const twin = panels.find(p => p.status === 'new' && !p.closed && !p.changes.length && !p.replaces && !byId.has(p.id) && p.type === gone.type && p.title === gone.title
            && !changed(byId.get(gone.id), incoming.get(p.id), titles, env).length);
        if (twin) { twin.replaces = gone.id; gone.replacedBy = twin.id; }
    }
    const view = viewRows;
    if (looks.differs) view.push({ key: 'look', label: 'Default plot look', old: null, new: null });
    return { dataset, view, panels, counts, same: !dataset && !view.length && !counts.new && !counts.changed && !counts.closed };
}

/** One change as a line: `Point size: 6 → 9`. */
export function changeText(change) {
    const holds = change.holds ? ` (${change.holds})` : '';
    if (change.old === null && change.new !== null) return `${change.label}: ${change.new}${holds}`;
    return change.old === null && change.new === null ? change.label : `${change.label}: ${change.old} → ${change.new}${holds}`;
}
