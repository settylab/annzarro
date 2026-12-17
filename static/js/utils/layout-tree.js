/**
 * Moving one panel to another place in the layout, on the saved form of the
 * layout (`layout.hierarchy`): pure, no DOM, so Node tests cover it.
 *
 * The hierarchy is a list of rows. A row is a tile, a split of two or more
 * nodes, or a chooser ("Add New Panel"); the last node is the bottom
 * chooser, which is never a place to drop into and never moves.
 *
 *   {type: 'tile', id}
 *   {type: 'selector'}
 *   {type: 'split', direction: 'horizontal'|'vertical', children: [a, b, ...], panes: [{percentage}, ...]}
 *   a row may carry `height` (px)
 *
 * A place is one of
 *   {beside: id, side: 'left'|'right'|'top'|'bottom'}  next to that panel; beside a full-width panel, top and bottom are row places
 *   {replace: path}  a chooser, by its path [row, child, child, ...]: the panel takes its place
 *   {row: index}     a new full-width row before row `index` (rows.length: after the last one)
 *
 * `placeTile` returns the layout after the move, or null when it is not a move
 * worth making: the place does not exist, or the result is the layout there
 * already is (drop on itself, on the side of its sibling it already occupies,
 * on the row boundary next to its own single-panel row).
 *
 * Below the pure move, the normal form (see the section on it) is what every operation ends in.
 */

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
 * The layout after moving a tile to a place.
 *
 * A place on the top or bottom of a panel that is a row by itself is the row boundary there (one place, one result). Two
 * panels of one split moved along its direction reorder and keep every share. Otherwise the tile leaves as a closed panel
 * does (the siblings take its room) and lands as insertBeside, a chooser replaced, or a new row would put it; a panel that was
 * a row by itself keeps its row height when it lands as a row.
 * @param {Object[]} hierarchy - layout.hierarchy (not changed)
 * @param {string} id - the tile to move
 * @param {Object} where - a place (see the top of this file)
 * @returns {?Object[]} the new hierarchy, or null when there is nothing to do
 */
