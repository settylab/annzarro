/**
 * Closed panels come back with the view that listed them. Pure, so Node tests
 * cover it; PanelManager.restoreClosedPanels and main.js do the registering.
 *
 * A link, a panel set and a history entry all carry `layout.panelConfigs`: the
 * configuration of every panel the session had, open or closed. The ones with
 * no tile in `layout.hierarchy` were closed. They are CONFIGURATION ONLY: a
 * table's columns, filter conditions, search text and search toggles. Never
 * the rows it passed and never a computed value (the derived keys are dropped
 * here as well, in case an older file carries them). A restored closed table
 * therefore knows nothing of its rows until it is opened.
 *
 * Restoring happens BEFORE the open panels are built, so a plot whose
 * `tableFilter` names a closed table finds it registered.
 */
import { collectTileIds, panelTypeFromTileId, DERIVED_CONFIG_KEYS } from './deeplink.js';
import { DatasetState } from './dataset-state.js';
import { hw } from './host-words.js';

/** Keys of a saved config that are about the page, not the panel. */
const NOT_CONFIGURATION = ['_closed', 'active'];

/** A config without its derived and page-state keys, with its id. */
function cleanConfig(id, config) {
    const out = {};
    for (const key of Object.keys(config || {})) {
        if (DERIVED_CONFIG_KEYS.includes(key) || NOT_CONFIGURATION.includes(key)) continue;
        out[key] = config[key];
    }
    out.id = id;
    return out;
}

/**
 * The closed panels that cannot be built here (their type switched off or unknown to this version): configuration only,
 * kept so that saving the view again writes them back as they came. They are no panels: nothing lists or draws them.
 * They are those of the view shown: an arriving view and a step of the history start anew, another dataset empties them,
 * Add to current panels adds, Clear closed panels drops.
 *
 * Beside them, the ids its panels filter by that the view holds no panel for (`miss`): `has` knows them, there is no
 * configuration to get and none to write back, the panel naming one carries it.
 */
export function createCarried() {
    const kept = new Map();
    const missing = new Set();
    let dataset = null;      // the open one, as DatasetState last said
    return {
        /** Empty, for the panels of the view that arrives. */
        anew() {
            kept.clear();
            missing.clear();
            return this;
        },
        /** The dataset state changed: another dataset, or none for the view, is not theirs. The same one again is. */
        follow({ status, path }) {
            if (status === 'nodata') { kept.clear(); missing.clear(); dataset = null; }
            if (status !== 'open') return;
            if (dataset !== null && dataset !== path) { kept.clear(); missing.clear(); }
            dataset = path;
        },
        /** @param {Array<{id: string, config: Object}>} entries */
        keep(entries) {
            for (const { id, config } of entries) if (id && config) kept.set(id, JSON.parse(JSON.stringify(config)));
        },
        ids: () => [...kept.keys()],
        has: (id) => kept.has(id) || missing.has(id),
        miss: (id) => missing.add(id),
        get: (id) => kept.get(id),
        /** Clear closed panels: drop all but `spare`. @returns {() => void} its Undo */
        drop(spare) {
            const gone = [...kept].filter(([id]) => !spare.has(id));
            for (const [id] of gone) kept.delete(id);
            return () => { for (const [id, config] of gone) kept.set(id, config); };
        },
        /** Add them to a saved layout's `panelConfigs`; an id a panel of the page holds is that panel's from then on. */
        into(panelConfigs) {
            for (const [id, config] of kept) {
                if (Object.hasOwn(panelConfigs, id)) kept.delete(id);
                else panelConfigs[id] = JSON.parse(JSON.stringify(config));
            }
            return panelConfigs;
        }
    };
}

/** The page's own. */
export const carried = createCarried();

const sourcesSeen = new WeakMap();      // a panel's settings -> the source that was there

/**
 * The sources a panel may choose: `real`, and a stand-in for the one its settings name that was never among them (its type
 * cannot be built here, or the view came without it), so that it stays the choice until the user makes another. One that
 * was there and is removed gets none.
 * @param {Array<{getId: () => string}>} real
 * @param {{tableFilter: ?string}} settings
 */
export function withStandIn(real, settings) {
    const id = settings.tableFilter;
    if (real.some((table) => table.getId() === id)) sourcesSeen.set(settings, id);
    if (!id || id === 'none' || sourcesSeen.get(settings) === id) return real;
    const off = carried.get(id);
    const title = off ? off.title || id : `Not in this view (${id})`;
    const why = off ? `'${title}' is a type of table that is switched off or not available${hw.offSuffix}.` : 'The source of this analysis is not in this view.';
    return [...real, { getId: () => id, getTitle: () => title, selectionIsLive: true, why }];
}
DatasetState.subscribe((state) => carried.follow(state));

