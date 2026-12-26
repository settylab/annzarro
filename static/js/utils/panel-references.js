/**
 * What a panel's configuration refers to: the ids of other panels it names, and where.
 *
 * Every panel type declares its references ONCE (registerReferences), and that one declaration serves
 * everything that asks which panels a configuration names:
 *
 *   remapReferences   ids changed (a panel set added beside open panels): every reference follows
 *   dependsOn         the panels a panel is computed from: the edges of the dependency graph
 *                     (the table resolver finds a cycle in it, whatever kinds of panel are on it)
 *   usersOf           the panels that use a panel ("in use", "used by")
 *   keptInUse         the closed panels in use, which Clear closed panels keeps
 *   referencedFields  the top-level keys of a configuration that hold references, which a remap rewrote
 *
 * A reference is `{ id, via, get, set, remembered?, field? }`:
 *   id          the id it names now (`get()` when it was declared)
 *   via         how it is named, one of VIAS below
 *   get, set    read and write it in the configuration. A reference is used right after it was asked
 *               for: `set` may rewrite what belongs to it (a table column's filter conditions), as
 *               they were when it was declared, so ids that swap places land each in its own place.
 *   remembered  true for a setting the panel keeps only to restore it (an axis's earlier source): it
 *               follows a remap, but it is no use and no edge
 *   field       the top-level key (or keys) of the configuration that `set` writes
 *
 * The graph is mixed: a table, a signature, a grouping or a plot is a node alike, so a cycle through a
 * panel that is not a table is found as one through tables is. An edge is every reference the panel is
 * computed from: every one except `source`, a column the panel only shows (no filter condition reads it,
 * so nothing downstream of the panel depends on it), and except a remembered one. A reference to a panel
 * that does not exist is no edge.
 *
 * The page's panels are reached only through a host (setReferenceHost), so Node tests cover the graph
 * with fakes. The declarations of the six panel types that exist before 0.8.0 are at the end of this
 * module; a new panel type declares its own in its panel module.
 */
import { getColumnKey } from './column-key.js';
import { isScoreColumn } from './score-column.js';

/**
 * How a configuration names another panel:
 *   filter        its rows are filtered by it (`tableFilter`, a filter condition on its score column)
 *   source        a column it shows and does not filter on: a use, no edge
 *   partitioning  a factor's or a count plot input's source
 *   set           the source of a set
 *   section       a Cell-Gene Plot section's genes
 *   axis          a plot's axis, colour or hover entry; a Cell-Gene Plot's cell axis
 *   measure       a count plot's measure
 */
// export-unused-ok: the schema tests hold every `via` of a descriptor to it
export const VIAS = new Set(['filter', 'source', 'partitioning', 'set', 'section', 'axis', 'measure']);

/** panel type -> (config) => references */
const declarations = new Map();
/** Source types whose `key` is a panel's id, registered by their providers (later a grouping's groups). */
const panelSourceTypes = new Set();
/** A signature's or gene table's score is one already: score-column.js names its type. */
// export-unused-ok: the descriptor tests hold it to the providers that name panels
export const isPanelSourceType = (type) => panelSourceTypes.has(type) || isScoreColumn({ type });

let host = { panel: () => null, ids: () => [] };

/**
 * Declare the references of a panel type. Once per type: a second declaration is a mistake.
 * @param {string} panelType
 * @param {(config: Object) => Array<{id: string, via: string, get: Function, set: Function, remembered?: boolean}>} declare
 *   reads only the fields that hold references (a table's configuration has lazy views of its rows)
 *   and must not throw on a configuration from a hand-edited link
 */
export function registerReferences(panelType, declare) {  // export-unused-ok: G9a, X3a, C2a: declare their panel types' references
    if (typeof declare !== 'function') throw new Error(`The references of '${panelType}' must be a function`);
    if (declarations.has(panelType)) throw new Error(`The references of '${panelType}' are declared already`);
    declarations.set(panelType, declare);
}

/**
 * Declare a source type whose `key` holds a panel's id. A plot's axes, colour and hover entries and a
 * table's columns of that type then follow their panel, with no other change.
 * @param {string} type
 */
