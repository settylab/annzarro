/**
 * Names the step between two views of the history, for Undo and Redo to say what they take back or bring back
 * ("Undo: close Cell Plot 2"). Pure: it reads two views as SessionManager.captureView returns them and says what differs,
 * the first rule that matches winning. A label is an imperative phrase in US spelling, no full stop, at most 60 characters.
 * The names a panel's own Undo uses (panels/plot-utilities/plot-undo.js) are not shared: utils/ may not import panels/.
 */
import { collectTileIds } from './deeplink.js';
import { arrangement, comparable, diffViews, stableStringify, withoutTile } from './url-history.js';

const MAX_LABEL = 60;
const MAX_TITLE = 28;

/** What a panel setting is called, by the key of the saved config. Keys that share a noun are one change. */
const NOUNS = Object.freeze({
    x: 'x axis', y: 'y axis', z: '3D', color: 'color', colorScale: 'color map', colorReversed: 'color map', colorMin: 'color range',
    colorMax: 'color range', lockColorRange: 'color range', logColor: 'color scale', categoryPalette: 'palette', hideNan: 'missing values',
    pointSize: 'point size', autoPointSize: 'point size', pointOpacity: 'opacity', autoPointOpacity: 'opacity', equalAspect: 'aspect',
    fontSize: 'text size', tableFilter: 'table filter', subsettedCells: 'cells shown', hoverInfo: 'hover', title: 'title', drawMode: 'drawing mode',
    columns: 'columns', searchBuilderConfig: 'filter', searchText: 'search', searchRegex: 'search', searchSmart: 'search',
    searchCaseInsensitive: 'search', pageLength: 'rows per page', order: 'sort', sort: 'sort', methods: 'methods', scoreOptions: 'score methods'
});

/** `text` cut to `max` characters with an ellipsis. */
function cut(text, max) {
    const s = String(text);
    return s.length > max ? s.slice(0, max - 1) + '…' : s;
}

/** The title of panel `id` as a view names it, from the first side that has the panel. */
function titleOf(id, ...views) {
    for (const view of views) {
        const config = view && view.layout && view.layout.panelConfigs && view.layout.panelConfigs[id];
        if (config) return cut(config.title || id, MAX_TITLE);
    }
    return cut(id, MAX_TITLE);
}

/** The keys of two panel configs whose values differ, set aside what a step does not count (zoom, an axis's memory). */
function differingKeys(was, now) {
    const a = comparable(was) || {};
    const b = comparable(now) || {};
    return [...new Set([...Object.keys(a), ...Object.keys(b)])].filter(k => stableStringify(a[k]) !== stableStringify(b[k]));
}

/** The tile ids of a view, in order. */
const tilesOf = (view) => collectTileIds((view && view.layout && view.layout.hierarchy) || []);

/**
 * @param {Object|null} before - the view the entry before holds (captureView form)
 * @param {Object} after - the view this entry holds
 * @param {{pathBefore?: string, pathAfter?: string}} [paths] - dataset labels
 * @returns {string} an imperative phrase, US spelling, no full stop, at most 60 characters
 */
// export-unused-ok: the rules of the name, read directly by the Node tests; describeFrom is the caller's way in
export function describeStep(before, after, { pathBefore = '', pathAfter = '' } = {}) {
    if (!before || !after) return 'change the view';
    if (pathBefore !== pathAfter) return cut(`open ${pathAfter || 'no dataset'}`, MAX_LABEL);
    if (stableStringify(before.subset) !== stableStringify(after.subset)) return 'change the cells shown';
    const was = tilesOf(before);
    const now = tilesOf(after);
    if (!now.length && was.length) return 'close all panels';
    const gone = was.filter(id => !now.includes(id));
    const fresh = now.filter(id => !was.includes(id));
    if (gone.length) return gone.length === 1 ? `close ${titleOf(gone[0], before)}` : `close ${gone.length} panels`;
    if (fresh.length) return fresh.length === 1 ? `open ${titleOf(fresh[0], after)}` : `open ${fresh.length} panels`;
    const wasTree = (before.layout && before.layout.hierarchy) || [];
    const nowTree = (after.layout && after.layout.hierarchy) || [];
    const wasShape = arrangement(wasTree);
    const nowShape = arrangement(nowTree);
    if (stableStringify(wasShape) !== stableStringify(nowShape)) {
        const mover = now.filter(id => stableStringify(withoutTile(wasShape, id)) === stableStringify(withoutTile(nowShape, id)));
        return mover.length === 1 ? `move ${titleOf(mover[0], after)}` : 'rearrange panels';
    }
    // the same panels in the same arrangement: what differs is sizes, a panel's settings, its zoom or its control bar
    const settled = diffViews({ ...before, layout: { ...before.layout, hierarchy: nowTree } }, after, { samePath: true, sameSubset: true });
    const panels = settled.panels || [];
    const views = settled.views || [];
    const controls = settled.controls || [];
    if (!panels.length && !views.length && !controls.length && stableStringify(wasTree) !== stableStringify(nowTree)) return 'resize panels';
    if (panels.length === 1) {
        const id = panels[0];
        const keys = differingKeys(before.layout.panelConfigs[id], after.layout.panelConfigs[id]);
        const nouns = new Set(keys.map(k => NOUNS[k]));
        return nouns.size === 1 && !nouns.has(undefined) ? `change ${titleOf(id, after)}: ${[...nouns][0]}` : `change ${titleOf(id, after)}`;
    }
    if (panels.length > 1) return `change ${panels.length} panels`;
    if (views.length) return `zoom ${titleOf(views[0], after)}`;
    if (controls.length) {
        const id = controls[0];
        return `${after.layout.controlState[id] ? 'show' : 'hide'} controls of ${titleOf(id, after)}`;
    }
    const a = before.constants || {};
    const b = after.constants || {};
    if ((a.focusedGene || '') !== (b.focusedGene || '')) return b.focusedGene ? cut(`focus gene ${b.focusedGene}`, MAX_LABEL) : 'clear the focused gene';
    if ((a.focusedCell || '') !== (b.focusedCell || '')) return b.focusedCell ? cut(`focus cell ${b.focusedCell}`, MAX_LABEL) : 'clear the focused cell';
    if ((a.taxonomyId || '') !== (b.taxonomyId || '')) return 'change the species';
    if (stableStringify(before.sessionStyles) !== stableStringify(after.sessionStyles)) return 'change the plot style';
    return 'change the view';
}

/**
 * `describeStep` from the key the address held (`path\njson`, the form app/view-history.js keeps the view of the entry before in).
 * @param {?string} key - null when nothing is known of the view before
 * @param {Object} after
 * @param {string} pathAfter
 */
export function describeFrom(key, after, pathAfter) {
    let before = null;
    let pathBefore = '';
    if (key !== null && key !== undefined) {
        const [path, ...rest] = key.split('\n');
        pathBefore = path;
        try { before = rest.join('\n') ? JSON.parse(rest.join('\n')) : null; } catch { before = null; }
    }
    return describeStep(before, after, { pathBefore, pathAfter });
}
