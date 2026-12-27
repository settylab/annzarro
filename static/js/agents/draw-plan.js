import { limits } from './contract.js';
import { savedLayout, defaultRowHeight, MIN_ROW } from '../utils/layout-tree.js';
import { TYPES, tileMinHeightOf } from '../panels/schema/index.js';

/**
 * Where each plot of a panel set sits, from the set's own layout and without drawing anything (review M3, M2-CONTRACT 3f): a `check` request needs
 * the size of every tile, and opening the set to read them would draw every plot at once.
 *
 * The page's layout is a list of ROWS (`view.layout.hierarchy`, utils/layout-tree.js). A row is as tall as its saved height, or as tall as the
 * room the container shows (`defaultRowHeight`, the page's own arithmetic), never under 360 px; rows stand under each other and the page scrolls.
 * Only inside a row do the percentages of splits divide a rectangle: `{type: 'split', direction: 'horizontal'|'vertical', panes: [{percentage}],
 * children}` with `{type: 'tile', id}` as leaves.
 */

/**
 * The client size of the tile container in a 1440 by 900 window, in px. MEASURED, not derived: it is the one number of the stylesheet this plan
 * uses (the page's bars take the rest of the window), and test_check_layout_sizes.py fails when the page's bars change it.
 */
// export-unused-ok: the browser test of the tile sizes reads it
export const CHECK_ROOM = [1440, 790];
/**
 * The least height of a plot tile, px, by the kind of plot (the tile id without its last dash segment): the descriptor's `tileMinHeight`, MEASURED (M2-CONTRACT 3g item 2; held by the browser test):
 * a Cell Plot's is 337 (tile header 51, the plot's 260, status line 24, borders 2), Cell Count's 300, Cell-Gene's (type `cell-gene`) 306, laid out in the browser test (no status line of that height). It comes from
 * the stylesheet and laid-out chrome, so the page's code cannot give it. A kind not listed has the Cell Plot's; a table tile has no floor (its minimum is its content's).
 */
// export-unused-ok: the Node tests read it
export const PLOT_TILE_MIN = Object.freeze(Object.fromEntries(TYPES.filter((t) => tileMinHeightOf(t)).map((t) => [t, tileMinHeightOf(t)])));
/** A plot kind with no measured floor takes the tallest measured one (the Cell Plot's), never less than a measured plot has. */
const DEFAULT_TILE_MIN = Object.values(PLOT_TILE_MIN).reduce((a, b) => Math.max(a, b), 0);
/** The panel type a tile id begins with: all before its last dash. */
export const typeOfTile = (id) => String(id).split('-').slice(0, -1).join('-');
/** The floor of a plot tile by its id. */
// export-unused-ok: the browser test holds each measured value
export const plotTileMin = (id) => tileMinHeightOf(typeOfTile(id)) || DEFAULT_TILE_MIN;
/** A row taller than this is drawn at this (the upload's limit). */
// export-unused-ok: the Node tests read it
export const MAX_SIDE = limits.imageSide;

/**
 * @param {object} hierarchy - `view.layout.hierarchy`: an array of nodes
 * @param {number} width
 * @param {number} height
 * @param {function(string): number} [floorOf] - the least height of a tile, by id (0 when missing)
 * @returns {{rects: Object<string, {x: number, y: number, width: number, height: number}>, floorOfNode: function(object): number}} a rectangle for each tile
 *   and the floor of a node (a horizontal split the largest of its children, a vertical one their sum)
 */