export function registerPanelSourceType(type) {  // export-unused-ok: G8a: registers cell-group, so its keys follow (CAT-9)
    panelSourceTypes.add(type);
}

/**
 * The references of a configuration.
 * @param {Object} config
 * @param {string} [panelType] - its type. Without one, or with one that declares nothing, every
 *   declaration is asked: a link may not say a configuration's type, and each declaration reads
 *   only its own fields
 * @returns {Array<{id: string, via: string, get: Function, set: Function, remembered?: boolean}>}
 */
export function referencesOf(config, panelType) {
    if (!config || typeof config !== 'object' || Array.isArray(config)) return [];
    const own = declarations.get(panelType);
    const asked = own ? [own] : [...declarations.values()];
    const out = [];
    for (const declare of asked) {
        for (const ref of declare(config) || []) {
            if (!VIAS.has(ref.via)) throw new Error(`Unknown reference kind '${ref.via}' (one of ${[...VIAS].join(', ')})`);
            if (typeof ref.id === 'string' && ref.id) out.push(ref);
        }
    }
    return out;
}

/**
 * Rewrite the references between panels after ids changed.
 * @param {Object[]} configs - rewritten in place
 * @param {Map<string,string>|Object} idMap - old id -> new id
 * @returns {Object[]} the same configs
 */
export function remapReferences(configs, idMap) {
    const map = idMap instanceof Map ? idMap : new Map(Object.entries(idMap || {}));
    if (!map.size) return configs;
    for (const config of configs || []) {
        // every reference is read before any is written, so ids that swap places do not chase each other
        const moves = referencesOf(config).map(ref => [ref, ref.get()]).filter(([, id]) => map.has(id));
        for (const [ref, id] of moves) ref.set(map.get(id));
    }
    return configs;
}

/**
 * The top-level keys of a configuration that hold its references, each once, in the order they are declared: what a
 * remap may have rewritten, and so what a panel that holds the configuration is given again.
 * @param {Object} config
 * @param {string} panelType
 * @returns {string[]}
 */
export function referencedFields(config, panelType) {
    const out = [];
    for (const ref of referencesOf(config, panelType)) {
        for (const field of [].concat(ref.field || [])) if (!out.includes(field)) out.push(field);
    }
    return out;
}

/**
 * What the panels of a saved set use and are used by, within the set alone (no page host): the opener's `dependsOn` and `usersOf`
 * read from saved configurations. A reference to a panel the set does not hold, to the panel itself, or a remembered one counts for
 * nothing; a configuration that cannot be read counts for nothing too.
 * @param {Array<{id: string, type: string, config: Object}>} panels
 * @returns {{uses: Map<string, string[]>, usedBy: Map<string, string[]>}} id -> ids, each once, in the order the set lists them
 */
export function referencesWithin(panels) {  // export-unused-ok: the saved-set preview (P1) reads the references of a set that is not open
    const ids = new Set(panels.map(p => p.id));
    const uses = new Map(panels.map(p => [p.id, []]));
    const usedBy = new Map(panels.map(p => [p.id, []]));
    for (const p of panels) {
        const refs = (() => { try { return referencesOf(p.config, p.type); } catch { return []; } })();
        for (const ref of refs) {
            if (ref.remembered || ref.id === p.id || !ids.has(ref.id)) continue;
            if (ref.via !== 'source' && !uses.get(p.id).includes(ref.id)) uses.get(p.id).push(ref.id);
            if (!usedBy.get(ref.id).includes(p.id)) usedBy.get(ref.id).push(p.id);
        }
    }
    return { uses, usedBy };
}

/**
 * Where the graph finds the page's panels.
 * @param {{panel: (id: string) => ({type: string, config: Object}|null), ids: () => string[]}} pageHost
 */
export function setReferenceHost(pageHost) {
    host = pageHost;
}

/** A panel's references, from the host. */
function referencesOfPanel(id) {
    const panel = host.panel(id);
    return panel ? referencesOf(panel.config, panel.type) : [];
}

