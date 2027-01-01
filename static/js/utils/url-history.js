/**
 * Back and Forward as a cheap undo of the view. Pure (no DOM, no history),
 * so Node tests cover it; app/view-history.js does the pushing and app/history-apply.js the applying.
 *
 * The address bar already follows the view (app/view-history.js _syncUrlNow, after the
 * view has been quiet for a moment). Each settled change either starts a new
 * history entry (push) or rewrites the current one (replace):
 *
 * - A BURST is one entry: a slider drag, spinner clicks, typing, or an action
 *   that sets several things one after another. The first settled change of a
 *   burst pushes, the rest replace that entry. Two settled changes less than
 *   `mergeMs` apart belong to one burst, and so does a change that follows a
 *   sync forced by the maximum wait (the user is still dragging).
 * - The first view of a tab, and the first dataset opened from the welcome
 *   screen, replace: Back from the first configuration leaves the app, as
 *   before, not to an empty page of ours. When the user changed something
 *   before that first write (a link opened and an axis changed at once), the
 *   view the page opened with is that first entry and the change the second
 *   (`openingEntry`): Back shows the opening view, and Back again leaves.
 * - A different dataset pushes at once (Back returns to the previous dataset
 *   with the view it had).
 * - Pan and zoom are part of a panel's settings (viewport2D, viewport3D) but not of what makes an entry: a step that
 *   only moves a plot's view is drawn by a relayout (viewOf), never a rebuild of the panel.
 */

import { collectTileIds } from './deeplink.js';
import { removeLeaf } from './layout-tree.js';
import { storedCamera } from './scene-camera.js';
import { sameSubset } from './subset.js';

/** Settled changes closer than this are one action. */
export const MERGE_MS = 1200;
/** After Back or Forward, panels still settle (normalise their settings): that is no new action. */
export const LANDING_MS = 3000;
/** Changes of one control, or of one action settling, closer than this are one gesture. */
export const GESTURE_MS = 3000;

/**
 * Whether the next settled change starts a history entry.
 *
 * A change carries the key of the action that made it (main.js): one key per
 * control that takes repeated input (a slider, a number box, a text field) and
 * a new key for every discrete action (a click on a button, closing a panel,
 * the end of a split drag, a focused cell or gene). Changes with the same
 * key, less than `gestureMs` apart, are one gesture and share an entry; a
 * change with another key is another action and starts its own, however
 * soon it follows. A change with no key (nothing the user did) shares the
 * entry written less than `mergeMs` before.
 * @param {{mergeMs?: number, gestureMs?: number, landingMs?: number}} [options]
 * @returns {{decide: Function, seen: Function, written: Function, baseline: Function, landed: Function}}
 */
export function createHistoryPolicy({ mergeMs = MERGE_MS, gestureMs = GESTURE_MS, landingMs = LANDING_MS } = {}) {
    let seen = false;       // a first view was written
    let path = '';          // the dataset of the last written view
    let at = 0;             // when it was written
    let lastKey = null;     // the action that wrote it
    let landedAt = -Infinity; // when a history entry was last applied
    let continuing = false; // that write was forced by the maximum wait: the burst goes on

    return {
        /**
         * @param {{now: number, path: string, key?: *, acted?: boolean}} change
         *   path: the dataset of the new view ('' with none); key: the action
         *   that made it (null: none the user took); acted: the user acted
         *   since the last Back or Forward
         * @returns {'push'|'replace'}
         */
        decide({ now, path: next, key = null, acted = false }) {
            if (!seen) return 'replace';
            // panels settling after a Back or Forward are no new action
            if (now - landedAt < landingMs && !(acted && key !== null)) return 'replace';
            if (!path || !next) return 'replace';
            if (next !== path) return 'push';
            if (key !== null) {
                return key === lastKey && (continuing || now - at < gestureMs) ? 'replace' : 'push';
            }
            if (continuing) return 'replace';
            return now - at < mergeMs ? 'replace' : 'push';
        },
        /** Whether a first view was written (or the address already held one). */
        seen() { return seen; },
        /** The view was written (either way): remember when, by which action, and whether the burst goes on. */
        written({ now, path: next, key = null, capped = false }) {
            // the first write only puts the opening view in the address: no action of the user's to merge with
            at = seen ? now : -Infinity;
            seen = true;
            path = next || '';
            lastKey = key;
            continuing = !!capped;
        },
        /** The address already holds this view (nothing to write): it is the entry the next change starts from. */
        baseline({ path: next }) {
            if (seen) return;
            seen = true;
            path = next || '';
        },
        /** A history entry was applied (Back, Forward): the next change is a new action. */
        landed({ now, path: next }) {
            seen = true;
            path = next || '';
            at = -Infinity;
            lastKey = null;
            landedAt = now;
            continuing = false;
        }
    };
}

