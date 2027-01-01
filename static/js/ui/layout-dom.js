/**
 * The layout in the DOM: the one place that builds or edits the structure of rows, splits and panes.
 *
 * The saved form (`layout.hierarchy`, utils/layout-tree.js) is a list of rows; a row is a panel, a chooser or a split of two
 * or more nodes. The page has a `.panel-wrapper` per row (with its height handle after it), and a split is
 * `.split-container > .split-pane, .split-handle, .split-pane, ...`.
 *
 *  - `buildHierarchy` reads the DOM into the saved form; `describe` reads it as a working tree (choosers with their element
 *    ids, so an operation can name them);
 *  - `reconcile` makes the DOM show a hierarchy: panels and choosers already on the page are TRANSPORTED into it, never
 *    built again (a panel keeps its object, its graph, its requests in flight); rows that did not change are not touched;
 *  - `applySizes` eases pane shares and row heights to a layout's (a history step);
 *  - `installSplitDrag` is the one listener of every split handle: it moves the two panes the handle separates and no other.
 */
import * as LayoutMotion from '../utils/layout-motion.js';

const DEFAULT_PANEL_HEIGHT = 1000;   // px, a row without a saved height when the container has no height yet
const MIN_PANEL_HEIGHT = 100;        // px, a row dragged smaller than this stops
const MIN_PANE_ROW_PX = 120;         // a pane of a side by side split is not dragged narrower than this
const MIN_PANE_STACK_PX = 100;       // nor a pane of a stack shorter

const has = (el, cls) => !!el && !!el.classList && el.classList.contains(cls);
const isPanelHandle = (el) => has(el, 'split-handle') && !!el.dataset && el.dataset.panelHandle === 'true';

/** The panes of a split container: its own children, not every pane below it. */
export function childPanes(container) {
    return [...container.children].filter((c) => has(c, 'split-pane'));
}

const shareOf = (pane) => {
    const share = parseFloat((pane.dataset && pane.dataset.flexPercentage) || '50');
    return share > 0 ? share : 50;
};

// ---- reading -----------------------------------------------------------------------------------------------------

/**
 * Recursively build the hierarchy of an element (a row wrapper, a tile, a chooser or a split container).
 * @param {HTMLElement} element
 * @returns {?Object} a layout node, or null for something that is none (a handle, a row holding only a chooser)
 */
export function buildHierarchy(element) {
    // A panel made from a selection tile sits in a sized .panel-wrapper; the row's height is saved with it
    if (has(element, 'panel-wrapper') || (element.dataset && element.dataset.panelWrapper === 'true')) {
        const child = [...element.children].find((c) => has(c, 'split-container') || has(c, 'tile'));
        const node = child ? buildHierarchy(child) : null;
        const height = parseFloat(element.style.getPropertyValue('--panel-height'));
        if (node && height > 0) node.height = Math.round(height);
        return node;
    }
    if (has(element, 'tile')) {
        return {
            type: 'tile', id: element.dataset.tileId,
            controlsVisible: element.querySelector('.plot-controls')?.style.display !== 'none'
        };
    }
    if (has(element, 'tile-selector')) return { type: 'selector' };
    if (has(element, 'split-container')) {
        const node = { type: 'split', direction: element.dataset.splitDirection || 'horizontal', children: [] };
        const panes = childPanes(element);
        if (panes.length < 2) return node;
        node.panes = [];
        for (const pane of panes) {
            const child = pane.children.length > 0 ? buildHierarchy(pane.children[0]) : null;
            if (!child) continue;
            node.children.push(child);
            // a pane's controlsVisible is read from the DOM as a tile's is
            node.panes.push({ percentage: shareOf(pane), controlsVisible: pane.querySelector('.plot-controls')?.style.display !== 'none' });
        }
        return node;
    }
    return null;
}

let _cid = 0;
const cidOf = (el) => {
    if (!el.dataset.cid) el.dataset.cid = String(++_cid);
    return el.dataset.cid;
};

const contentOf = (wrapper) => [...wrapper.children].find((c) => has(c, 'split-container') || has(c, 'tile') || has(c, 'tile-selector')) || null;