export function layoutRects(hierarchy, width, height, floorOf = () => 0) { // export-unused-ok: the Node tests call it directly (the lane uses planCheck)
    const out = {};
    const floorOfNode = (node) => {
        if (!node) return 0;
        if (node.type === 'tile') return floorOf(node.id);
        if (node.type !== 'split') return 0;
        const kids = (Array.isArray(node.children) ? node.children : []).map(floorOfNode);
        return node.direction === 'vertical' ? kids.reduce((a, b) => a + b, 0) : kids.reduce((a, b) => Math.max(a, b), 0);
    };
    /** The sizes along a split: each child its share, a child under its floor takes the floor and the others divide what is left (repeated). */
    const divide = (children, share, size, floors) => {
        const parts = children.map(() => null);
        for (;;) {
            const open = parts.map((p, i) => (p === null ? i : -1)).filter((i) => i >= 0);
            if (!open.length) break;
            const left = size - parts.reduce((a, p) => a + (p || 0), 0);
            const total = open.reduce((a, i) => a + share[i], 0) || 1;
            const low = open.filter((i) => left * share[i] / total < floors[i]);
            if (!low.length) { open.forEach((i) => { parts[i] = left * share[i] / total; }); break; }
            low.forEach((i) => { parts[i] = floors[i]; });
        }
        return parts;
    };
    const place = (nodes, x, y, w, h) => {
        const list = Array.isArray(nodes) ? nodes : [];
        if (list.length === 1 && list[0] && list[0].type === 'tile') { out[list[0].id] = { x, y, width: Math.round(w), height: Math.round(h) }; return; }
        for (const node of list) {
            if (!node) continue;
            if (node.type === 'tile') { out[node.id] = { x, y, width: Math.round(w), height: Math.round(h) }; continue; }
            if (node.type !== 'split') continue;
            const children = Array.isArray(node.children) ? node.children : [];
            const share = children.map((_, i) => Math.max(0, Number(((node.panes || [])[i] || {}).percentage) || 100 / (children.length || 1)));
            const vertical = node.direction === 'vertical';
            const parts = vertical ? divide(children, share, h, children.map(floorOfNode))
                : divide(children, share, w, children.map(() => 0));      // no minimum width is modelled
            let at = vertical ? y : x;
            children.forEach((child, i) => {
                if (vertical) place([child], x, at, w, parts[i]);
                else place([child], at, y, parts[i], h);
                at += parts[i];
            });
        }
    };
    place(hierarchy, 0, 0, width, height);
    return { rects: Object.fromEntries(Object.entries(out).map(([id, r]) => [id, { ...r, x: Math.round(r.x), y: Math.round(r.y) }])), floorOfNode };
}

/**
 * The rectangle of each tile of the saved layout, rows stacked from y = 0. A top-level chooser takes no rectangle.
 * @param {object[]|undefined} hierarchy
 * @param {[number, number]} [room] - the tile container's client size
 * @param {Set<string>} [plots] - the tiles that are plots (each has PLOT_TILE_MIN as its floor)
 * @returns {{rects: Object<string, {x: number, y: number, width: number, height: number}>, total: number}} `total` is the height of all rows
 */
// export-unused-ok: the Node tests and the browser test of the tile sizes call it directly
export function rowRects(hierarchy, [width, height] = CHECK_ROOM, plots = new Set()) {
    const rects = {};
    let y = 0;
    for (const row of savedLayout(Array.isArray(hierarchy) ? hierarchy : [])) {
        if (row.type === 'selector') continue;
        const floorOf = (id) => (plots.has(id) ? plotTileMin(id) : 0);
        const first = layoutRects([row], width, 0, floorOf);
        const high = Math.min(MAX_SIDE, Math.max(MIN_ROW, row.height > 0 ? row.height : defaultRowHeight(height), first.floorOfNode(row)));
        for (const [id, r] of Object.entries(layoutRects([row], width, high, floorOf).rects)) rects[id] = { ...r, y: r.y + y };
        y += high;
    }
    return { rects, total: y };
}

/** Each plot of a set without a tree to read is drawn at this size (a quarter of the 1440 by 900 window: chosen). */
const FALLBACK_SIZE = [720, 450];

/**
 * The rectangle of every plot of a check request. When the layout holds a tile for each of them, the rows decide. Otherwise the lane does not
 * invent an arrangement: every plot is drawn at FALLBACK_SIZE and they stand in reading order, two to a row, and `fallback` says so.
 * @param {object[]|undefined} hierarchy
 * @param {string[]} ids - the plots, in reading order
 * @param {[number, number]} [room]
 * @returns {{places: Object<string, {x: number, y: number, width: number, height: number}>, fallback: boolean, width: number, height: number,
 *   others: Object<string, object>}} the size of the whole picture, and the rectangles of the layout's other tiles
 */
export function planCheck(hierarchy, ids, room = CHECK_ROOM) {
    const { rects, total } = rowRects(hierarchy, room, new Set(ids));
    if (ids.length && ids.every((id) => rects[id])) {
        const others = Object.fromEntries(Object.entries(rects).filter(([id]) => !ids.includes(id)));
        return { places: Object.fromEntries(ids.map((id) => [id, rects[id]])), others, fallback: false, width: room[0], height: total };
    }
    const [w, h] = FALLBACK_SIZE;
    return { places: Object.fromEntries(ids.map((id, i) => [id, { x: (i % 2) * w, y: Math.floor(i / 2) * h, width: w, height: h }])), others: {}, fallback: true, width: w * 2, height: Math.ceil(ids.length / 2) * h };
}
