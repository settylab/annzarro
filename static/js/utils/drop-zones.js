/**
 * Where a panel being moved would land, from the pointer's position or an arrow key: pure geometry, no DOM,
 * so Node tests cover it. The controller (ui/panel-move.js) measures the layout once when the move starts
 * and asks here on every pointer move.
 *
 * All rectangles are {left, top, width, height} in one coordinate space (the container's content: the
 * pointer's y plus the container's scroll offset), so a scroll changes nothing in the cache.
 *
 * `targets`
 *   bounds    the visible area that takes drops
 *   rows      [{index, left, top, width, height}]  the rows, top to bottom
 *   tiles     [{id, left, top, width, height}]  the panels
 *   choosers  [{path, left, top, width, height}]  the pane choosers ("Add New Panel"), by hierarchy path
 *   bottom    {left, top, width, height} | null  the bottom chooser
 *
 * A zone is {place, rect, key, target, side}: the place for utils/layout-tree.js, the rectangle to show, and
 * what the zone belongs to (for the hysteresis).
 */

/** A side of a panel gives way to the others when the half it would make is narrower than this (px). */
// export-unused-ok: the Node test holds it
export const MIN_SPLIT_WIDTH = 240;
/** The band at a row's top and bottom edge that means "a new row" (px). */
// export-unused-ok: the Node test holds it
export const ROW_BAND = 24;
/** Thickness of the bar that shows a new row (px). */
const BAR_HEIGHT = 6;
/** How far past a diagonal the pointer must go, as a share of the panel's smaller side, before the side changes. */
const HYSTERESIS = 0.08;
const INSET = 4;

const inside = (r, x, y) => x >= r.left && x < r.left + r.width && y >= r.top && y < r.top + r.height;
const inset = (r, by = INSET) => ({
    left: r.left + by, top: r.top + by,
    width: Math.max(0, r.width - 2 * by), height: Math.max(0, r.height - 2 * by)
});

/** The half of a rectangle on one side. */
// export-unused-ok: the Node test holds it
export function halfOf(r, side) {
    const w = r.width / 2;
    const h = r.height / 2;
    if (side === 'left') return { left: r.left, top: r.top, width: w, height: r.height };
    if (side === 'right') return { left: r.left + w, top: r.top, width: w, height: r.height };
    if (side === 'top') return { left: r.left, top: r.top, width: r.width, height: h };
    return { left: r.left, top: r.top + h, width: r.width, height: h };
}

/** The sides a panel offers: left and right only when the new half is wide enough. */
// export-unused-ok: the Node test holds it
export function offeredSides(rect, minWidth = MIN_SPLIT_WIDTH) {
    const sides = ['top', 'bottom'];
    if (rect.width / 2 >= minWidth) sides.unshift('left', 'right');
    return sides;
}

/**
 * The nearest edge of a rectangle by its two diagonals, and how far the point is from the nearest diagonal (px).
 * @returns {{side: string, margin: number}}
 */
// export-unused-ok: the Node test holds it
export function sideOf(rect, x, y) {
    const dx = x - rect.left;
    const dy = y - rect.top;
    const { width: w, height: h } = rect;
    const along = Math.hypot(w, h) || 1;
    const d1 = (dx * h - dy * w) / along;            // > 0: above the diagonal from the top left to the bottom right
    const d2 = (dx * h + dy * w - w * h) / along;    // > 0: past the diagonal from the bottom left to the top right
    let side;
    if (d1 >= 0 && d2 >= 0) side = 'right';
    else if (d1 < 0 && d2 < 0) side = 'left';
    else if (d1 >= 0) side = 'top';
    else side = 'bottom';
    return { side, margin: Math.min(Math.abs(d1), Math.abs(d2)) };
}

/** The y of the boundary before row `index` (rows.length: the end of the last row). */
function boundaryY(targets, index) {
    const { rows, bottom } = targets;
    if (index < rows.length) return rows[index].top;
    if (bottom) return bottom.top;
    const last = rows[rows.length - 1];
    return last ? last.top + last.height : 0;
}

/** The bar that shows a new row at a boundary. */
// export-unused-ok: the Node test holds it
export function barRect(targets, index) {
    const y = boundaryY(targets, index);
    const { bounds } = targets;
    return { left: bounds.left + INSET, top: y - BAR_HEIGHT / 2, width: bounds.width - 2 * INSET, height: BAR_HEIGHT };
}

function rowZone(targets, index) {
    return { place: { row: index }, rect: barRect(targets, index), key: `row:${index}`, target: `row:${index}`, side: null, bar: true };
}

function sideZone(tile, side) {
    return {
        place: { beside: tile.id, side }, rect: inset(halfOf(tile, side)),
        key: `beside:${tile.id}:${side}`, target: `tile:${tile.id}`, side
    };
}

function chooserZone(chooser) {
    return {
        place: { replace: chooser.path }, rect: inset(chooser),
        key: `replace:${chooser.path.join('.')}`, target: `chooser:${chooser.path.join('.')}`, side: null
    };
}

/**
 * Every place that can be offered, for the arrow keys.
 * @param {Object} targets
 * @param {{sourceId: string, allowed?: function(Object): boolean, minWidth?: number}} options
 * @returns {Object[]} zones
 */