/**
 * The entry for the view the page opened with, when it is to be written before the first write of the view on screen:
 * `snap` ({path, json, raw?}, taken when the user first acted) when nothing was written yet and the view differs from it
 * (another dataset, or a change the panels did not make themselves); null otherwise.
 * @param {{written: boolean, snap: ?{path: string, json: string}, path: string, view: Object}} state
 */
export function openingEntry({ written, snap, path, view }) {
    if (written || !snap || !snap.json) return null;
    if (snap.path !== path) return snap;
    // the link as it was asked for (before the panels filled in their own settings): only another dataset is a difference
    if (snap.raw) return null;
    let recorded;
    try { recorded = JSON.parse(snap.json); } catch { return null; }
    if (snap.held) return holdsView(view, recorded) ? null : snap;      // a link that was not opened names less than the page writes
    return unrecordedChange(view, recorded) ? snap : null;
}

/**
 * The text a view is kept and compared by (the address sync's key): an empty zoom or camera (`viewport2D` / `viewport3D`
 * null) is written as no key at all, as the panels' own readers see it (viewOf): the draw sets that null by itself, and a view
 * that differs from the written one only by it is not a change to write. A 3D camera is written as
 * the plot stores it (storedCamera): an older view holds the one it opened with, one written by hand other digits or another order.
 * @param {Object} view - a view as SessionManager.captureView returns it
 * @returns {string}
 */
export function viewJson(view) {
  return JSON.stringify(view, (key, value) => {
    if (key !== 'viewport2D' && key !== 'viewport3D') return value;
    return (value && key === 'viewport3D' ? storedCamera(value) : value) ?? undefined;
  });
}

/** The settings whose value is the page's own while their switch is on. */
const FOLLOWS = { pointSize: 'autoPointSize', pointOpacity: 'autoPointOpacity' };

/**
 * The keys of a panel's settings whose value is the page's own now: the switch they follow is there and on. A type that keeps a key of
 * that name without a switch (a Cell Count Plot's point size) holds the user's choice in it.
 */
const pagesOwn = (config) => Object.entries(FOLLOWS).filter(([, on]) => on in config && config[on] !== false).map(([k]) => k);

/**
 * The key of a view (`path\nviewJson`) without what the page fills in itself, which is no step of the user's: the store record, whose
 * fingerprint arrives late, a value that follows its switch (a point size worked out again once a plot has settled), and `controlsVisible`
 * true, which a panel built again writes where it had no key: controls are shown then as well.
 */
function withoutFilledIn(key) {
  const settings = (config) => {
    if (!config || typeof config !== 'object') return config;
    const own = pagesOwn(config);
    return Object.fromEntries(Object.entries(config).filter(([k, value]) => !own.includes(k) && !(k === 'controlsVisible' && value === true)));
  };
  const [path, json] = key.split('\n');
  if (!json) return `${path}\n`;
  const view = JSON.parse(json);
  const configs = view.layout && view.layout.panelConfigs;
  if (configs) view.layout.panelConfigs = Object.fromEntries(Object.entries(configs).map(([id, config]) => [id, settings(config)]));
  return `${path}\n${JSON.stringify({ ...view, store: undefined })}`;
}

/** Whether two keys of a view differ only in what the page fills in itself. */
export const sameButFilledIn = (a, b) => withoutFilledIn(a) === withoutFilledIn(b);