/**
 * The panels `id` is computed from, each once, in the order its configuration names them.
 * @param {string} id
 * @returns {string[]}
 */
export function dependsOn(id) {
    const out = [];
    for (const ref of referencesOfPanel(id)) {
        if (ref.via === 'source' || ref.remembered || out.includes(ref.id) || !host.panel(ref.id)) continue;
        out.push(ref.id);
    }
    return out;
}

/**
 * The panels that use `id`: each once, in the host's order, never `id` itself. A remembered setting is
 * no use.
 * @param {string} id
 * @returns {Array<{panelId: string, kind: string}>} kind is the user's panel type
 */
export function usersOf(id) {  // export-unused-ok: G9a: a grouping deleted from the chooser with a count of its users (GRP-13)
    const out = [];
    for (const other of host.ids()) {
        if (other === id) continue;
        const panel = host.panel(other);
        if (!panel) continue;
        if (referencesOf(panel.config, panel.type).some(ref => ref.id === id && !ref.remembered)) {
            out.push({ panelId: other, kind: panel.type });
        }
    }
    return out;
}

/**
 * The panels that name `id`, and in which top-level fields of their configuration (what a delete may rewrite, which an Undo puts
 * back). Never `id` itself; a remembered setting is no reference.
 * @param {string} id
 * @returns {Array<{panelId: string, fields: string[]}>}
 */
export function referencesTo(id) {  // export-unused-ok: Undo of a delete puts back the references of the panels that named it (X1)
    const out = [];
    for (const other of host.ids()) {
        if (other === id) continue;
        const panel = host.panel(other);
        if (!panel) continue;
        const fields = [];
        for (const ref of referencesOf(panel.config, panel.type)) {
            if (ref.id !== id || ref.remembered) continue;
            for (const f of [].concat(ref.field || [])) if (!fields.includes(f)) fields.push(f);
        }
        if (fields.length) out.push({ panelId: other, fields });
    }
    return out;
}

/**
 * Whether naming `candidateId` as a reference of `panelId` would close a cycle (operator decision 15): true when the
 * candidate is the panel or is computed from it, at any distance, so a menu can show that option as unavailable
 * before the cycle state ever has to. The walk follows the edges the cycle state reads (`dependsOn`): a column a
 * table only shows is no edge, so it never makes an option unavailable. Ask it for a choice that would be an edge (a
 * factor's source, a filter, a plot's grouping), not for a column shown. One pass over the page's references, then
 * one walk of the panels computed from `panelId`.
 * @param {string} panelId - the panel whose menu is open
 * @param {string} candidateId - an option of that menu
 * @returns {boolean}
 */
export function wouldLoop(panelId, candidateId) {  // export-unused-ok: G9a: reference menus disable options that close a loop
    if (typeof panelId !== 'string' || typeof candidateId !== 'string' || !panelId || !candidateId) return false;
    if (panelId === candidateId) return !!host.panel(panelId);
    const computedFrom = new Map();          // id -> the panels computed from it
    for (const id of host.ids()) {
        for (const from of dependsOn(id)) {
            if (!computedFrom.has(from)) computedFrom.set(from, []);
            computedFrom.get(from).push(id);
        }
    }
    const seen = new Set([panelId]);
    const next = [panelId];
    while (next.length) {
        for (const user of computedFrom.get(next.pop()) || []) {
            if (user === candidateId) return true;
            if (!seen.has(user)) { seen.add(user); next.push(user); }
        }
    }
    return false;
}

/**
 * Why an option is unavailable when wouldLoop says so: "Uses Grouping 1, which depends on this table".
 * @param {string} candidateTitle - the option's panel
 * @param {string} panelNoun - what the panel whose menu is open is: 'table', 'grouping', 'plot'
 */
export function loopReason(candidateTitle, panelNoun) {  // export-unused-ok: G9a: the tooltip of an option that would close a loop
    return `Uses ${candidateTitle}, which depends on this ${panelNoun}`;
}

/**
 * The closed panels that Clear closed panels keeps: those that an open panel uses, and those that a kept
 * panel uses, and so on. Closed panels that only use each other are not kept.
 * @param {Iterable<string>} closedIds - the closed panels
 * @returns {Set<string>} the ones in use
 */
