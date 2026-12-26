/**
 * The pure rules of a proposal the page applies (M3 contract 5.2, 6.2): the document is checked against the card's hash before it is parsed,
 * and which tiles a preview outlines. No DOM, no page state: the Node suite runs them as they are.
 */
import { referencesWithin } from '../utils/panel-references.js';
import { linkPanels } from '../utils/portable-link.js';
import { quoted } from './dom.js';
import { cutApart, oneLine } from '../utils/one-line.js';
import { descriptorOf } from '../panels/schema/index.js';

const hex = (bytes) => Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('');

/**
 * The document of a proposal, checked: `{page, document}`, or `{problem: 'insecure'|'hash'}`. The text is hashed before it is parsed, and
 * that same text is parsed.
 * @param {{proposal: Function}} api
 * @param {{id: string, sha256: string}} proposal - the card form
 */
export async function checkedDocument(api, proposal, subtle = globalThis.crypto && globalThis.crypto.subtle) {
    if (!subtle) return { problem: 'insecure' };
    const page = await api.proposal(proposal.id);
    const text = typeof page.document === 'string' ? page.document : '';
    if (hex(await subtle.digest('SHA-256', new TextEncoder().encode(text))) !== proposal.sha256) return { problem: 'hash', page };
    return { page, document: JSON.parse(text) };
}

/** The settings of a table that the server compares (annzarro/server/agent/table_filters.py `SETTINGS`): its filter, its search, how the search reads its text, its columns and what they are computed by. */
// export-unused-ok: held to the server's list by annzarro/tests/js/agents-table-filters.test.mjs
export const FILTER_SETTINGS = ['searchBuilderConfig', 'searchText', 'columns', 'methods', 'searchRegex', 'searchSmart', 'searchCaseInsensitive'];

/** `id` and every panel it reads, for its rows or for what it shows. */
function readBy(id, uses, found = new Set()) {
    if (found.has(id)) return found;
    found.add(id);
    for (const source of uses.get(id) || []) readBy(source, uses, found);
    return found;
}
/** `value` with its keys sorted at every depth, as the server stores a proposal. */
export const inOrder = (value) => (Array.isArray(value) ? value.map(inOrder) : value && typeof value === 'object'
    ? Object.fromEntries(Object.keys(value).sort().map((key) => [key, inOrder(value[key])])) : value);
const isFiltered = ({ searchText, searchBuilderConfig: filter }) => !!searchText || !!(filter && filter.criteria && filter.criteria.length);
const panelsOf = (plan) => new Map([...linkPanels(plan && plan.view), ...((plan && plan.closedPanels) || [])].map((p) => [p.id, p]));
export const titled = (panel) => panel && ((panel.config && panel.config.title) || panel.title || panel.id);

/**
 * The filter and search of every table in `view`, closed ones too, as an accept without a press sends them: `{table id: {config, follows, closed}}`.
 * `follows`: the panels that follow its rows, each with whether it leaves out what the table leaves out.
 */
export function filtersOnScreen(view) {
    const panels = panelsOf({ view });
    return Object.fromEntries([...panels].filter(([, p]) => isFiltered(p.config)).map(([id, { config }]) => [id, {
        config: Object.fromEntries(FILTER_SETTINGS.filter((key) => config[key] !== undefined).map((key) => [key, config[key]])),
        follows: [...panels.values()].filter((p) => p.config.tableFilter === id).map((p) => [p.id, !!p.config.removeNonTableEntries]),
        closed: !!config._closed,
    }]));
}

/** The title of a panel of `view`, or null where it holds none of that id. */
export const titleIn = (view, id) => titled(panelsOf({ view }).get(id)) || null;

/** The panels there are once `after` is open: a closed one it does not name stays closed as it is. */
const panelsThen = (before, after) => new Map([...[...panelsOf(before)].filter(([, p]) => p.config._closed), ...panelsOf(after)]);