/** JSON with the keys of every object sorted: equal values give equal text. */
export function stableStringify(value) {
    return JSON.stringify(value, (key, v) => {
        if (v && typeof v === 'object' && !Array.isArray(v)) {
            const sorted = {};
            for (const k of Object.keys(v).sort()) sorted[k] = v[k];
            return sorted;
        }
        return v;
    });
}

/**
 * A panel's settings as a step compares them: a point size or opacity that follows the plot
 * area (auto) is derived from the panel's size, not chosen, so it is not a difference.
 */
export function comparable(config) {
    if (!config || typeof config !== 'object') return config || null;
    const out = { ...config };
    // where the plot is zoomed or turned is its own kind of change (viewOf): drawn by a relayout
    delete out.viewport2D;
    delete out.viewport3D;
    if (out.autoPointSize) delete out.pointSize;             // without the switch the size is the user's (Cell Count Plot)
    if (out.autoPointOpacity) delete out.pointOpacity;
    // what an axis remembers of its earlier picks (history) is the control's memory, not a view: it is filled in as the
    // panel is used, after the address was written, and must not make an unchanged view look changed (Back would be taken for a revert)
    for (const axis of ['x', 'y', 'z', 'color']) {
        if (out[axis] && typeof out[axis] === 'object' && out[axis].history) {
            out[axis] = { ...out[axis] };
            delete out[axis].history;
        }
    }
    return out;
}

/**
 * The zoom or camera of a panel's saved settings, as a step compares it: ranges and camera only
 * (the fields they were made on are the panel's settings). Null when the plot is fitted, or its camera is the one it opened with.
 */
export function viewOf(config) {
  if (!config || typeof config !== 'object') return null;
  if (config.z) {
    const camera = storedCamera(config.viewport3D);
    return camera ? { camera } : null;
  }
  const v = config.viewport2D;
  return v && (v.xrange || v.yrange) ? { x: v.xrange || null, y: v.yrange || null } : null;
}

/** Whether two panel settings put the plot at different zooms or camera positions. */
export function viewDiffers(a, b) {
  return stableStringify(viewOf(a)) !== stableStringify(viewOf(b));
}

/**
 * What a move to another view changes, from two views in the form
 * SessionManager.captureView returns. Decides how much the app redraws:
 *
 * - `reload`: the dataset or the cells shown differ: open the view as a link does
 * - `layout`: the arrangement of the panels differs (a panel opened or closed,
 *   a split moved): the layout is rebuilt around the panels that are kept (`keep`:
 *   same settings, not redrawn)
 * - otherwise only `panels` (ids whose settings differ) are rebuilt in place,
 *   `controls` (ids whose control bar shows or hides) are toggled, and
 *   `constants` (focused gene, cell, species) are set; the rest is untouched
 *
 * @param {Object} from - the view on screen
 * @param {Object} to - the view of the history entry
 * @param {{samePath: boolean, sameSubset: boolean}} context
 */
export function diffViews(from, to, { samePath, sameSubset }) {
    if (!samePath || !sameSubset) return { kind: 'reload' };
    const a = (from && from.layout) || {};
    const b = (to && to.layout) || {};
    if (!to || !to.layout) return { kind: 'reload' };
    if (stableStringify(a.hierarchy || []) !== stableStringify(b.hierarchy || [])) {
        // the panels in both views with the same settings are kept as they are drawn
        const before = new Set(collectTileIds(a.hierarchy || []));
        const keep = collectTileIds(b.hierarchy || []).filter(id => before.has(id)
            && stableStringify(comparable((a.panelConfigs || {})[id])) === stableStringify(comparable((b.panelConfigs || {})[id])));
        return { kind: 'layout', keep };
    }
    const panels = [];
    const views = [];
    const controls = [];
    const ids = new Set(collectTileIds(b.hierarchy || []));
    for (const id of ids) {
        const was = (a.panelConfigs || {})[id];
        const now = (b.panelConfigs || {})[id];
        if (stableStringify(comparable(was)) !== stableStringify(comparable(now))) panels.push(id);
        else if (viewDiffers(was, now)) views.push(id);
        const shown = (b.controlState || {})[id];
        if (shown !== undefined && shown !== (a.controlState || {})[id]) controls.push(id);
    }
    return { kind: 'panels', panels, views, controls };
}

