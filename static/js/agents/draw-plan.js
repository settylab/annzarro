import { savedLayout, defaultRowHeight, MIN_ROW } from '../utils/layout-tree.js';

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
/** A row taller than this is drawn at this (the upload's limit). */
// export-unused-ok: the Node tests read it
export const MAX_SIDE = 8192;

/**
 * @param {object} hierarchy - `view.layout.hierarchy`: an array of nodes
 * @param {number} width
 * @param {number} height
 * @returns {Object<string, {x: number, y: number, width: number, height: number}>} a rectangle for each tile
 */
export function layoutRects(hierarchy, width, height) { // export-unused-ok: the Node tests call it directly (the lane uses planCheck)
    const out = {};
    const place = (nodes, x, y, w, h) => {
        const list = Array.isArray(nodes) ? nodes : [];
        if (list.length === 1 && list[0] && list[0].type === 'tile') { out[list[0].id] = { x, y, width: Math.round(w), height: Math.round(h) }; return; }
        for (const node of list) {
            if (!node) continue;
            if (node.type === 'tile') { out[node.id] = { x, y, width: Math.round(w), height: Math.round(h) }; continue; }
            if (node.type !== 'split') continue;
            const children = Array.isArray(node.children) ? node.children : [];
            const share = children.map((_, i) => Math.max(0, Number(((node.panes || [])[i] || {}).percentage) || 100 / (children.length || 1)));
            const total = share.reduce((a, b) => a + b, 0) || 1;
            let at = node.direction === 'vertical' ? y : x;
            children.forEach((child, i) => {
                const part = (node.direction === 'vertical' ? h : w) * share[i] / total;
                if (node.direction === 'vertical') place([child], x, at, w, part);
                else place([child], at, y, part, h);
                at += part;
            });
        }
    };
    place(hierarchy, 0, 0, width, height);
    return Object.fromEntries(Object.entries(out).map(([id, r]) => [id, { ...r, x: Math.round(r.x), y: Math.round(r.y) }]));
}


/**
 * The rectangle of each tile of the saved layout, rows stacked from y = 0. A top-level chooser takes no rectangle.
 * @param {object[]|undefined} hierarchy
 * @param {[number, number]} [room] - the tile container's client size
 * @returns {{rects: Object<string, {x: number, y: number, width: number, height: number}>, total: number}} `total` is the height of all rows
 */
// export-unused-ok: the Node tests and the browser test of the tile sizes call it directly
export function rowRects(hierarchy, [width, height] = CHECK_ROOM) {
    const rects = {};
    let y = 0;
    for (const row of savedLayout(Array.isArray(hierarchy) ? hierarchy : [])) {
        if (row.type === 'selector') continue;
        const high = Math.min(MAX_SIDE, Math.max(MIN_ROW, row.height > 0 ? row.height : defaultRowHeight(height)));
        for (const [id, r] of Object.entries(layoutRects([row], width, high))) rects[id] = { ...r, y: r.y + y };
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
 * @returns {{places: Object<string, {x: number, y: number, width: number, height: number}>, fallback: boolean, width: number, height: number}} the size
 *   of the whole picture
 */
export function planCheck(hierarchy, ids, room = CHECK_ROOM) {
    const { rects, total } = rowRects(hierarchy, room);
    if (ids.length && ids.every((id) => rects[id])) return { places: Object.fromEntries(ids.map((id) => [id, rects[id]])), fallback: false, width: room[0], height: total };
    const [w, h] = FALLBACK_SIZE;
    return { places: Object.fromEntries(ids.map((id, i) => [id, { x: (i % 2) * w, y: Math.floor(i / 2) * h, width: w, height: h }])), fallback: true, width: w * 2, height: Math.ceil(ids.length / 2) * h };
}