/** The panels that read one of `tables`, at first or second hand, closed ones too, before or after `after` opens: `[{id, title, closed}]`, without the tables. */
function reachOf(tables, before, after) {
    const was = panelsOf(before);
    const will = panelsThen(before, after);
    const readers = [was, will].flatMap((panels) => {
        const { uses } = referencesWithin([...panels.values()]);
        return [...panels.keys()].filter((id) => [...readBy(id, uses)].some((source) => source !== id && tables.has(source)));
    });
    return [...new Set(readers)].filter((id) => will.has(id) && !tables.has(id))
        .map((id) => ({ id, title: titled(will.get(id)), closed: !!will.get(id).config._closed }));
}

/** The panels of `before` that `after` computes differently: a setting other than a title or a look is another one. */
function recomputed(before, after) {
    const [was, will] = [panelsOf(before), panelsOf(after)];
    const said = (value) => (value === undefined || value === '' ? 'null' : JSON.stringify(value));
    return new Set([...will].filter(([id, now]) => {
        const old = was.get(id), { keys = {} } = descriptorOf(now.type) || {};
        const counts = (key) => keys[key] && !keys[key].transient && !['look', 'none'].includes(keys[key].plots) && key !== 'title';
        return old && Object.keys({ ...old.config, ...now.config }).some((key) => counts(key) && said(old.config[key]) !== said(now.config[key]));
    }).map(([id]) => id));
}

/** The tables whose filter or search stays, closed ones too, that read a panel that is computed differently: other rows pass. */
function stirred(tables, before, after) {
    const will = panelsThen(before, after), other = recomputed(before, after), { uses } = referencesWithin([...will.values()]);
    return [...will].filter(([id, p]) => !tables.has(id) && isFiltered(p.config) && [...readBy(id, uses)].some((source) => source !== id && other.has(source))).map(([id]) => id);
}

const PART = { filter: 'Filter', search: 'Search' };
/** A filter in a sentence; `other`: who set the one before, where that was not the user, and what the user had. */
function filterText(head, old, now, other = null) {
    const before = !other ? old : `${old ?? 'none'} (${other.by}). Yours: ${other.yours === undefined ? 'the same as now' : other.yours ?? 'none'}`;
    if (now === null) return `${head} taken away: ${before}.`;
    return old === now ? `${head} changed: ${now}.` : `${head}: ${now}.${before === null ? '' : ` Before: ${before}.`}`;
}
/** Where the server's words count what they leave out, everything a filter holds, from the page's own comparison (`rows`). What is in quotes is not the server's. */
const inFull = (rows, text) => (/\bmore\b/.test(text.replace(/“[^”]*”/g, '')) ? rows.map((c) => ` In full: ${changeLine(c, true)}.`).join('') : '');
/** One sentence for each filter and search that changes. `changed` is the server's answer: its words are AnnZarro's, with every value in quotes. */
function filterLines(changed, titleOf, rowsOf) {
    return changed.flatMap((one) => Object.entries(PART).filter(([part]) => one[part]).map(([part, word]) => {
        const [old, now] = one[part];
        const head = `${word} of ${quoted(titleOf(one.panel))}`, text = filterText(head, old, now);
        return { text, whole: text + inFull(rowsOf(one.panel), text), head, old, new: now, panel: one.panel, of: FILTER_SETTINGS, part, hides: true };
    }));
}

/**
 * What a change without a press did, as its notice tells it: `{filters, reach, losses, others}`, each a list of sentences; `filters` and `others` as `{text, panel, of, hides}`: whose settings they tell, and whether they leave something out.
 * @param {object} diff - utils/view-diff.js
 * @param {Array} changed - `filters` of the accept's answer
 */