/** One row of the page as a node with its choosers marked (`cid`), and the choosers by path. */
function describeRow(wrapper, path, choosers) {
    const walk = (el, at) => {
        if (has(el, 'tile-selector')) {
            choosers.push({ path: at, el });
            return { type: 'selector', cid: cidOf(el) };
        }
        if (has(el, 'tile')) return { type: 'tile', id: el.dataset.tileId };
        if (!has(el, 'split-container')) return null;
        const node = { type: 'split', direction: el.dataset.splitDirection || 'horizontal', children: [], panes: [] };
        childPanes(el).forEach((pane) => {
            const child = pane.children[0] ? walk(pane.children[0], at.concat(node.children.length)) : null;
            if (!child) return;
            node.children.push(child);
            node.panes.push({ percentage: shareOf(pane) });
        });
        return node;
    };
    const content = contentOf(wrapper);
    const node = content ? walk(content, path) : null;
    const height = parseFloat(wrapper.style.getPropertyValue('--panel-height'));
    if (node && height > 0) node.height = Math.round(height);
    return node;
}

/**
 * The page's layout as a working tree: rows (chooser rows too), the bottom chooser as the last node, every pane chooser
 * with a `cid` so an operation can name it.
 * @param {HTMLElement} container - the tile container
 * @returns {{hierarchy: Object[], choosers: {path: number[], el: HTMLElement}[], rows: HTMLElement[]}}
 *   rows: the element of each row node, by its index in the hierarchy
 */
export function describe(container) {
    const hierarchy = [];
    const choosers = [];
    const rows = [];
    for (const child of container.children) {
        const wrapper = has(child, 'panel-wrapper');
        const node = wrapper ? describeRow(child, [hierarchy.length], choosers) : buildHierarchy(child);
        if (!node) continue;
        hierarchy.push(node);
        rows.push(child);
    }
    return { hierarchy, choosers, rows };
}

// ---- moving ------------------------------------------------------------------------------------------------------

/** A scroll offset or the focus, kept across an insertBefore (a removal resets both). */
function snapshot(node) {
    const scrolls = [];
    for (const el of [node, ...node.querySelectorAll('*')]) {
        if (el.scrollTop || el.scrollLeft) scrolls.push([el, el.scrollTop, el.scrollLeft]);
    }
    const active = document.activeElement;
    return { scrolls, focus: active && node.contains(active) ? active : null };
}

function restore({ scrolls, focus }) {
    for (const [el, top, left] of scrolls) {
        if (el.scrollTop !== top) el.scrollTop = top;
        if (el.scrollLeft !== left) el.scrollLeft = left;
    }
    if (focus && document.contains(focus) && document.activeElement !== focus) focus.focus({ preventScroll: true });
}

/**
 * Move a node to a parent before a reference node (null: at the end). Element.moveBefore is meant to keep scroll offsets and
 * focus, but a browser that has it does not always (Firefox lost a table's scroll), so what was there is measured first and
 * put back after either way of moving, where it differs.
 */
export function moveNode(node, parent, ref = null) {
    if (node === ref || (node.parentElement === parent && node.nextSibling === ref)) return;
    const saved = snapshot(node);
    let moved = false;
    if (typeof parent.moveBefore === 'function') {
        try { parent.moveBefore(node, ref); moved = true; } catch { /* not movable here: insert it */ }
    }
    if (!moved) parent.insertBefore(node, ref);
    restore(saved);
}

// ---- rows --------------------------------------------------------------------------------------------------------

/**
 * The height a panel without a saved one starts at: the container's visible height between the CSS minimum of a row and
 * DEFAULT_PANEL_HEIGHT; the default when the container has no layout yet.
 */
export function initialPanelHeight(container) {
    const room = container ? container.clientHeight : 0;
    if (!(room > 0)) return DEFAULT_PANEL_HEIGHT;
    return Math.max(360, Math.min(DEFAULT_PANEL_HEIGHT, room));
}

/** The height handle of a row: dragging it sets the row's `--panel-height`. */
function wireRowHandle(handle, wrapper) {
    handle.addEventListener('mousedown', (down) => {
        down.preventDefault();
        const startY = down.clientY;
        const startHeight = wrapper.offsetHeight;
        const move = (e) => {
            e.preventDefault();
            const height = startHeight + e.clientY - startY;
            if (height >= MIN_PANEL_HEIGHT) wrapper.style.setProperty('--panel-height', `${height}px`);
        };
        const up = () => {
            document.removeEventListener('mousemove', move);
            document.removeEventListener('mouseup', up);
            handle.classList.remove('dragging');
        };
        document.addEventListener('mousemove', move);
        document.addEventListener('mouseup', up);
        handle.classList.add('dragging');
    });
}