/** A layout node without the sizes a drag changes (a pane's share, a row's height) or a control bar. */
function withoutSizes(node) {
    if (!node || typeof node !== 'object') return node;
    const out = { ...node };
    delete out.height;
    delete out.controlsVisible;
    if (out.panes) out.panes = out.panes.map(() => ({}));
    if (out.children) out.children = out.children.map(withoutSizes);
    return out;
}

/** The nodes without the bottom chooser, which every layout has and no step changes. */
export function arrangement(hierarchy) {
    return (hierarchy || []).filter(n => n && n.type !== 'selector').map(withoutSizes);
}

/** The arrangement without the tile `id`, as closing it makes it: the siblings take its room, a stack left alone is rows. */
export function withoutTile(nodes, id) {
    return arrangement(removeLeaf(nodes, id) || nodes);
}

/** The list holding the tile `id` and where: {list, index, direction} (the row list is a stack), or null. */
function parentOf(nodes, id, direction = 'vertical') {
    for (let i = 0; i < nodes.length; i++) {
        const node = nodes[i];
        if (node.type === 'tile' && node.id === id) return { list: nodes, index: i, direction };
        const inner = node.type === 'split' ? parentOf(node.children || [], id, node.direction || 'horizontal') : null;
        if (inner) return inner;
    }
    return null;
}

/** The move that opens `id` in `next` from `cur` (arrangements), or null. */
function openOf(cur, next, id) {
    if (stableStringify(withoutTile(next, id)) !== stableStringify(cur)) return null;
    const last = next[next.length - 1];
    if (last && last.type === 'tile' && last.id === id) return { op: 'open', id, where: 'row' };
    // beside the panel before it in its row, stack or row list: that panel is split
    const at = parentOf(next, id);
    const before = at && at.index > 0 ? at.list[at.index - 1] : null;
    return before && before.type === 'tile' ? { op: 'open', id, where: 'pane', sibling: before.id, direction: at.direction } : null;
}

/**
 * The one move a layout step is, when it is a single change the app already animates: `close` (one
 * panel closed, its sibling takes the room), `open` (one panel made in a new row, or in a pane split
 * off beside a panel) or `resize` (only pane shares and row heights differ). Null for anything else
 * (several panels, a panel moved, any other change of the hierarchy): that step is built at once.
 *
 * @param {Object} from - the view on screen
 * @param {Object} to - the view of the history entry
 * @returns {{op: 'close'|'resize', id?: string}|Object|null}
 */
export function layoutStep(from, to) {
    const a = from && from.layout && from.layout.hierarchy;
    const b = to && to.layout && to.layout.hierarchy;
    if (!a || !b) return null;
    const before = new Set(collectTileIds(a));
    const after = new Set(collectTileIds(b));
    const removed = [...before].filter(id => !after.has(id));
    const added = [...after].filter(id => !before.has(id));
    const current = arrangement(a);
    const target = arrangement(b);
    if (!removed.length && !added.length) {
        return stableStringify(current) === stableStringify(target) ? { op: 'resize' } : null;
    }
    if (removed.length === 1 && !added.length) {
        return stableStringify(withoutTile(current, removed[0])) === stableStringify(target)
            ? { op: 'close', id: removed[0] } : null;
    }
    if (added.length === 1 && !removed.length) return openOf(current, target, added[0]);
    return null;
}

/** The pane shares of a hierarchy, in the order of its splits. */
function sharesOf(nodes) {
    const out = [];
    const walk = (node) => {
        if (node && node.type === 'split') {
            out.push(...(node.panes || []).map(p => (p && p.percentage) || 50));
            (node.children || []).forEach(walk);
        }
    };
    (nodes || []).forEach(walk);
    return out;
}

/** The heights of the rows and tiles of a hierarchy, in order; null where a node has none of its own. */
function heightsOf(nodes) {
    return (nodes || []).filter(n => n && n.type !== 'selector')
        .flatMap(n => [Number.isFinite(n.height) ? n.height : null, ...heightsOf(n.children)]);
}