export function allZones(targets, { sourceId, allowed = () => true, minWidth = MIN_SPLIT_WIDTH } = {}) {
    const zones = [];
    for (const tile of targets.tiles) {
        if (tile.id === sourceId) continue;
        for (const side of offeredSides(tile, minWidth)) zones.push(sideZone(tile, side));
    }
    for (const chooser of targets.choosers) zones.push(chooserZone(chooser));
    for (let index = 0; index <= targets.rows.length; index++) zones.push(rowZone(targets, index));
    return zones.filter((zone) => allowed(zone.place));
}

/**
 * The zone under a point, or null (the panel's own place, no place there, or a drop that changes nothing).
 * @param {{x: number, y: number}} point
 * @param {Object} targets
 * @param {Object} [options]
 * @param {string} options.sourceId - the panel being moved
 * @param {?Object} [options.prev] - the zone shown now: the side only changes after the pointer is clear of the diagonal
 * @param {function(Object): boolean} [options.allowed] - false for a place that changes nothing
 */
export function zoneAt(point, targets, { sourceId, prev = null, allowed = () => true, minWidth = MIN_SPLIT_WIDTH, band = ROW_BAND, hysteresis = HYSTERESIS } = {}) {
    const { x, y } = point;
    if (!targets || !inside(targets.bounds, x, y)) return null;
    const keep = (zone) => (zone && allowed(zone.place) ? zone : null);

    // the edge of a row: a new row, whatever panel is under the pointer
    for (const row of targets.rows) {
        if (!inside(row, x, y)) continue;
        if (y < row.top + band) return keep(rowZone(targets, row.index));
        if (y >= row.top + row.height - band) return keep(rowZone(targets, row.index + 1));
        break;
    }
    // under the last row: the bottom chooser adds a row at the end
    if (targets.bottom && inside(targets.bottom, x, y)) return keep(rowZone(targets, targets.rows.length));
    // between two rows (their height handle)
    for (let i = 1; i < targets.rows.length; i++) {
        const above = targets.rows[i - 1];
        if (y >= above.top + above.height && y < targets.rows[i].top) return keep(rowZone(targets, i));
    }

    for (const tile of targets.tiles) {
        if (!inside(tile, x, y)) continue;
        if (tile.id === sourceId) return null;
        const offered = offeredSides(tile, minWidth);
        const seen = sideOf(tile, x, y);
        let side = seen.side;
        const was = prev && prev.target === `tile:${tile.id}` ? prev.side : null;
        // the side shown stays until the pointer is clearly in another
        if (was && was !== side && offered.includes(was) && seen.margin < hysteresis * Math.min(tile.width, tile.height)) side = was;
        if (!offered.includes(side)) side = y < tile.top + tile.height / 2 ? 'top' : 'bottom';
        return keep(sideZone(tile, side));
    }
    for (const chooser of targets.choosers) {
        if (inside(chooser, x, y)) return keep(chooserZone(chooser));
    }
    return null;
}

/**
 * The next place for an arrow key: of the zones whose middle lies in that direction from where the preview is now
 * (from the panel's own rectangle before there is one), the one with the least gap between the two rectangles
 * plus the offset of its middle across the key's axis: what touches the preview comes first, and of two that do,
 * the one straight ahead.
 * @param {Object[]} zones - allZones()
 * @param {?Object} current - the zone shown now
 * @param {{left: number, top: number, width: number, height: number}} from - the panel's own rectangle
 * @param {'left'|'right'|'up'|'down'} key
 * @returns {?Object} the zone, or null when there is none that way
 */
export function nextZone(zones, current, from, key) {
    const origin = current ? current.rect : from;
    const cx = origin.left + origin.width / 2;
    const cy = origin.top + origin.height / 2;
    let best = null;
    let bestScore = Infinity;
    for (const zone of zones) {
        if (current && zone.key === current.key) continue;
        const r = zone.rect;
        // a bar is as wide as the page: sideways it is nowhere, up and down it is straight ahead whatever its middle
        if (zone.bar && (key === 'left' || key === 'right')) continue;
        const dx = zone.bar ? 0 : r.left + r.width / 2 - cx;
        const dy = r.top + r.height / 2 - cy;
        let ahead;
        let gap;
        let across;
        if (key === 'left') { ahead = -dx; gap = origin.left - (r.left + r.width); across = Math.abs(dy); }
        else if (key === 'right') { ahead = dx; gap = r.left - (origin.left + origin.width); across = Math.abs(dy); }
        else if (key === 'up') { ahead = -dy; gap = origin.top - (r.top + r.height); across = Math.abs(dx); }
        else { ahead = dy; gap = r.top - (origin.top + origin.height); across = Math.abs(dx); }
        if (ahead < 1) continue;
        const score = Math.max(0, gap) + across;
        if (score < bestScore) { best = zone; bestScore = score; }
    }
    return best;
}

/** What to say about a zone: "Left of Gene Table", "A new row before row 2". */
export function describeZone(zone, titles = {}, rows = 0) {
    if (!zone) return 'No place there';
    const { place } = zone;
    if (place.beside !== undefined) {
        const name = titles[place.beside] || 'the panel';
        return `${{ left: 'Left of', right: 'Right of', top: 'Above', bottom: 'Below' }[place.side]} ${name}`;
    }
    if (place.replace !== undefined) return 'In the empty panel';
    if (place.row === 0) return 'A new row at the top';
    return place.row >= rows ? 'A new row at the bottom' : `A new row before row ${place.row + 1}`;
}