/**
 * A sized `.panel-wrapper` with its height handle under it: what holds every panel. A saved or dragged height is kept as is
 * (the page scrolls); a row without one starts as tall as the window shows.
 * @param {HTMLElement} container - the tile container
 * @param {?HTMLElement} before - insert before this element; null appends
 * @param {number} [height] - px; initialPanelHeight when missing
 * @returns {HTMLElement} the wrapper, empty
 */
export function panelWrapper(container, before, height) {
    const wrapper = document.createElement('div');
    wrapper.className = 'panel-wrapper';
    wrapper.style.setProperty('--panel-height', `${height > 0 ? height : initialPanelHeight(container)}px`);
    wrapper.dataset.panelWrapper = 'true';
    const handle = document.createElement('div');
    handle.className = 'split-handle horizontal';
    handle.dataset.panelHandle = 'true';
    handle.dataset.isPanelHeightHandle = 'true';
    container.insertBefore(wrapper, before);
    container.insertBefore(handle, before);
    wireRowHandle(handle, wrapper);
    wrapper.dataset.resizeHandle = true;
    return wrapper;
}

// ---- split handles -----------------------------------------------------------------------------------------------

/**
 * One listener for every split handle, wired on `root` once. A press on a handle between two panes moves those two: their
 * combined share stays, every other pane keeps its share and its pixels. The travel is clamped so neither pane goes under
 * the minimum (a pane already under it is not shrunk further, and may grow). A pane goes no lower than its content either:
 * the shares kept are those the panes stand at, and the ones from before where nothing moved.
 * @param {Document|HTMLElement} root
 */
export function installSplitDrag(root) {
    root.addEventListener('mousedown', (down) => {
        const handle = down.target instanceof Element ? down.target.closest('.split-handle') : null;
        const split = handle && handle.parentElement;
        if (!has(split, 'split-container') || isPanelHandle(handle)) return;
        const before = handle.previousElementSibling;
        const after = handle.nextElementSibling;
        if (!has(before, 'split-pane') || !has(after, 'split-pane')) return;
        down.preventDefault();
        const row = split.dataset.splitDirection !== 'vertical';
        const size = (el) => (row ? el.offsetWidth : el.offsetHeight);
        const floor = row ? MIN_PANE_ROW_PX : MIN_PANE_STACK_PX;
        const a0 = size(before);
        const b0 = size(after);
        const shares = [shareOf(before), shareOf(after)];
        const pair = shares[0] + shares[1];
        const from = row ? down.clientX : down.clientY;
        handle.classList.add('dragging');
        const move = (e) => {
            e.preventDefault();
            const travel = Math.min(b0 - Math.min(floor, b0), Math.max(Math.min(floor, a0) - a0, (row ? e.clientX : e.clientY) - from));
            const first = pair * (a0 + travel) / (a0 + b0);
            before.style.flex = `${first}`;
            after.style.flex = `${pair - first}`;
            const a = size(before);
            const b = size(after);
            let kept = first;
            if (a === a0 && b === b0) kept = shares[0];
            else if (Math.abs(a - a0 - travel) > 1) kept = pair * a / (a + b);
            before.dataset.flexPercentage = kept;
            after.dataset.flexPercentage = kept === shares[0] ? shares[1] : pair - kept;
        };
        const up = () => {
            document.removeEventListener('mousemove', move);
            document.removeEventListener('mouseup', up);
            handle.classList.remove('dragging');
            for (const pane of [before, after]) pane.style.flex = `${shareOf(pane)}`;
        };
        document.addEventListener('mousemove', move);
        document.addEventListener('mouseup', up);
    });
}

// ---- sizes -------------------------------------------------------------------------------------------------------

/** The splits of the rows, in document order. */
function splitsOf(nodes) {
    const out = [];
    const walk = (node) => {
        if (node && node.type === 'split') { out.push(node); (node.children || []).forEach(walk); }
    };
    nodes.forEach(walk);
    return out;
}

