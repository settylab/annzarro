/**
 * The pure rules of a proposal the page applies (M3 contract 5.2, 6.2): the document is checked against the card's hash before it is parsed,
 * and which tiles a preview outlines. No DOM, no page state: the Node suite runs them as they are.
 */
import { referencesWithin } from '../utils/panel-references.js';
import { linkPanels } from '../utils/portable-link.js';
import { quoted } from './dom.js';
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
/** One sentence for each filter and search that changes. `changed` is the server's answer: its words are AnnZarro's, with every value in quotes. */
function filterLines(changed, titleOf) {
    return changed.flatMap((one) => Object.entries(PART).filter(([part]) => one[part]).map(([part, word]) => {
        const [old, now] = one[part];
        const of = `${word} of ${quoted(titleOf(one.panel))}`;
        if (now === null) return `${of} taken away: ${old}.`;
        if (old === now) return `${of} changed: ${now}.`;
        return `${of}: ${now}.${old === null ? '' : ` Before: ${old}.`}`;
    }));
}

/**
 * What a change without a press did, as its notice tells it: `{filters, reach, losses, others}`, each a list of sentences.
 * @param {object} diff - utils/view-diff.js
 * @param {Array} changed - `filters` of the accept's answer
 */
export function changeTold(diff, changed, before, after, losses = []) {
    const [was, will] = [panelsOf(before), panelsThen(before, after)];
    const tables = new Set(changed.filter((one) => Object.keys(PART).some((part) => one[part])).map((one) => one.panel));
    const others = stirred(tables, before, after);
    const reach = [...others.map((id) => ({ id, title: titled(will.get(id)), closed: !!will.get(id).config._closed })),
        ...(tables.size || others.length ? reachOf(new Set([...tables, ...others]), before, after) : [])];
    return { filters: filterLines(changed, (id) => [will, was].map((all) => titled(all.get(id))).find((title) => title && title !== id) || id), losses,
        reach: reach.map((p) => `${quoted(p.title)}${p.closed ? ' (closed)' : ''}`), others: changeLines(diff, tables, new Set(reach.map((p) => p.id))) };
}

/** The sentences of {@link changeTold}: the filters first, then what they reach, then what could not be kept, then the rest. At most `most` of the filters, of what they reach and of the rest, with the count of what is left. */
export function toldLines({ filters, reach, losses, others }, most = Infinity) {
    const left = (list, words) => (list.length > most ? [words(list.length - most)] : []);
    const plural = (n, word) => `and ${n} more ${word}${n === 1 ? '' : 's'}`;
    return [...filters.slice(0, most), ...left(filters, (n) => plural(n, 'filter')),
        ...(reach.length ? [`Also changes: ${[reach.slice(0, most).join(', '), ...left(reach, (n) => plural(n, 'panel'))].join(' ')}`] : []),
        ...losses, ...others.slice(0, most), ...left(others, (n) => `and ${n} more`)];
}

/** The length of a value in the notice (chosen). */
const VALUE = 30;      // contract-value-ok: a character count, not limits.levelRenewS seconds

/** Every word of a line is AnnZarro's own or stands in quotes, as a title or a value can be an agent's: bare are numbers and the words a switch or an absent value has. */
const valueText = (label, value) => (/^-?\d+(\.\d+)?$/.test(value) || (label !== 'Title' && ['on', 'off', 'default', 'none'].includes(value)) ? value : quoted(value, VALUE));

function changeLine({ key, label, old, new: now }) {
    if (key === 'follows') return 'follows a panel that changes, so it may show other cells or genes';       // its label holds that panel's title
    return old === null && now === null ? label : `${label}: ${valueText(label, old)} → ${valueText(label, now)}`;
}

/**
 * What else a proposal changes, one line for each (`tables`, `reach`: the ids whose filter, or whose rows, are told already): first what leaves cells, genes or groups out, then the panels that close, then the
 * rest. A title and a value can be an agent's: quoted, one line, cut.
 */
// export-unused-ok: its lines are unit-tested on their own
export function changeLines({ view, panels }, tables = new Set(), reach = new Set()) {
    const told = (p, c) => (c.key === 'rows' && tables.has(p.id)) || (c.key === 'follows' && reach.has(p.id));
    const lines = panels.flatMap((p) => [
        ...(p.status === 'changed' || p.status === 'unchanged' ? [] : [[p.status === 'closed' ? 1 : 2, `${quoted(p.title)} ${p.status === 'closed' ? 'closed' : 'is new'}`]]), // enum-scan-ok: a panel of the comparison that closes, no status of a proposal
        ...p.changes.filter((c) => !told(p, c)).map((c) => [c.key === 'name' ? -1 : c.hides ? 0 : 2, `${quoted(p.title)}${p.closed ? ' (closed)' : ''}${['name', 'colour'].includes(c.key) ? ':' : ''} ${changeLine(c)}`])]);
    return [...lines, ...view.map((c) => [2, changeLine(c)])].sort(([a], [b]) => a - b).map(([, line]) => line);
}

/** The tiles a preview outlines: those the comparison calls New or Changed. */
export const outlineIds = (diff) => ((diff && diff.panels) || []).filter((p) => p.status === 'new' || (p.status === 'changed' && !p.closed)).map((p) => p.id);
