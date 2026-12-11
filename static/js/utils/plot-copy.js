// The Copy of each plot panel, reachable by its tile: the shortcut copies a plot without importing any panel.
// Keyed by panel id (the tile's data-tile-id), so a panel may register before its graph exists.

const _copies = new Map();

/**
 * Register what Export's Copy does for a panel (the button and the key then run this one function).
 * @param {string|number} panelId
 * @param {function(): (Promise<boolean>|false)} start  starts the copy; false at once when there is nothing drawn to copy
 * @returns {function(): (Promise<boolean>|false)}  the registered Copy: one copy at a time, a second call while one runs
 *   gets the running one. `copy.other(start2)` is another Copy of the same panel (Copy at export size) that shares that one-at-a-time rule.
 */
export function registerPlotCopy(panelId, start) {
  let running = null;
  const run = (go) => {
    if (running) return running;
    const done = go();
    if (!done) return false;
    running = Promise.resolve(done).finally(() => { running = null; });
    return running;
  };
  const copy = () => run(start);
  copy.other = (go) => () => run(go);
  _copies.set(String(panelId), copy);
  return copy;
}

/** Take a panel's Copy away (the panel is gone). */
export function unregisterPlotCopy(panelId) { _copies.delete(String(panelId)); }

/**
 * The registered Copy of a tile, or null for a tile with none (a table, Cell Grouping, the chooser) or no tile.
 * @param {?Element} tile
 * @returns {?function(): (Promise<boolean>|false)}
 */
// export-unused-ok: consumed by app/copy-controls.js, the Ctrl/Cmd+C key (next commit)
export function plotCopyOf(tile) {
  const id = tile && tile.dataset ? tile.dataset.tileId : null;
  return id == null ? null : (_copies.get(String(id)) || null);
}

/** Whether the keys are Mac's (⌘ rather than Ctrl). */
const onMac = () => /Mac|iPod|iPhone|iPad/.test(navigator.platform);

/** The tooltip and the aria-keyshortcuts of the Copy button, which say the key. */
export function copyKeyHint() {
  const mac = onMac();
  return { title: `Copy the plot as an image, as big as it is on screen (${mac ? '⌘C' : 'Ctrl+C'} with the pointer over the plot)`, keys: mac ? 'Meta+C' : 'Control+C' };
}