/**
 * Pane shares and row heights of a layout, set on the open page: shares ease, rows follow the layout motion. Nothing is done
 * for a part of the page that does not match the layout's shape (the caller rebuilds).
 * @param {HTMLElement} root - the tile container
 * @param {Object[]} hierarchy
 */
export function applySizes(root, hierarchy) {
    const nodes = (hierarchy || []).filter((n) => n && n.type !== 'selector');
    const splits = splitsOf(nodes);
    const containers = [...root.querySelectorAll('.split-container')];
    const changes = [];
    if (containers.length === splits.length) {
        containers.forEach((container, i) => {
            const panes = childPanes(container);
            const shares = splits[i].panes || [];
            if (panes.length !== shares.length) return;
            panes.forEach((pane, k) => {
                const share = shares[k].percentage || 50;
                pane.dataset.flexPercentage = share;
                changes.push([pane, share]);
            });
        });
    }
    const rows = [...root.querySelectorAll(':scope > .panel-wrapper')];
    if (rows.length === nodes.length) {
        LayoutMotion.capture();
        rows.forEach((row, i) => {
            if (nodes[i].height > 0) row.style.setProperty('--panel-height', `${nodes[i].height}px`);
        });
    }
    LayoutMotion.flex(changes);
}

// ---- reconcile ---------------------------------------------------------------------------------------------------

const leafKey = (node) => (node.type === 'tile' ? node.id : `#${node.cid || ''}`);
const firstKey = (node) => (node.type === 'split' ? firstKey(node.children[0]) : leafKey(node));
const shapeKey = (node) => (node.type === 'split' ? [node.direction[0], ...node.children.map(shapeKey)] : leafKey(node));

/** The panels and choosers of the rows, by id and by `cid`: the leaves a reconcile transports. */
function leavesOf(wrappers) {
    const tiles = new Map();
    const choosers = new Map();
    const walk = (el) => {
        if (has(el, 'tile')) { if (el.dataset.tileId) tiles.set(el.dataset.tileId, el); return; }
        if (has(el, 'tile-selector')) { choosers.set(cidOf(el), el); return; }
        [...el.children].forEach(walk);
    };
    wrappers.forEach((w) => [...w.children].forEach(walk));
    return { tiles, choosers };
}

function splitContainer(direction) {
    const el = document.createElement('div');
    el.className = `split-container split-${direction}`;
    el.style.flexDirection = direction === 'vertical' ? 'column' : 'row';
    el.dataset.splitDirection = direction;
    return el;
}

function splitPane(share, controlsVisible) {
    const pane = document.createElement('div');
    pane.className = 'split-pane';
    pane.style.flex = `${share}`;
    pane.dataset.flexPercentage = share;
    if (controlsVisible !== undefined) pane.dataset.controlsVisible = controlsVisible;
    return pane;
}

function splitHandle(direction) {
    const handle = document.createElement('div');
    handle.className = `split-handle ${direction === 'vertical' ? 'horizontal' : 'vertical'}`;
    handle.dataset.isSplitHandle = 'true';
    return handle;
}

/** The shares of a row set on the elements it already has (the shape is the same). */
function sizeContent(el, node) {
    if (node.type !== 'split' || !has(el, 'split-container')) return;
    childPanes(el).forEach((pane, k) => {
        const share = node.panes && node.panes[k] ? node.panes[k].percentage : 100 / node.children.length;
        if (parseFloat(pane.dataset.flexPercentage) !== share) {
            pane.style.flex = `${share}`;
            pane.dataset.flexPercentage = share;
        }
        if (pane.children[0]) sizeContent(pane.children[0], node.children[k]);
    });
}

/**
 * Make the page show a hierarchy. Panels and choosers on the page are moved into it, never built again; a row whose
 * arrangement did not change is not touched (its shares and height are set in place); a row with the same first panel is
 * reused and its inside rebuilt; the others are new. What the hierarchy does not hold goes.
 *
 * @param {HTMLElement} container - the tile container; its bottom chooser and anything else that is not a row stay
 * @param {Object[]} hierarchy - the layout (rows; a final chooser is the bottom chooser and not built here)
 * @param {{makeTile: function(string): HTMLElement, makeChooser: function(HTMLElement): void}} make
 *   makeTile builds the element of a panel not on the page; makeChooser(parent) appends a new pane chooser to `parent`
 * @returns {{placed: Map<Object, HTMLElement>}} for each leaf node of a row that was built, the element it now sits in
 *   (its pane, or its row's wrapper)
 */