/**
 * Whether the view on screen is the view of a history entry: the same panels
 * in the same arrangement with the same control bars and (within a
 * few percent) split shares. (A panel's own settings are not compared: a panel
 * built from the entry's settings fills in defaults of its own.) After a step this must hold, whatever the way
 * there; if it does not, the entry's layout is built at once.
 *
 * @param {Object} live - the view on screen
 * @param {Object} target - the view of the history entry
 */
export function viewsMatch(live, target) {
    return viewMismatch(live, target) === null;
}

/** What differs between the view on screen and a history entry's view, as a short text; null when nothing does. */
export function viewMismatch(live, target) {
    const a = (live && live.layout) || {};
    const b = (target && target.layout) || {};
    if (stableStringify(arrangement(a.hierarchy)) !== stableStringify(arrangement(b.hierarchy))) return 'arrangement';
    for (const id of collectTileIds(b.hierarchy || [])) {
        const shown = (b.controlState || {})[id];
        if (shown !== undefined && shown !== (a.controlState || {})[id]) return `controls of ${id}`;
    }
    const x = sharesOf(a.hierarchy);
    const y = sharesOf(b.hierarchy);
    return x.length === y.length && x.every((v, i) => Math.abs(v - y[i]) <= 3) ? null : `shares ${x} vs ${y}`;
}

/**
 * Whether the view on screen holds a change the recorded view (the entry's) does not: other panels or
 * arrangement, other control bars or shares, other settings of a panel, another focused gene or cell.
 * Derived values (a point size that follows the plot area) are not changes.
 */
export function unrecordedChange(live, recorded) {
    if (viewMismatch(live, recorded) !== null) return true;
    // a height the user dragged; a view kept without heights (an older link) says nothing about them
    const heights = heightsOf(recorded && recorded.layout && recorded.layout.hierarchy);
    if (heightsOf(live && live.layout && live.layout.hierarchy).some((h, i) => h !== null && Number.isFinite(heights[i]) && Math.abs(h - heights[i]) > 2)) return true;
    const diff = diffViews(live, recorded, { samePath: true, sameSubset: true });
    // a layout diff here is only shares within the tolerance; settings are compared through the panels left over
    if (diff.kind === 'panels' && diff.views.length) return true;
    const was = (live.layout && live.layout.panelConfigs) || {};
    const now = (recorded && recorded.layout && recorded.layout.panelConfigs) || {};
    for (const id of collectTileIds((live.layout && live.layout.hierarchy) || [])) {
        if (now[id] && viewDiffers(was[id], now[id])) return true;
    }
    const settings = diff.kind === 'panels' ? diff.panels
        : collectTileIds((live.layout && live.layout.hierarchy) || []).filter(id => !(diff.keep || []).includes(id));
    if (settings.length) return true;
    const a = (live && live.constants) || {};
    const b = (recorded && recorded.constants) || {};
    return (a.focusedGene || '') !== (b.focusedGene || '') || (a.focusedCell || '') !== (b.focusedCell || '');
}

/** The data types of a panel's axes whose column follows the focused gene and the focused cell, unless it is locked. The same rule as headless/sources.py. */
const followers = (id) => (id.startsWith('cell-plot') ? ['layer', 'obsp'] : id.startsWith('gene-plot') ? ['varp', 'layer'] : []);

/**
 * An axis without what the page writes into it by itself: its title, its memory of earlier picks, the column that follows the focus, a switch that is off, and
 * a column or a layer that `held`, the axis of the entry, leaves open.
 */
function chosenAxis(id, axis, held) {
    if (!axis || typeof axis !== 'object') return axis;
    const own = ['label', 'labelFull', 'history', ...(!axis.locked && followers(id).includes(axis.type) ? ['column'] : []), ...['column', 'layer'].filter((key) => (held?.[key] ?? '') === '')];
    return Object.fromEntries(Object.entries(axis).filter(([key, value]) => !own.includes(key) && value !== null && value !== false && value !== '').map(([key, value]) => [key, key === 'column' ? String(value) : value]));
}

/** The settings a plot takes from the dataset or from its place on the page where its view names none. */
const FILLED = ['x', 'y', 'z', 'color', 'equalAspect', 'controlsVisible'];

