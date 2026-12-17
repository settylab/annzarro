/**
 * The desktop shell's decisions as pure functions (no Electron, no disk), so
 * annzarro/tests/js/desktop-shell.test.mjs can test them. main.js, windows.js
 * and dataset-open.js do the I/O around them.
 *
 *   - samePath        whether two dataset paths name the same place
 *   - routeOpen       which window a dataset from outside opens in
 *   - cascadePosition where a new window goes, beside the one it was made from
 *
 * Later steps add the menu template, the lifecycle rules and the tray here.
 */
'use strict';

/** Pixels a new window sits right of and below the window it was made from. */
const CASCADE_OFFSET_PX = 24;

/**
 * A comparable form of a local path: one separator, no trailing separator (the root keeps its own),
 * and lower case on Windows, whose file names ignore case. macOS volumes can be case-sensitive, so
 * there a different case is a different dataset: a wrong "same" would focus the wrong window.
 */
function normalisePath(p, platform) {
    let s = String(p || '');
    if (platform === 'win32') s = s.replace(/\\/g, '/').toLowerCase();
    if (s.length > 1) s = s.replace(/\/+$/, '') || '/';
    return s;
}

/** Whether two dataset paths (or addresses) name the same place. */
function samePath(a, b, platform) {
    if (!a || !b) return false;
    return normalisePath(a, platform) === normalisePath(b, platform);
}

/**
 * Where a dataset that comes from outside (a double click, argv, a second launch, Open Recent, the Dock's
 * recent list) opens. In order:
 *   1. a window that already has this dataset: focus it;
 *   2. else the target window if it shows no dataset (Welcome): open it there;
 *   3. else a new window.
 * `windows` is [{id, dataset}] (dataset: the path or address the window shows, or a falsy value for
 * Welcome); `targetId` the window menu commands act on, if any. Resolves to
 * {action: 'focus' | 'use', id} or {action: 'new'}.
 * File > Open and a drop do not come here: they replace the dataset of their own window.
 */
function routeOpen({ windows, targetId, path, platform }) {
    const list = Array.isArray(windows) ? windows : [];
    const has = list.find((w) => w && w.dataset && samePath(w.dataset, path, platform));
    if (has) return { action: 'focus', id: has.id };
    const target = list.find((w) => w && w.id === targetId);
    if (target && !target.dataset) return { action: 'use', id: target.id };
    return { action: 'new' };
}

/**
 * The top left corner of a new window made from one at `from` ({x, y} or null for the first window).
 * It sits CASCADE_OFFSET_PX right and below; a window that would run past the work area of its screen
 * (`area` {x, y, width, height}, `size` {width, height}) starts again at the area's corner. Resolves to
 * {x, y}, or {} when there is nothing to offset from (the system places the window).
 */
function cascadePosition(from, area, size) {
    if (!from || !Number.isFinite(from.x) || !Number.isFinite(from.y)) return {};
    let x = from.x + CASCADE_OFFSET_PX;
    let y = from.y + CASCADE_OFFSET_PX;
    if (area && size) {
        if (x + size.width > area.x + area.width || y + size.height > area.y + area.height) {
            x = area.x + CASCADE_OFFSET_PX;
            y = area.y + CASCADE_OFFSET_PX;
        }
    }
    return { x, y };
}

module.exports = { CASCADE_OFFSET_PX, normalisePath, samePath, routeOpen, cascadePosition };