export function placeTile(hierarchy, id, where) {
    if (!Array.isArray(hierarchy) || !where) return null;
    const next = clone(hierarchy);
    const source = locate(next, isTile(id));
    if (!source) return null;
    const rows = rowCount(next);
    const sourceNode = source.node;

    let target = null;
    let anchor = null;
    if (where.beside !== undefined) {
        if (where.beside === id || !['left', 'right', 'top', 'bottom'].includes(where.side)) return null;
        target = locate(next, isTile(where.beside));
        if (!target) return null;
        if (!target.owner && (where.side === 'top' || where.side === 'bottom')) {
            // the top or bottom of a full-width panel is the boundary of its row
            return placeTile(hierarchy, id, { row: target.index + (where.side === 'bottom' ? 1 : 0) });
        }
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

    // along one split: the tile moves before or after the other, and no share changes
    if (where.beside !== undefined && source.owner && source.owner === target.owner
        && directionOfSide(where.side) === source.owner.direction) {
        const split = source.owner;
        if (!split.panes) split.panes = split.children.map(() => ({ percentage: 100 / split.children.length }));
        const [pane] = split.panes.splice(source.index, 1);
        split.children.splice(source.index, 1);
        const at = split.children.indexOf(target.node) + (goesFirst(where.side) ? 0 : 1);
        split.children.splice(at, 0, sourceNode);
        split.panes.splice(at, 0, pane);
        const done = sweepTrailing(normaliseLayout(next));
        return same(done, hierarchy) ? null : done;
    }

    const { rowNode, rowHeight } = detachLeaf(next, source);
    if (where.beside !== undefined) {
        if (rowHeight) sourceNode.height = rowHeight;
        insertAt(next, locate(next, (n) => n === target.node), where.side, sourceNode);
    } else if (where.replace !== undefined) {
        const found = locate(next, (n) => n === target.node);
        if (!found) return null;
        if (!found.owner) {
            const height = found.node.height > 0 ? found.node.height : rowHeight;
            if (height) sourceNode.height = height;
        }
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
    const done = sweepTrailing(normaliseLayout(next));
    return same(done, hierarchy) ? null : done;
}

/** The arrangement of a layout as text (row heights and pane shares left out): equal text is one arrangement. */
export function arrangementKey(hierarchy) {
    return JSON.stringify(hierarchy, arrangement);
}

const same = (a, b) => arrangementKey(a) === arrangementKey(b);

function arrangement(key, value) {
    return key === 'height' || key === 'panes' || key === 'controlsVisible' ? undefined : value;
}

// ---------------------------------------------------------------------------------------------------------------------
// The normal form (0.9.0). Splits have two or more children; one function puts any layout in the form, and the
// operations below end in it. Words: `horizontal` is side by side (a flex row), `vertical` is stacked (a flex column).
//
//   N1 a split has two or more children, one `panes` entry each, shares above 0 that sum to 100
//   N2 no child of a split is a split of the same direction
//   N3 no row is a stacked split (a stack with nothing beside it is rows)
//   N4 `height` is on rows only
//   N5 (savedLayout) no row but the last is a chooser; a chooser row is working state, never saved
// ---------------------------------------------------------------------------------------------------------------------

const EPSILON = 1e-6;
const sharePct = (split, i) => shareOf(split, i);
const paneOf = (split, i) => {
    const pane = { percentage: sharePct(split, i) };
    const mine = split.panes && split.panes[i];
    if (mine && mine.controlsVisible !== undefined) pane.controlsVisible = mine.controlsVisible;
    return pane;
};

/** A node in normal form below the row list (heights dropped), or null when nothing is left of it. */
function norm(node) {
    if (!node || typeof node !== 'object') return null;
    if (node.type !== 'split') {
        const leaf = { ...node };
        delete leaf.height;
        return leaf;
    }
    const kids = [];
    (node.children || []).forEach((child, i) => {
        const n = norm(child);
        if (!n) return;
        const pane = paneOf(node, i);
        if (n.type === 'split' && n.direction === node.direction) {
            const total = n.panes.reduce((sum, p) => sum + p.percentage, 0) || 100;
            n.children.forEach((grand, j) => {
                const inner = { percentage: pane.percentage * n.panes[j].percentage / total };
                if (n.panes[j].controlsVisible !== undefined) inner.controlsVisible = n.panes[j].controlsVisible;
                kids.push({ node: grand, pane: inner });
            });
        } else {
            kids.push({ node: n, pane });
        }
    });
    if (kids.length === 0) return null;
    if (kids.length === 1) return kids[0].node;
    const sum = kids.reduce((total, k) => total + k.pane.percentage, 0);
    const scale = Math.abs(sum - 100) > EPSILON;
    return {
        type: 'split', direction: node.direction, children: kids.map((k) => k.node),
        panes: kids.map((k) => (scale ? { ...k.pane, percentage: k.pane.percentage * 100 / sum } : k.pane))
    };
}

/**
 * The layout in normal form: splits of two or more, no split inside one of its own direction, no stacked split as a row (it
 * is released into rows, each with its share of the stack's height). Pure and idempotent; a final top-level chooser stays last.
 * @param {Object[]} hierarchy
 * @returns {Object[]}
 */
// export-unused-ok: the operations of the 0.9.0 split rework (C2 and C3) consume it
export function normaliseLayout(hierarchy) {
    const out = [];
    for (const top of Array.isArray(hierarchy) ? hierarchy : []) {
        const n = norm(top);
        if (!n) continue;
        if (n.type === 'split' && n.direction === 'vertical') {
            n.children.forEach((row, i) => {
                const placed = { ...row };
                if (top.height > 0) placed.height = Math.round(top.height * n.panes[i].percentage / 100);
                out.push(placed);
            });
        } else {
            if (top.height > 0) n.height = top.height;
            out.push(n);
        }
    }
    return out;
}

/** The form a layout is saved, shared and loaded in: normal form, and no chooser row but the bottom chooser at the end. */
// export-unused-ok: the operations of the 0.9.0 split rework (C2 and C3) consume it
export function savedLayout(hierarchy) {
    const rows = normaliseLayout(hierarchy);
    const lastIsChooser = rows.length > 0 && rows[rows.length - 1].type === 'selector';
    return rows.filter((n, i) => n.type !== 'selector' || (lastIsChooser && i === rows.length - 1));
}

/** The version a view is written with: 2 only when some split has more than two children (0.8.4 reads everything else). */
// export-unused-ok: the operations of the 0.9.0 split rework (C2 and C3) consume it
export function viewVersion(hierarchy) {
    const wide = (node) => !!node && node.type === 'split' && ((node.children || []).length > 2 || node.children.some(wide));
    return (hierarchy || []).some(wide) ? 2 : 1;
}

/** A view stamped with the version its layout needs, its other keys as they were (`v` keeps its place). */
// export-unused-ok: session-manager.js stamps the views it captures with it
export const withViewVersion = (view) => Object.assign({ v: 1 }, view, { v: viewVersion(view.layout.hierarchy) });

const isTile = (id) => (n) => !!n && n.type === 'tile' && n.id === id;

/** Where a leaf is, by a tile id or a path [row, child, ...] (a chooser has no id). */
function find(h, ref) {
    if (Array.isArray(ref)) {
        const node = nodeAt(h, ref);
        return node ? locate(h, (n) => n === node) : null;
    }
    return locate(h, isTile(ref));
}

/**
 * Take a leaf out the way closing does, without normalising: its pane goes, a split left with one child gives way to it (the
 * survivor takes the row's height), a leaf that was a row takes the row with it.
 * @returns {{rowNode: ?Object, rowHeight: ?number}} rowNode: what holds the leaf's old row now (null when the row went)
 */
function detachLeaf(h, found) {
    const { list, owner, index, row, node } = found;
    if (!owner) {
        const height = node.height;
        delete node.height;
        list.splice(index, 1);
        return { rowNode: null, rowHeight: height > 0 ? height : null };
    }
    owner.children.splice(index, 1);
    if (owner.panes) owner.panes.splice(index, 1);
    if (owner.children.length > 1) return { rowNode: row, rowHeight: null };
    const survivor = owner.children[0];
    const where = locate(h, (n) => n === owner);
    if (row === owner && owner.height > 0) survivor.height = owner.height;
    where.list[where.index] = survivor;
    return { rowNode: row === owner ? survivor : row, rowHeight: null };
}

/** A row that holds a chooser and no panel, at the end of the rows, goes (what closing a panel always did). */
function sweepTrailing(h) {
    let end = h.length;
    if (end && h[end - 1].type === 'selector') end -= 1;
    while (end > 0 && !hasTile(h[end - 1])) { h.splice(end - 1, 1); end -= 1; }
    return h;
}

/**
 * The layout after taking a leaf out: the siblings take its room in proportion, a split of one gives way, a stack left alone in
 * its row is rows, the row it was in goes when no panel is left in it, and so do choosers at the end.
 * @param {Object[]} hierarchy - not changed
 * @param {string|number[]} ref - a tile id, or the path of a chooser
 * @returns {?Object[]} null when there is no such leaf
 */
// export-unused-ok: the operations of the 0.9.0 split rework (C2 and C3) consume it
export function removeLeaf(hierarchy, ref) {
    const h = clone(hierarchy);
    const found = find(h, ref);
    if (!found) return null;
    const { rowNode } = detachLeaf(h, found);
    if (rowNode) {
        const at = h.indexOf(rowNode);
        if (at >= 0 && at < rowCount(h) && !hasTile(rowNode)) h.splice(at, 1);
    }
    return sweepTrailing(normaliseLayout(h));
}

const goesFirst = (side) => side === 'left' || side === 'top';
const directionOfSide = (side) => (side === 'left' || side === 'right' ? 'horizontal' : 'vertical');

/** insertBeside on a working copy; `target` is a located leaf. Not normalised. */
function insertAt(h, target, side, node) {
    const dir = directionOfSide(side);
    const { list, owner, index } = target;
    const first = goesFirst(side);
    if (!owner) {
        // T is a row by itself
        if (dir === 'vertical') {
            list.splice(first ? index : index + 1, 0, node);
            return;
        }
        const row = { type: 'split', direction: 'horizontal', children: first ? [node, target.node] : [target.node, node],
            panes: [{ percentage: 50 }, { percentage: 50 }] };
        if (target.node.height > 0) row.height = target.node.height;
        delete target.node.height;
        delete node.height;
        list[index] = row;
        return;
    }
    delete node.height;
    if (owner.direction === dir) {
        const total = owner.children.reduce((sum, _, i) => sum + sharePct(owner, i), 0);
        const mean = total / owner.children.length;
        const at = first ? index : index + 1;
        owner.children.splice(at, 0, node);
        owner.panes = owner.panes || [];
        owner.panes.splice(at, 0, { percentage: mean });
        return;
    }
    list[index] = { type: 'split', direction: dir, children: first ? [node, target.node] : [target.node, node],
        panes: [{ percentage: 50 }, { percentage: 50 }] };
}

/**
 * Put a node beside a panel. A panel that is a row by itself gets a new row above or below (stacked: the new row keeps the
 * height the node has, else the default) or becomes a side by side split at 50 / 50. In a split of the same direction the node
 * is a new sibling with an equal share (the others keep their proportions); across a split it halves the panel's slot.
 * @param {Object[]} hierarchy - not changed
 * @param {string} targetId
 * @param {'left'|'right'|'top'|'bottom'} side
 * @param {Object} node - a tile or a chooser
 * @returns {?Object[]}
 */
// export-unused-ok: the operations of the 0.9.0 split rework (C2 and C3) consume it
export function insertBeside(hierarchy, targetId, side, node) {
    if (!['left', 'right', 'top', 'bottom'].includes(side)) return null;
    const h = clone(hierarchy);
    const target = locate(h, isTile(targetId));
    if (!target) return null;
    insertAt(h, target, side, clone(node));
    return normaliseLayout(h);
}

/**
 * Split a panel (the buttons, H and V): a chooser beside it, or below it as a row. On the last row, a stack of a full-width
 * panel needs no new chooser, the bottom chooser is the place below it already: `{bottom: true}` and nothing changed.
 * @param {Object[]} hierarchy
 * @param {string} id
 * @param {'horizontal'|'vertical'} direction
 * @returns {Object[]|{bottom: true}|null}
 */
// export-unused-ok: the operations of the 0.9.0 split rework (C2 and C3) consume it
export function splitAt(hierarchy, id, direction) {
    const found = locate(hierarchy, isTile(id));
    if (!found) return null;
    if (direction === 'vertical' && !found.owner && found.index === rowCount(hierarchy) - 1) return { bottom: true };
    return insertBeside(hierarchy, id, direction === 'vertical' ? 'bottom' : 'right', { type: 'selector' });
}



/** A row never starts shorter than this (the stylesheet's `max(360px, var(--panel-height))`; named once here). */
const MIN_ROW_HEIGHT = 360;
const DEFAULT_ROW_HEIGHT = 1000;      // px, a row without a saved height when the container has no height yet

/**
 * The height a row without a saved one starts at: the room the container shows, between the stylesheet's minimum of a row and the default;
 * the default when the container has no height yet. Pure, so `initialPanelHeight` (ui/layout-dom.js) calls it and a check's plan (agents/draw-plan.js)
 * calls it too: one arithmetic.
 * @param {number} room - the container's clientHeight, px
 * @returns {number}
 */
export function defaultRowHeight(room) {
    if (!(room > 0)) return DEFAULT_ROW_HEIGHT;
    return Math.max(MIN_ROW_HEIGHT, Math.min(DEFAULT_ROW_HEIGHT, room));
}

/** The least height a row has, px. */
// export-unused-ok: the check's plan floors a saved height with it
export const MIN_ROW = MIN_ROW_HEIGHT;