export function reconcile(container, hierarchy, { makeTile, makeChooser }) {
    const nodes = hierarchy.slice();
    if (nodes.length && nodes[nodes.length - 1].type === 'selector') nodes.pop();
    const old = [...container.children].filter((c) => has(c, 'panel-wrapper'));
    const handleOf = (w) => (isPanelHandle(w.nextElementSibling) ? w.nextElementSibling : null);
    const described = old.map((w) => describeRow(w, [0], []));
    const leaves = leavesOf(old);

    // which old row each wanted row becomes: the same arrangement first, then the same first panel
    const taken = new Set();
    const plan = nodes.map(() => null);
    const claim = (r, test, kept) => {
        const at = described.findIndex((d, i) => !taken.has(i) && d && test(d));
        if (at >= 0) { taken.add(at); plan[r] = { wrapper: old[at], kept }; }
    };
    nodes.forEach((node, r) => {
        const key = JSON.stringify(shapeKey(node));
        claim(r, (d) => JSON.stringify(shapeKey(d)) === key, true);
    });
    nodes.forEach((node, r) => {
        if (!plan[r]) claim(r, (d) => firstKey(d) === firstKey(node), false);
    });
    const dead = new Set();
    old.forEach((w, i) => {
        if (taken.has(i)) return;
        dead.add(w);
        const handle = handleOf(w);
        if (handle) dead.add(handle);
    });

    const placed = new Map();
    const place = (el, parent, node) => {
        if (el.parentElement) moveNode(el, parent, null);
        else parent.appendChild(el);
        if (node.type === 'tile') {
            el.style.width = '100%';
            if (has(parent, 'split-pane')) el.dataset.isInSplitPane = 'true';
            else delete el.dataset.isInSplitPane;
        }
        placed.set(node, parent);
    };
    const fill = (node, parent) => {
        if (node.type === 'split') {
            const el = splitContainer(node.direction);
            parent.appendChild(el);          // connected before anything moves into it
            node.children.forEach((child, k) => {
                if (k > 0) el.appendChild(splitHandle(node.direction));
                const share = node.panes && node.panes[k] ? node.panes[k].percentage : 100 / node.children.length;
                const pane = splitPane(share, node.panes && node.panes[k] ? node.panes[k].controlsVisible : undefined);
                el.appendChild(pane);
                fill(child, pane);
            });
        } else if (node.type === 'tile') {
            place(leaves.tiles.get(node.id) || makeTile(node.id), parent, node);
        } else if (node.cid && leaves.choosers.has(node.cid)) {
            place(leaves.choosers.get(node.cid), parent, node);
        } else {
            makeChooser(parent);
            placed.set(node, parent);
        }
    };

    let prev = null;
    nodes.forEach((node, r) => {
        let before = prev ? prev.nextElementSibling : container.firstElementChild;
        while (before && dead.has(before)) before = before.nextElementSibling;
        let wrapper;
        let handle;
        if (plan[r]) {
            wrapper = plan[r].wrapper;
            handle = handleOf(wrapper);
            if (wrapper !== before) {
                moveNode(wrapper, container, before);
                if (handle) moveNode(handle, container, before);
            }
        } else {
            wrapper = panelWrapper(container, before, node.height);
            handle = handleOf(wrapper);
        }
        if (node.height > 0 && wrapper.style.getPropertyValue('--panel-height') !== `${node.height}px`) {
            wrapper.style.setProperty('--panel-height', `${node.height}px`);
        }
        if (plan[r] && plan[r].kept) {
            sizeContent(contentOf(wrapper), node);
        } else {
            const content = [...wrapper.children];
            fill(node, wrapper);
            content.forEach((c) => { if (c.parentElement === wrapper) wrapper.removeChild(c); });
        }
        if (node.type === 'tile') wrapper.dataset.wrapperId = node.id;
        else delete wrapper.dataset.wrapperId;
        prev = handle || wrapper;
    });
    dead.forEach((el) => el.parentElement && el.parentElement.removeChild(el));
    return { placed };
}
