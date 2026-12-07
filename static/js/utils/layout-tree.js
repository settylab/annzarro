/**
 * Moving one panel to another place in the layout, on the saved form of the
 * layout (`layout.hierarchy`): pure, no DOM, so Node tests cover it.
 *
 * The hierarchy is a list of rows. A row is a tile, a binary split of two
 * nodes, or a pane chooser ("Add New Panel"); the last node is the bottom
 * chooser, which is never a place to drop into and never moves.
 *
 *   {type: 'tile', id}
 *   {type: 'selector'}
 *   {type: 'split', direction: 'horizontal'|'vertical', children: [a, b], panes?: [{percentage}, {percentage}]}
 *   a row may carry `height` (px)
 *
 * A place is one of
 *   {beside: id, side: 'left'|'right'|'top'|'bottom'}  split that panel; the moved one takes that side at 50%
 *   {replace: path}  a pane chooser, by its path [row, child, child, ...]: the panel takes its place
 *   {row: index}     a new full-width row before row `index` (rows.length: after the last one)
 *
 * `placeTile` returns the layout after the move, or null when it is not a move
 * worth making: the place does not exist, or the result is the layout there
 * already is (drop on itself, on the side of its sibling it already occupies,
 * on the row boundary next to its own single-panel row).
 */

const HORIZONTAL_SIDES = ['left', 'right'];

const clone = (value) => JSON.parse(JSON.stringify(value));

/** The nodes that are rows: everything but the bottom chooser at the end. */
function rowCount(hierarchy) {
    const last = hierarchy[hierarchy.length - 1];
    return last && last.type === 'selector' ? hierarchy.length - 1 : hierarchy.length;
}

/** Whether a node holds at least one real panel (a tile), not only choosers. */
// export-unused-ok: the Node test holds it
export function hasTile(node) {
    if (!node) return false;
    if (node.type === 'tile') return true;
    if (node.type === 'split') return (node.children || []).some(hasTile);
    return false;
}

/** Where a node object is: {parent: array of rows | split node, index, top: the row it is in}, or null. */
function locate(hierarchy, wanted) {
    const walk = (list, owner, top) => {
        for (let i = 0; i < list.length; i++) {
            const node = list[i];
            const row = top || node;
            if (wanted(node)) return { list, owner, index: i, node, row };
            if (node && node.type === 'split') {
                const found = walk(node.children || [], node, row);
                if (found) return found;
            }
        }
        return null;
    };
    return walk(hierarchy, null, null);
}

const shareOf = (split, i) => {
    const pane = split.panes && split.panes[i];
    return pane && pane.percentage > 0 ? pane.percentage : 50;
};

/** The node at a path [row, child, child, ...] of the hierarchy, or null. */
function nodeAt(hierarchy, path) {
    let node = null;
    let list = hierarchy;
    for (const index of path || []) {
        node = list && list[index];
        if (!node) return null;
        list = node.children;
    }
    return node;
}

/**
 * Take the tile out of the layout the way closing a panel does: its sibling
 * takes the room of the split they shared (and its row height). A tile that
 * is a row by itself takes the row with it.
 * @returns {{rowHeight: ?number, rowNode: ?Object}} rowNode: what now fills the tile's row, null when the row went
 */
function detach(hierarchy, found) {
    const { list, owner, index, row } = found;
    if (!owner) {
        const height = found.node.height;
        delete found.node.height;
        list.splice(index, 1);
        return { rowHeight: height > 0 ? height : null, rowNode: null };
    }
    const sibling = owner.children[1 - index];
    const where = locate(hierarchy, (n) => n === owner);
    if (row === owner && sibling && owner.height > 0) sibling.height = owner.height;
    where.list[where.index] = sibling;
    return { rowHeight: null, rowNode: row === owner ? sibling : row };
}

