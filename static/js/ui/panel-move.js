/**
 * Moving a panel to another place in the layout: one mode with three ways in.
 *
 *  - drag: press the grip in a panel's header (or the free part of the header) and move; release to drop;
 *  - click: click the grip (no drag), move the pointer, click to drop; every step is a click (WCAG 2.5.7);
 *  - keyboard: `m` (the panel under the pointer, else the one with the focus, else the one nearest the middle)
 *    or Enter / Space on the grip; arrows choose a place, Enter or Space drops.
 *
 * Escape ends any of them. Nothing in the layout changes until the drop: the panel is veiled, one rounded
 * rectangle shows where it would land (ui/drop-preview.js) and the drop is one synchronous step
 * (ui/tile-place.js). Which places exist, and which drop changes nothing, is utils/drop-zones.js and
 * utils/layout-tree.js; this file wires pointer, keys and the page to them.
 *
 * Listeners are delegated on the document, so they survive a layout restore, which builds every tile again.
 */
import { zoneAt, allZones, nextZone, describeZone } from '../utils/drop-zones.js';
import { placeTile, arrangementKey } from '../utils/layout-tree.js';
import { installPanelTarget } from '../utils/panel-target.js';
import { createDropPreview, announce } from './drop-preview.js';
import { describeLayout, placeTileInDom } from './tile-place.js';
import { installTileMoreMenu } from './tile-more-menu.js';

const MOUSE_THRESHOLD = 6;      // px before a press on the grip is a drag
const TOUCH_THRESHOLD = 10;
const EDGE_PX = 56;             // auto-scroll starts this close to the container's top or bottom edge
const MAX_SCROLL_PX_S = 900;
const GRIP = '.tile-move-grip';
const EDITABLE = 'input, textarea, select, [contenteditable=""], [contenteditable="true"]';
const ARROWS = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };

const tileOf = (el) => (el && el.closest ? el.closest('.tile:not(.tile-selector)') : null);
const titleOf = (tile) => { const t = tile.querySelector('.tile-title'); return (t && t.value) || tile.dataset.tileId; };

/**
 * @param {Object} deps
 * @param {HTMLElement} deps.container - the tile container (the scroller)
 * @param {function(string): boolean} deps.reveal - scroll a panel into view and pulse it (PanelManager.revealPanel)
 * @returns {{move: function(string, Object): boolean, cancel: function(): void, active: function(): boolean}}
 */