export function changeTold(diff, changed, before, after, losses = []) {
    const [was, will] = [panelsOf(before), panelsThen(before, after)];
    const tables = new Set(changed.filter((one) => Object.keys(PART).some((part) => one[part])).map((one) => one.panel));
    const others = stirred(tables, before, after);
    const reach = [...others.map((id) => ({ id, title: titled(will.get(id)), closed: !!will.get(id).config._closed })),
        ...(tables.size || others.length ? reachOf(new Set([...tables, ...others]), before, after) : [])];
    return { filters: filterLines(changed, (id) => [will, was].map((all) => titled(all.get(id))).find((title) => title && title !== id) || id, (id) => diff.panels.filter((p) => p.id === id).flatMap((p) => p.changes).filter((c) => c.key === 'rows')), losses,
        reach: reach.map((p) => `${quoted(p.title)}${p.closed ? ' (closed)' : ''}`), others: changeList(diff, tables, new Set(reach.map((p) => p.id))) };
}

/** That a panel is new. Whether it is open is a setting of its own (`OPEN`). */
const OPEN = '_open';
export const newLine = (id, title, closed) => { const text = `${quoted(title)} is new${closed ? ', closed' : ''}`; return { text, whole: text, panel: id, of: [OPEN], hides: false }; };
/** What a set of added panels did: each by its title. */
export const addedTold = (view) => ({ filters: [], reach: [], losses: [], others: [...panelsOf({ view }).values()].map((p) => newLine(p.id, titled(p), true)) });

const textOf = (line) => line.text ?? line, wholeOf = (line) => line.whole ?? textOf(line);
const reachLine = (reach, most, left) => (reach.length ? [`Also changes: ${[reach.slice(0, most).join(', '), ...left(reach, most)].join(' ')}`] : []);
const morePanels = (list, most) => (list.length > most ? [`and ${list.length - most} more panel${list.length - most === 1 ? '' : 's'}`] : []);

/** The sentences of {@link changeTold}: the filters first, then what they reach, then what could not be kept, then the rest. At most `most` of the filters, of what they reach and of the rest, with the count of what is left. */
export function toldLines({ filters, reach, losses, others }, most = Infinity) {
    const textOfLine = most === Infinity ? wholeOf : textOf;
    const left = (list, words) => (list.length > most ? [words(list.length - most)] : []);
    const plural = (n, word) => `and ${n} more ${word}${n === 1 ? '' : 's'}`;
    return [...filters.slice(0, most).map(textOfLine), ...left(filters, (n) => plural(n, 'filter')),
        ...reachLine(reach, most, morePanels),
        ...losses, ...others.slice(0, most).map(textOfLine), ...left(others, (n) => `and ${n} more`)];
}

/** The length of a list of values in the notice (chosen). */
const VALUES = 100;
/** The length of a value in the notice (chosen). */
const VALUE = 30;      // contract-value-ok: a character count, not limits.levelRenewS seconds

/** Every word of a line is AnnZarro's own or stands in quotes, as a title or a value can be an agent's: bare are numbers and the words a switch or an absent value has. */
const valueText = (label, value, most = VALUE) => (/^-?\d+(\.\d+)?$|^(automatic|off)( \(-?\d+(\.\d+)?\))?$/.test(value) || (!/title/i.test(label) && ['on', 'off', 'default', 'none'].includes(value)) ? value : quoted(value, most));

/** A change in a line, its values cut unless `whole`. `other`: who set the value before, where that was not the user, and what the user had (undefined: what it is now). */
function changeLine({ key, label, old, new: now, holds }, whole = false, other = null) {
    if (key === 'follows') return 'follows a panel that changes, so it may show other cells or genes';       // its label holds that panel's title
    const [long, short] = whole ? [Infinity, Infinity] : [VALUES, VALUE], more = holds ? ` (${whole ? holds : oneLine(holds, VALUES)})` : '';
    if (old === null) return now === null ? label : `${label}: ${valueText(label, now, long)}${more}`;
    const [was, will] = cutApart(old, now, short);
    const theirs = other ? ` (${other.by})` : '', yours = !other ? '' : other.yours === undefined ? ', as you had it' : `, yours was ${valueText(label, other.yours ?? 'none', short)}`;
    return `${label}: ${valueText(label, was, short)}${theirs} → ${valueText(label, will, short)}${more}${yours}`;
}