/**
 * The layout after moving a tile to a place.
 * @param {Object[]} hierarchy - layout.hierarchy (not changed)
 * @param {string} id - the tile to move
 * @param {Object} where - a place (see the top of this file)
 * @returns {?Object[]} the new hierarchy, or null when there is nothing to do
 */
export function placeTile(hierarchy, id, where) {
    if (!Array.isArray(hierarchy) || !where) return null;
    const next = clone(hierarchy);
    const source = locate(next, (n) => n && n.type === 'tile' && n.id === id);
    if (!source) return null;
    const rows = rowCount(next);
    const sourceNode = source.node;

    // what the place names, as an object of this copy: its position changes as the tile leaves
    let target = null;
    let anchor = null;
    if (where.beside !== undefined) {
        if (where.beside === id || !HORIZONTAL_SIDES.concat(['top', 'bottom']).includes(where.side)) return null;
        target = locate(next, (n) => n && n.type === 'tile' && n.id === where.beside);
        if (!target) return null;
    } else if (where.replace !== undefined) {
        const node = nodeAt(next, where.replace);
        const top = (where.replace || [])[0];
        if (!node || node.type !== 'selector' || top >= rows) return null;
        target = { node };
    } else if (where.row !== undefined) {
        if (!Number.isInteger(where.row) || where.row < 0 || where.row > rows) return null;
        anchor = where.row < rows ? next[where.row] : null;
    } else {
        return null;
    }

    // two panels of one split: they trade places and keep their shares; the direction follows the side
    if (target && where.beside !== undefined && source.owner && source.owner === target.owner) {
        const split = source.owner;
        const direction = HORIZONTAL_SIDES.includes(where.side) ? 'horizontal' : 'vertical';
        const mine = shareOf(split, source.index);
        const theirs = shareOf(split, target.index);
        const first = where.side === 'left' || where.side === 'top';
        split.direction = direction;
        split.children = first ? [sourceNode, target.node] : [target.node, sourceNode];
        split.panes = (first ? [mine, theirs] : [theirs, mine]).map((percentage) => ({ percentage }));
        return same(next, hierarchy) ? null : next;
    }

    const { rowHeight, rowNode } = detach(next, source);

    if (target && where.beside !== undefined) {
        const found = locate(next, (n) => n === target.node);
        const first = where.side === 'left' || where.side === 'top';
        const split = {
            type: 'split',
            direction: HORIZONTAL_SIDES.includes(where.side) ? 'horizontal' : 'vertical',
            children: first ? [sourceNode, found.node] : [found.node, sourceNode],
            panes: [{ percentage: 50 }, { percentage: 50 }]
        };
        if (!found.owner && found.node.height > 0) split.height = found.node.height;
        delete found.node.height;
        found.list[found.index] = split;
    } else if (target) {
        const found = locate(next, (n) => n === target.node);
        if (!found) return null;
        if (!found.owner && found.node.height > 0) sourceNode.height = found.node.height;
        found.list[found.index] = sourceNode;
    } else {
        // the row named may be the tile's own, which the detach has replaced or removed: it goes back where it was
        let at = anchor ? next.indexOf(anchor) : rowCount(next);
        if (at < 0) at = rowNode ? next.indexOf(rowNode) : source.index;
        if (rowHeight) sourceNode.height = rowHeight;
        next.splice(at, 0, sourceNode);
    }

    // the row the tile left holds only choosers now: it goes, as a closed panel's would
    if (rowNode) {
        const at = next.indexOf(rowNode);
        if (at >= 0 && at < rowCount(next) && !hasTile(rowNode)) next.splice(at, 1);
    }
    return same(next, hierarchy) ? null : next;
}

/** The arrangement of a layout as text (row heights and pane shares left out): equal text is one arrangement. */
export function arrangementKey(hierarchy) {
    return JSON.stringify(hierarchy, arrangement);
}

const same = (a, b) => arrangementKey(a) === arrangementKey(b);

function arrangement(key, value) {
    return key === 'height' || key === 'panes' || key === 'controlsVisible' ? undefined : value;
}