/**
 * The closed panels of a view: the panels of `layout.panelConfigs` that have
 * no tile (all of `closedOnly.panelConfigs`, where every panel was closed), in the order the file lists them.
 * @param {Object|null} view - a normalised view (utils/deeplink.js)
 * @param {(type: string) => boolean} canRestore - a registered, enabled type
 * @param {{keep: Function}} [carry] - takes the configuration of each skipped panel (createCarried)
 * @returns {{closed: Array<{id: string, type: string, config: Object}>,
 *            skipped: Array<{id: string, type: string, reason: string}>}}
 */
export function closedPanelsOfView(view, canRestore = () => true, carry = null) {
    const closed = [];
    const skipped = [];
    const layout = view && (view.layout || view.closedOnly);
    const all = layout && layout.panelConfigs && typeof layout.panelConfigs === 'object' ? layout.panelConfigs : {};
    const open = new Set(layout ? collectTileIds(layout.hierarchy) : []);
    for (const [id, config] of Object.entries(all)) {
        if (open.has(id) || !config || typeof config !== 'object') continue;
        const type = panelTypeFromTileId(id);
        if (!type || !canRestore(type)) {
            skipped.push({ id, type, reason: type ? 'unavailable type' : 'no type' });
            carry?.keep([{ id, config }]);
            continue;
        }
        closed.push({ id, type, config: cleanConfig(id, config) });
    }
    for (const config of Object.values(all)) {
        const source = config && config.tableFilter;
        if (source && source !== 'none' && !Object.hasOwn(all, source)) carry?.miss?.(source);
    }
    return { closed, skipped };
}

/**
 * Add the closed panels a caller lists beside those the view carries (a legacy
 * panel set keeps its closed panels apart from its layout). An id already
 * planned keeps its first config.
 * @param {Array<{id: string, type: string, config: Object}>} planned
 * @param {Array<{id: string, type: string, config: Object}>} extra
 * @param {(type: string) => boolean} canRestore
 * @param {{keep: Function}} [carry] - takes each listed panel that cannot be restored
 */
export function mergeClosedPlans(planned, extra, canRestore = () => true, carry = null) {
    const seen = new Set(planned.map(p => p.id));
    const out = [...planned];
    for (const p of extra || []) {
        if (!p || !p.type || !canRestore(p.type)) {
            if (p) carry?.keep([p]);
            continue;
        }
        const id = p.id || (p.config && p.config.id);
        if (id && seen.has(id)) continue;
        if (id) seen.add(id);
        out.push({ id, type: p.type, config: id ? cleanConfig(id, p.config) : { ...(p.config || {}) } });
    }
    return out;
}

/** JSON with the keys of every object sorted: equal values give equal text. */
function norm(v) {
    return JSON.stringify(v, (key, value) => {
        if (value && typeof value === 'object' && !Array.isArray(value)) {
            const sorted = {};
            for (const k of Object.keys(value).sort()) sorted[k] = value[k];
            return sorted;
        }
        return value;
    });
}

/**
 * Whether the panel on the page holds what the entry says: every key the entry
 * lists is equal. Keys only the page has are defaults a panel fills in.
 */
function holds(pageConfig, entryConfig) {
    const page = cleanConfig(entryConfig.id, pageConfig);
    return Object.keys(entryConfig).every(key => norm(page[key]) === norm(entryConfig[key]));
}

/**
 * What Back and Forward do about closed panels: from the closed panels the
 * entry lists and the panels the page holds, which to register and which to
 * replace. A panel the page holds but the entry does not list is left alone
 * (closed panels are never thrown away by a step), and a panel that is OPEN on
 * the page is left to the layout step.
 * @param {Array<{id: string, type: string, config: Object}>} target - from closedPanelsOfView
 * @param {Map<string, {open: boolean, config: Object}>} live - the page's panels by id
 * @returns {{add: Array, replace: Array}} the entries of `target` to act on
 */
export function reconcileClosed(target, live) {
    const add = [];
    const replace = [];
    for (const entry of target) {
        const have = live.get(entry.id);
        if (!have) add.push(entry);
        else if (!have.open && !holds(have.config, entry.config)) replace.push(entry);
    }
    return { add, replace };
}