export function installPanelMove({ container, reveal }) {
    installTileMoreMenu();
    const targetTile = installPanelTarget();
    let press = null;        // a press on the grip or the header that may become a drag: {tile, grip, x, y, id, threshold}
    let mode = null;         // the move on screen
    let afterDrop = false;       // the pointer just ended a drag: the click the browser sends next is not the user's (any later pointer event says there is none)
    let spaceDrop = false;        // Space dropped the panel: the click it makes on its release, on the grip, is not the user's
    let ignoreClick = false; // the click that follows the press that started click mode

    // ---- the move on screen --------------------------------------------------------------------------------

    /** A tile's rectangle, whether it is a row by itself (and which), and the split around it with its panes' rectangles. */
    function tileTarget(el, layout, rectOf) {
        const target = { id: el.dataset.tileId, ...rectOf(el) };
        const pane = el.parentElement;
        const split = pane && pane.classList.contains('split-pane') ? pane.parentElement : null;
        if (!split) return { ...target, full: true, rowIndex: layout.rows.indexOf(el.closest('.panel-wrapper')) };
        const panes = [...split.children].filter((c) => c.classList.contains('split-pane'));
        const gap = [...split.children].find((c) => c.classList.contains('split-handle'));
        const thick = gap ? gap.getBoundingClientRect()[split.dataset.splitDirection === 'vertical' ? 'height' : 'width'] : 0;
        return {
            ...target,
            group: {
                ...rectOf(split), direction: split.dataset.splitDirection || 'horizontal', count: panes.length, gap: thick,
                panes: panes.map((p) => ({ id: p.children[0] && p.children[0].classList.contains('tile') ? p.children[0].dataset.tileId : null, ...rectOf(p) }))
            }
        };
    }

    function measure() {
        const layout = describeLayout(container);
        const box = container.getBoundingClientRect();
        const top = container.scrollTop;
        const rectOf = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, top: r.top - box.top + top, width: r.width, height: r.height }; };
        const last = layout.hierarchy[layout.hierarchy.length - 1];
        const count = last && last.type === 'selector' ? layout.hierarchy.length - 1 : layout.hierarchy.length;
        const targets = {
            bounds: { left: box.left, top: 0, width: box.width, height: container.scrollHeight },
            rows: layout.rows.slice(0, count).map((el, index) => ({ index, ...rectOf(el) })),
            tiles: [...container.querySelectorAll('.panel-wrapper .tile:not(.tile-selector)')].map((el) => tileTarget(el, layout, rectOf)),
            choosers: layout.choosers.map(({ path, el }) => ({ path, ...rectOf(el) })),
            bottom: count < layout.rows.length ? rectOf(layout.rows[count]) : null
        };
        return { layout, targets, size: `${container.scrollHeight}x${container.clientWidth}` };
    }

    function start(tile, how, point) {
        if (mode) cancel();
        const id = tile.dataset.tileId;
        const measured = measure();
        const preview = createDropPreview();
        mode = {
            tile, id, how, preview, point: point || null, zone: null, zones: null, key: measured.size,
            ...measured, start: arrangementKey(measured.layout.hierarchy), allowedCache: new Map(),
            raf: 0, last: performance.now()
        };
        tile.classList.add('is-moving');
        document.body.classList.add('az-panel-moving');
        document.body.dataset.moveMode = how;
        mode.raf = requestAnimationFrame(frame);
        if (how === 'key') announce(`Moving ${titleOf(tile)}. Arrow keys choose a place, Enter drops, Escape cancels.`);
        else if (how === 'click') announce(`Moving ${titleOf(tile)}. Click a place to drop it, Escape cancels.`);
        if (point) { preview.chip(titleOf(tile), point); evaluate(); }
    }

    function end() {
        if (!mode) return null;
        const finished = mode;
        mode = null;
        cancelAnimationFrame(finished.raf);
        finished.tile.classList.remove('is-moving');
        document.body.classList.remove('az-panel-moving');
        delete document.body.dataset.moveMode;
        finished.preview.chip(null, null);
        finished.preview.hide({ now: true });
        finished.preview.destroy();
        return finished;
    }

    function cancel(say = 'Move canceled.') {
        const finished = end();
        if (finished) announce(say);
        return !!finished;
    }

    /** Whether dropping at a place changes anything: the pure tree decides, once per place. */
    function allowed(place) {
        const key = JSON.stringify(place);
        if (!mode.allowedCache.has(key)) mode.allowedCache.set(key, placeTile(mode.layout.hierarchy, mode.id, place) !== null);
        return mode.allowedCache.get(key);
    }

    function show(zone) {
        const box = container.getBoundingClientRect();
        const r = zone.rect;
        const top = r.top - container.scrollTop + box.top;
        // clipped to what the container shows: under the app header there is no place
        const left = Math.max(r.left, box.left);
        const clipTop = Math.max(top, box.top);
        const right = Math.min(r.left + r.width, box.right);
        const bottom = Math.min(top + r.height, box.bottom);
        if (right <= left || bottom <= clipTop) { mode.preview.hide(); return; }
        mode.preview.show({ left, top: clipTop, width: right - left, height: bottom - clipTop }, { bar: zone.bar, key: zone.key });
    }

    /** The zone under the pointer now; the preview follows. */
    function evaluate() {
        if (!mode || !mode.point) return;
        const box = container.getBoundingClientRect();
        const { x, y } = mode.point;
        const over = x >= box.left && x < box.right && y >= box.top && y < box.bottom;
        const zone = over
            ? zoneAt({ x, y: y - box.top + container.scrollTop }, mode.targets, { sourceId: mode.id, prev: mode.zone, allowed })
            : null;
        setZone(zone);
    }

    function setZone(zone) {
        const was = mode.zone;
        mode.zone = zone;
        if (!zone) { mode.preview.hide(); }
        else show(zone);
        if (mode.how !== 'drag' && (zone ? !was || was.key !== zone.key : !!was)) {
            announce(zone ? describeZone(zone, titles(), mode.targets.rows.length) : 'No place there');
        }
    }

    function titles() {
        const out = {};
        for (const el of container.querySelectorAll('.tile:not(.tile-selector)')) out[el.dataset.tileId] = titleOf(el);
        return out;
    }

    /** Once a frame: the panel is still there, the container scrolls near its edge, the layout is measured again if it grew. */
    function frame(now) {
        if (!mode) return;
        const m = mode;
        if (!container.contains(m.tile)) { cancel('Move canceled: the panel is gone.'); return; }
        const dt = Math.min(64, Math.max(0, now - m.last)) / 1000;      // a frame's time is its beginning: the first one can lie before the move's
        m.last = now;
        let changed = false;
        if (m.point) {
            const box = container.getBoundingClientRect();
            const near = m.point.y - box.top < EDGE_PX ? -(EDGE_PX - (m.point.y - box.top)) : box.bottom - m.point.y < EDGE_PX ? EDGE_PX - (box.bottom - m.point.y) : 0;
            if (near && m.point.x >= box.left && m.point.x < box.right) {
                const before = container.scrollTop;
                container.scrollTop += Math.sign(near) * Math.min(1, Math.abs(near) / EDGE_PX) * MAX_SCROLL_PX_S * dt;
                changed = container.scrollTop !== before;
            }
        }
        const size = `${container.scrollHeight}x${container.clientWidth}`;
        if (size !== m.key) {
            // rows grew or shrank (a load finished, the window changed): measure again, keep the zone if it still is one
            m.key = size;
            Object.assign(m, measure(), { key: size });
            m.zones = null;
            changed = true;
        }
        if (changed) { if (m.how === 'key') { if (m.zone) show(m.zone); } else evaluate(); }
        m.raf = requestAnimationFrame(frame);
    }

    // ---- the drop ------------------------------------------------------------------------------------------

    /**
     * Put a tile at a place now, if that changes anything. One synchronous step. Used by the three ways of
     * moving and by anything else that asks (a tool for an agent).
     * @param {string} id - panel id
     * @param {Object} place - {beside, side} | {replace: path} | {row: index}
     * @returns {boolean} whether the panel moved
     */
    function move(id, place) {
        const tile = container.querySelector(`.tile[data-tile-id="${CSS.escape(String(id))}"]:not(.tile-selector)`);
        if (!tile) return false;
        const layout = describeLayout(container);
        const after = placeTile(layout.hierarchy, id, place);
        if (!after) return false;
        const grip = tile.querySelector(GRIP);
        if (!placeTileInDom(container, tile, place, layout)) return false;
        reveal(id);
        if (grip) grip.focus({ preventScroll: true });
        return true;
    }

    function drop() {
        const m = mode;
        if (!m) return;
        const zone = m.zone;
        const unchanged = arrangementKey(describeLayout(container).hierarchy) === m.start;
        const say = zone ? describeZone(zone, titles(), m.targets.rows.length) : '';
        const name = titleOf(m.tile);
        end();
        if (!zone) { announce('Move canceled.'); return; }
        if (!unchanged) { announce('The layout changed. Move canceled.'); return; }
        announce(move(m.id, zone.place) ? `Moved ${name}. ${say}.` : 'Move canceled.');
    }

    // ---- pointer -------------------------------------------------------------------------------------------

    document.addEventListener('pointerdown', (e) => {
        afterDrop = false;
        if (mode) {
            ignoreClick = false;
            // a second pointer or another button ends a drag; in click mode every press is the user's choice of place
            if (mode.how === 'drag' && (!e.isPrimary || e.button !== 0)) { cancel(); return; }
            if (mode.how !== 'drag') { e.preventDefault(); e.stopPropagation(); }
            return;
        }
        if (e.button !== 0 || !e.isPrimary) return;
        const target = e.target instanceof Element ? e.target : null;
        const grip = target && target.closest(GRIP);
        const header = target && target.closest('.tile-header');
        if (!grip && !(header && !target.closest('button, input, select, textarea, a, [role="button"]'))) return;
        const tile = tileOf(target);
        if (!tile || !tile.dataset.tileId) return;
        press = {
            tile, grip: !!grip, x: e.clientX, y: e.clientY, id: e.pointerId,
            threshold: e.pointerType === 'mouse' ? MOUSE_THRESHOLD : TOUCH_THRESHOLD, el: grip || header
        };
        try { press.el.setPointerCapture(e.pointerId); } catch { /* the browser may refuse: the document still sees the moves */ }
        // text selection and the focus ring do not start under a drag
        if (!grip) e.preventDefault();
    }, true);

    document.addEventListener('pointermove', (e) => {
        afterDrop = false;
        if (press && e.pointerId === press.id && !mode) {
            if (Math.hypot(e.clientX - press.x, e.clientY - press.y) >= press.threshold) {
                const { tile } = press;
                press = null;
                start(tile, 'drag', { x: e.clientX, y: e.clientY });
                mode.pointerId = e.pointerId;
            }
            return;
        }
        if (!mode || mode.how === 'key') return;
        if (mode.how === 'drag' && e.pointerId !== mode.pointerId) return;
        mode.point = { x: e.clientX, y: e.clientY };
        mode.preview.chip(titleOf(mode.tile), mode.point);
        evaluate();
    }, true);

    document.addEventListener('pointerup', (e) => {
        if (mode && mode.how === 'drag' && e.pointerId === mode.pointerId) {
            mode.point = { x: e.clientX, y: e.clientY };
            evaluate();
            afterDrop = true;
            press = null;
            drop();
            return;
        }
        if (mode && mode.how === 'click') { e.preventDefault(); e.stopPropagation(); return; }
        if (press && e.pointerId === press.id) {
            const { tile, grip } = press;
            press = null;
            // released on the grip it was pressed on, without a drag: the panel is picked up
            const stillOnGrip = grip && e.target instanceof Element && e.target.closest(GRIP);
            if (stillOnGrip) { ignoreClick = true; start(tile, 'click', { x: e.clientX, y: e.clientY }); }
        }
    }, true);

    document.addEventListener('pointercancel', (e) => {
        if (press && e.pointerId === press.id) press = null;
        if (mode && mode.how !== 'key') cancel();
    }, true);

    document.addEventListener('click', (e) => {
        const grip = e.target instanceof Element ? e.target.closest(GRIP) : null;
        // the click that comes with the pointerup of a drag, before any other pointer event; or the one Space makes on its release
        if (afterDrop || (e.detail === 0 && grip && spaceDrop)) {
            afterDrop = false;
            spaceDrop = false;
            e.preventDefault();
            e.stopPropagation();
            return;
        }
        if (ignoreClick) { ignoreClick = false; if (mode && mode.how === 'click') { e.preventDefault(); e.stopPropagation(); return; } }
        if (mode && mode.how === 'click') {
            e.preventDefault();
            e.stopPropagation();
            mode.point = { x: e.clientX, y: e.clientY };
            if (grip && tileOf(grip) === mode.tile) { cancel(); return; }
            evaluate();
            drop();
            return;
        }
        if (mode) { if (grip) { e.preventDefault(); e.stopPropagation(); } return; }
        // Enter or Space on the grip: a click with no pointer
        if (grip && e.detail === 0) {
            e.preventDefault();
            const tile = tileOf(grip);
            if (tile) start(tile, 'key', null);
        }
    }, true);

    // ---- keys ----------------------------------------------------------------------------------------------

    document.addEventListener('keydown', (e) => {
        if (e.key !== ' ') spaceDrop = false;
        if (!mode) {
            if (e.key !== 'm' || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.repeat || e.defaultPrevented) return;
            if (e.buttons || (e.target instanceof Element && e.target.closest(EDITABLE))) return;
            if (document.querySelector('.modal.show, [data-popover]') || (e.target instanceof Element && e.target.closest('[role="dialog"], [role="menu"]'))) return;
            const tile = targetTile();
            if (!tile || !tile.dataset.tileId) return;
            e.preventDefault();
            start(tile, 'key', null);
            return;
        }
        const swallow = () => { e.preventDefault(); e.stopPropagation(); };
        if (e.key === 'Escape') { swallow(); cancel(); return; }
        if (mode.how !== 'key') { if (e.key === 'Tab') swallow(); return; }
        if (e.key === 'Tab') { swallow(); return; }
        if (e.key === 'Enter' || e.key === ' ') {
            swallow();
            if (e.repeat) return;
            if (!mode.zone) { announce('Choose a place with the arrow keys first.'); return; }
            spaceDrop = e.key === ' ';    // (Enter's click comes with the key, and its default is prevented here)
            drop();
            return;
        }
        const arrow = ARROWS[e.key];
        if (!arrow || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
        swallow();
        if (!mode.zones) mode.zones = allZones(mode.targets, { sourceId: mode.id, allowed });
        const box = container.getBoundingClientRect();
        const own = mode.tile.getBoundingClientRect();
        const from = { left: own.left, top: own.top - box.top + container.scrollTop, width: own.width, height: own.height };
        const zone = nextZone(mode.zones, mode.zone, from, arrow);
        if (!zone) { announce(`No place ${arrow === 'up' || arrow === 'down' ? arrow : `to the ${arrow}`}.`); return; }
        // the container scrolls to show it before the rectangle is placed
        const r = zone.rect;
        const margin = 40;
        if (r.top - margin < container.scrollTop) container.scrollTop = Math.max(0, r.top - margin);
        else if (r.top + r.height + margin > container.scrollTop + container.clientHeight) container.scrollTop = r.top + r.height + margin - container.clientHeight;
        setZone(zone);
    }, true);

    // ---- anything else that ends it ------------------------------------------------------------------------

    window.addEventListener('blur', () => { if (mode) cancel(); });
    window.addEventListener('popstate', () => { if (mode) cancel('Move canceled.'); });
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden' && mode) cancel(); });
    container.addEventListener('scroll', () => { if (mode && mode.how !== 'key' && mode.point) evaluate(); }, { passive: true });

    return { move, cancel: () => cancel(), active: () => !!mode };
}
