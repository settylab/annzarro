/**
 * The pure rules of a proposal the page applies (M3 contract 5.2, 6.2): the document is checked against the card's hash before it is parsed,
 * and which tiles a preview outlines. No DOM, no page state: the Node suite runs them as they are.
 */
import { referencesWithin } from '../utils/panel-references.js';
import { linkPanels } from '../utils/portable-link.js';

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

/**
 * The settings that choose rows: those of a table, of what its columns are computed from (a signature, a grouping, a gene table's score), and whether
 * a plot leaves out what its table filters out. Which panel is read is compared by id.
 */
// export-unused-ok: held to the panel schema by annzarro/tests/js/agents-proposals.test.mjs
export const ROW_SETTINGS = ['searchBuilderConfig', 'searchText', 'searchRegex', 'searchSmart', 'searchCaseInsensitive', 'columns', 'scoreOptions',
    'tableFilter', 'removeNonTableEntries', 'partitionings', 'separator', 'small', 'genes', 'down', 'down_weight', 'input', 'method', 'methods',
    'clip', 'seed', 'bins', 'controls', 'detect_above'];

/** The panel and every panel it reads, for its rows or for what it shows, id -> configuration. */
function readBy(id, { panels, uses }, found = new Map()) {
    if (found.has(id)) return found;
    found.set(id, panels.get(id).config);
    for (const source of uses.get(id)) readBy(source, { panels, uses }, found);
    return found;
}
// the server stores a proposal with its keys sorted, at every depth
const inOrder = (value) => (Array.isArray(value) ? value.map(inOrder) : value && typeof value === 'object'
    ? Object.fromEntries(Object.keys(value).sort().map((key) => [key, inOrder(value[key])])) : value);
const asText = (rows) => JSON.stringify([...rows].map(([id, config]) => [id, ROW_SETTINGS.map((key) => inOrder(config[key]))]));
const isFiltered = ({ searchText, searchBuilderConfig: filter }) => !!searchText || !!(filter && filter.criteria && filter.criteria.length);

/**
 * Whether opening `after` changes what chooses the rows of a panel under a table's filter or search, or takes that panel off the screen. Plain text
 * is compared, in one order of keys: to ask the user once too often does no harm. A closed panel that `after` does not name stays as it is.
 */
export function changesTableFilter(before, after) {
    const panelsOf = (plan) => new Map([...linkPanels(plan && plan.view), ...((plan && plan.closedPanels) || [])].map((p) => [p.id, p]));
    const withUses = (panels) => ({ panels, uses: referencesWithin([...panels.values()]).uses });
    const was = panelsOf(before);
    const will = new Map([...[...was].filter(([, p]) => p.config._closed), ...panelsOf(after)]);
    const [old, now] = [withUses(was), withUses(will)];
    return [...was.keys()].some((id) => {
        const rows = readBy(id, old);
        return [...rows.values()].some(isFiltered) && (!will.has(id) || asText(rows) !== asText(readBy(id, now)));
    });
}

/** The tiles a preview outlines: those the comparison calls New or Changed. */
export const outlineIds = (diff) => ((diff && diff.panels) || []).filter((p) => p.status === 'new' || p.status === 'changed').map((p) => p.id);