/**
 * Whether the screen shows the view of an entry with a change of the user's in it. What the entry does not name counts only where the panel opened with
 * a value for it (a zoom has none) and has another now, and what the page may have filled in counts for none: in doubt nothing was changed, and Redo stays. A screen that does not have the
 * entry's panels is another view.
 * @param {function(string): ?Object} openedWith - the settings a panel had as it was made, by its id
 */
export function changedOver(live, entry, openedWith) {
    if (!live || !entry || !entry.layout || viewMismatch(live, entry) !== null) return false;
    // a colour of null says no more than none (null for `z` says that the plot is flat)
    const named = Object.fromEntries(Object.entries(entry.layout.panelConfigs || {}).map(([id, config]) => [id, Object.fromEntries(Object.entries(config || {}).filter(([key, value]) => value !== null || key === 'z'))]));
    const focus = entry.constants || {};
    const settings = (id, config) => {
        const was = openedWith(id) || {}, own = named[id] || {}, filled = [...FILLED, ...pagesOwn(config || {})];
        const counts = (key) => key in own || !(filled.includes(key) || (was[key] === undefined && !key.startsWith('viewport')) || stableStringify(was[key] ?? null) === stableStringify(config[key] ?? null));
        return Object.fromEntries(Object.entries(config || {}).filter(([key]) => counts(key)));
    };
    const ids = collectTileIds(live.layout.hierarchy || []), configs = live.layout.panelConfigs || {};
    const panels = (of) => Object.fromEntries(ids.map((id) => [id, Object.fromEntries(Object.entries(of(id)).map(([key, value]) => [key, ['x', 'y', 'z', 'color'].includes(key) ? chosenAxis(id, value, named[id]?.[key]) : value]))]));
    const view = { ...live, constants: Object.fromEntries(Object.entries(live.constants || {}).filter(([key]) => focus[key])),
        layout: { ...live.layout, panelConfigs: panels((id) => settings(id, configs[id])) } };
    const recorded = { ...entry, layout: { ...entry.layout, panelConfigs: panels((id) => named[id] || {}) } };
    return unrecordedChange(view, recorded) || ('subset' in entry && !sameSubset(live.subset ?? null, entry.subset ?? null))
        || stableStringify(live.sessionStyles || {}) !== stableStringify(entry.sessionStyles || {});
}


/**
 * Whether the view `kept` holds all that the view of a link on the same dataset names: its cells, its panels as they are arranged, their settings, zoom and
 * focus. A link names less than a page writes (it fills in the rest), so what only `kept` has is no difference.
 */
export function holdsView(kept, link) {
    if (!kept || !link || !sameSubset(kept.subset ?? null, link.subset ?? null) || viewMismatch(kept, link) !== null) return false;
    const within = (part, whole) => Object.entries(part || {}).every(([k, v]) => stableStringify(v ?? null) === stableStringify((whole || {})[k] ?? null));
    const has = (kept.layout || {}).panelConfigs || {}, named = (link.layout || {}).panelConfigs || {};
    return within(link.constants, kept.constants) && collectTileIds((link.layout || {}).hierarchy || []).every(id => within(comparable(named[id]), comparable(has[id]))
        && (!viewOf(named[id]) || !viewDiffers(has[id], named[id])));
}

/**
 * A link that names no focused gene (or cell) focuses the first one that a plot's unlocked column names, so that the plot draws what the
 * link says and not the page's own first gene. Panel sets are not links: they follow the focus.
 * @param {Object|null} view
 * @returns {Object|null}
 */
export function focusFromLink(view) {
    const constants = { ...view?.constants };
    for (const [id, config] of Object.entries(view?.layout?.panelConfigs || {})) {
        const [gene, cell] = followers(id);
        for (const spec of gene ? [config?.x, config?.y, config?.z, config?.color] : []) {
            if (!spec?.column || spec.locked) continue;
            if (spec.type === gene) constants.focusedGene ||= spec.column;
            if (spec.type === cell) constants.focusedCell ||= spec.column;
        }
    }
    return view && { ...view, constants };
}
