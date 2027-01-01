/**
 * Whether an open table is on screen, or a plot that depends on it is, and who is told when that changes: a score of a table is computed
 * only while somebody can see it (table-columns.js).
 */
import { usersOf } from '../../utils/panel-references.js';
import { everythingSeen } from '../../utils/host-binding.js';

const tileOf = (id) => document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"]`);

/** Whether a table's tile is in view: a score is computed for a table nobody can see only when nothing else is waiting. */
export function tileOnScreen(id) {
    if (typeof document === 'undefined') return false;
    const tile = tileOf(id);
    if (!tile) return false;
    const r = tile.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0
        && r.top < window.innerHeight && r.left < window.innerWidth;
}

/** The panels computed from `id`, at any distance. */
function dependantsOf(id, found = new Set()) {
    for (const { panelId } of usersOf(id)) if (!found.has(panelId)) { found.add(panelId); dependantsOf(panelId, found); }
    return found;
}

/** Whether somebody sees a panel computed from `id`: a plot colored by a grouping of the table too, wherever the grouping is. Always in a headless export. */
export const dependantSeen = (id) => everythingSeen() || [...dependantsOf(id)].some(tileOnScreen);

/**
 * Whether a score of an open table is wanted now. One its filter reads decides which rows the table has, so it is wanted for every
 * plot on screen that depends on the table, wherever the table itself is scrolled to, and always in a headless export.
 */
export function isWanted(entry) {
    return tileOnScreen(entry.tableId) || (!!entry.filters && dependantSeen(entry.tableId));
}

/** tableId -> {open, observer, tile, tries, timer}: what tells the scores of a table that its tile, or a plot that depends on it, came on screen. */
const WATCHED = new Map();

/**
 * A score a table shows is computed only for a table on screen (`visible`), which is asked when the job is pumped:
 * nothing started it when the table later came into view (scrolled to, a panel above it closed, the tile resized),
 * so its column said "Computing" for good. One observer per table pokes the scores' stores when its tile comes or goes, or a
 * plot that depends on it (`watchDependants`): a closed table (`open` false) has these alone.
 */
export function watchTile(tableId, seen, open = true) {
    const had = WATCHED.get(tableId);
    if (typeof IntersectionObserver === 'undefined' || (had && had.open === open && (had.tile ? had.tile === tileOf(tableId) : had.timer || !open))) return;
    unwatchTile(tableId);                 // its tile is gone (the table was closed), or did not come in time
    const observer = new IntersectionObserver(() => {
        seen(tableId);
    }, { threshold: [0, 0.0001] });          // a tile that only touches the window's edge is not in view (tileOnScreen): coming in from there is told too
    const watch = { open, observer, tile: null, tries: 0, timer: null };
    WATCHED.set(tableId, watch);
    const attach = () => {
        watch.timer = null;
        if (WATCHED.get(tableId) !== watch) return;
        const tile = tileOf(tableId);
        if (!tile) {
            // the tile is not built yet (the panel is still being made): look again a few times
            if (++watch.tries < 40) watch.timer = setTimeout(attach, 250);
            return;
        }
        watch.tile = tile;
        observer.observe(tile);
        watchDependants(tableId);
    };
    if (open) attach();
}

/** A plot that waits for the table may come on screen before the table does: its tile is watched too, and the score is started then. */
export function watchDependants(tableId) {
    const watch = WATCHED.get(tableId);
    if (!watch) return;
    for (const id of dependantsOf(tableId)) {
        const tile = tileOf(id);
        if (tile) watch.observer.observe(tile);
    }
}

export function unwatchTile(tableId) {
    const watch = WATCHED.get(tableId);
    if (!watch) return;
    WATCHED.delete(tableId);
    if (watch.timer) clearTimeout(watch.timer);
    watch.observer.disconnect();
}