export function keptInUse(closedIds) {
    const closed = new Set(closedIds);
    const kept = new Set();
    const users = new Map([...closed].map(id => [id, usersOf(id)]));
    let grew = true;
    while (grew) {
        grew = false;
        for (const [id, list] of users) {
            if (kept.has(id) || !list.some(u => !closed.has(u.panelId) || kept.has(u.panelId))) continue;
            kept.add(id);
            grew = true;
        }
    }
    return kept;
}

// ---------------------------------------------------------------- the panel types before 0.8.0

const isObject = (x) => !!x && typeof x === 'object';
const isPanelSource = (s) => isObject(s) && isPanelSourceType(s.type) && typeof s.key === 'string';

/** The key of a source setting as a reference; the setting is the configuration's `field`. */
function sourceRef(source, via, field, remembered = false) {
    return { id: source.key, via, field, get: () => source.key, set: (v) => { source.key = v; }, ...(remembered ? { remembered } : {}) };
}

/** `tableFilter`: the table (or signature) whose rows filter the panel's. 'none' names nothing. */
function tableFilterRefs(config) {
    const id = config.tableFilter;
    if (typeof id !== 'string' || !id || id === 'none') return [];
    return [{ id, via: 'filter', field: 'tableFilter', get: () => config.tableFilter, set: (v) => { config.tableFilter = v; } }];
}

const AXES = ['x', 'y', 'z', 'color'];

/** A plot: its table filter, the sources of its axes, colour and hover, and what each axis remembers. */
function plotReferences(config) {
    const out = tableFilterRefs(config);
    for (const axis of AXES) if (isPanelSource(config[axis])) out.push(sourceRef(config[axis], 'axis', axis));
    if (Array.isArray(config.hoverInfo)) for (const h of config.hoverInfo) if (isPanelSource(h)) out.push(sourceRef(h, 'axis', 'hoverInfo'));
    for (const axis of AXES) {
        const history = isObject(config[axis]) && isObject(config[axis].history) ? config[axis].history : null;
        if (!history) continue;
        for (const [type, was] of Object.entries(history)) {
            if (isPanelSourceType(type) && isObject(was) && typeof was.key === 'string') out.push(sourceRef(was, 'axis', axis, true));
        }
    }
    return out;
}

/** The leaves of a filter: the conditions, each naming its column by data key (`origData`). */
function conditionsOf(searchBuilderConfig) {
    const out = [];
    const walk = (node) => {
        if (!isObject(node)) return;
        if (Array.isArray(node.criteria)) node.criteria.forEach(walk);
        else if (typeof node.origData === 'string') out.push(node);
    };
    walk(searchBuilderConfig);
    return out;
}

/**
 * A table: its table filter, and each column whose source is a panel. A column its filter has a condition
 * on is a filter; one it only shows is a source. A column's data key holds the panel's id, so the
 * conditions that name it follow it.
 */
function tableReferences(config) {
    const out = tableFilterRefs(config);
    if (!Array.isArray(config.columns)) return out;
    const conditions = conditionsOf(config.searchBuilderConfig);
    for (const column of config.columns.filter(isPanelSource)) {
        const key = getColumnKey(column);
        const naming = conditions.filter(node => node.origData === key);
        out.push({
            id: column.key, via: naming.length ? 'filter' : 'source',
            // the conditions that name the column live in the filter's configuration
            field: naming.length ? ['columns', 'searchBuilderConfig'] : 'columns',
            get: () => column.key,
            set: (v) => {
                column.key = v;
                const now = getColumnKey(column);
                for (const node of naming) node.origData = now;
            }
        });
    }
    return out;
}

registerReferences('cell-plot', plotReferences);
registerReferences('gene-plot', plotReferences);
registerReferences('cell-table', tableReferences);
registerReferences('gene-table', tableReferences);
// Gene Set Analysis reads the genes of the table or signature it names
registerReferences('gene-set', tableFilterRefs);
// a signature's genes are handpicked: it names no panel
registerReferences('gene-signature', () => []);