/** The lines `told` where the value before may be another agent's: `had`, the same against what the user had. `by`: whose it is. */
export function withOther(told, had, by) {
    const at = (line) => JSON.stringify([line.panel, line.head, line.row ? line.row.label : '']), settings = (line) => (line.of || []).map((k) => JSON.stringify([line.panel, k]));
    // the first of two lines in one place counts
    const places = (lines) => ({ byPlace: new Map([...lines].reverse().map((l) => [at(l), l])), told: new Set(lines.flatMap(settings)) });
    const mark = (lines, theirs, write) => lines.map((line) => {
        const mine = theirs.byPlace.get(at(line));
        if (line.old === undefined || (!line.row ? false : line.old === null) || (mine && mine.old === line.old)) return line;
        const known = mine || !settings(line).some((s) => theirs.told.has(s));
        return known ? { ...line, ...write(line, { by, yours: mine ? mine.old : undefined }) } : line;
    });
    return { ...told, filters: mark(told.filters, places(had.filters), (l, other) => { const text = filterText(l.head, l.old, l.new, other); return { text, whole: text + l.whole.slice(l.text.length) }; }),
        others: mark(told.others, places(had.others), (l, other) => ({ text: l.head + changeLine(l.row, false, other), whole: l.head + changeLine(l.row, true, other) })) };
}

/** Every line of {@link changeTold} by itself: `[{text, whole, first}]`, `first`: it leaves something out or changes what follows a panel. */
export const linesOf = ({ filters, reach, losses, others }) => [
    ...filters.map((one) => [one, true]), ...others.filter((one) => one.hides).map((one) => [one, true]), ...reachLine(reach, Infinity, morePanels).map((one) => [one, true]),
    ...others.filter((one) => !one.hides).map((one) => [one, false]), ...losses.map((one) => [one, false])].map(([one, first]) => ({ text: textOf(one), whole: wholeOf(one), first }));

/**
 * What else a proposal changes, one line for each (`tables`, `reach`: the ids whose filter, or whose rows, are told already): first what leaves cells, genes or groups out, then the panels that close, then the
 * rest. A title and a value can be an agent's: quoted, one line, cut.
 */
// export-unused-ok: its lines are unit-tested on their own
export const changeLines = (diff, tables, reach) => changeList(diff, tables, reach).map(textOf);

function changeList({ view, panels }, tables = new Set(), reach = new Set()) {
    const told = (p, c) => (c.key === 'rows' && tables.has(p.id)) || (c.key === 'follows' && reach.has(p.id));
    const line = (head, c, panel, of, hides) => ({ text: head + changeLine(c), whole: head + changeLine(c, true), head, row: c, old: c.old, panel, of, hides });
    const opened = (p) => {
        if (p.status === 'changed' || p.status === 'unchanged') return [];
        const closes = p.status === 'closed';      // enum-scan-ok: a panel of the comparison that closes, no status of a proposal
        if (!closes) return [[2, newLine(p.id, p.title, !!p.closed)]];
        const text = `${quoted(p.title)} closed`;
        return [[1, { text, whole: text, panel: p.id, of: [OPEN], hides: true }]];
    };
    const lines = panels.flatMap((p) => [...opened(p), ...p.changes.filter((c) => !told(p, c)).map((c) => [c.key === 'name' ? -1 : c.hides ? 0 : 2,
        line(`${quoted(p.title)}${p.closed ? ' (closed)' : ''}${['name', 'colour'].includes(c.key) ? ':' : ''} `, c, p.id, c.of || [], !!c.hides)])]);
    return [...lines, ...view.map((c) => [2, line('', c, null, [c.key], c.key === 'subset')])].sort(([a], [b]) => a - b).map(([, one]) => one);
}

/** The tiles a preview outlines: those the comparison calls New or Changed. */
export const outlineIds = (diff) => ((diff && diff.panels) || []).filter((p) => p.status === 'new' || (p.status === 'changed' && !p.closed)).map((p) => p.id);
