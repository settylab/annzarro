// The Copy of each plot panel, reachable by its tile: the shortcut copies a plot without importing any panel.
// Keyed by panel id (the tile's data-tile-id), so a panel may register before its graph exists.
import { notFinal } from './load-scope.js';
import { notify } from './notify.js';

const _copies = new Map();

/** An image's own layout of the plot on screen: its notice shown or hidden, and room for it (panel-surface.js exportWithCoverage). */
const forItsNotice = (keys) => Object.keys(keys || {}).some((key) => /^annotations\[\d+\]\.visible$/.test(key))
  && Object.keys(keys).every((key) => /^(annotations\[\d+\]\.(visible|text)|margin\.t)$/.test(key));

/**
 * Watch whether a plot stays as it is. What cannot be told counts as changed: a drawing nothing accounts for, and a plot drawn anew from nothing, which
 * drops who listens to it.
 * @param {function(): ?HTMLElement} graph
 * @returns {{same: function(): boolean, end: function()}}
 */
function watch(graph) {
  const gd = graph(), events = gd && gd._ev;
  if (!events) return { same: () => false, end() {} };
  let changed = false, drawn = 0;      // drawings nothing has accounted for yet
  const change = () => { changed = true; };
  const heard = { plotly_afterplot: () => { drawn += 1; }, plotly_relayout: (keys) => { if (forItsNotice(keys)) drawn = Math.max(0, drawn - 1); else change(); },
    plotly_relayouting: change, plotly_restyle: change, plotly_update: change, plotly_react: change, plotly_redraw: change };
  for (const [name, run] of Object.entries(heard)) events.on(name, run);
  return {
    same: () => !changed && !drawn && graph() === gd && gd._ev === events && !notFinal(gd),
    end() { for (const [name, run] of Object.entries(heard)) events.removeListener(name, run); },
  };
}

/**
 * Register what Export's Copy does for a panel (the button and the key then run this one function).
 * @param {string|number} panelId
 * @param {function(): (Promise<boolean>|false)} start  starts the copy; false at once when there is nothing drawn to copy
 * @param {function(): ?HTMLElement} graph  the plot, as it is now
 * @param {function(): string} settings  what else its image is made of, as text: the settings that draw nothing on screen
 * @returns {function(): (Promise<boolean>|false)}  the registered Copy: one copy at a time. A second call while one runs gets the running one when it
 *   would give the same image; else nothing is copied, and that is said. `copy.other(start2, settings2)` is another Copy of the same panel (Copy at export size)
 *   that shares that one-at-a-time rule.
 */
export function registerPlotCopy(panelId, start, graph, settings) {
  let running = null;
  const run = (go, made) => {
    if (running) {
      if (running.go === go && running.made === made() && running.plot.same()) return running.done;
      notify('Not copied', 'The copy before is still being made. Press Copy again when it is done.', 'warning');
      return Promise.resolve(false);
    }
    const plot = watch(graph);
    let done = false;
    try { done = go(); } finally { if (!done) plot.end(); }
    if (!done) return false;
    running = { go, made: made(), plot, done: Promise.resolve(done).finally(() => { plot.end(); running = null; }) };
    return running.done;
  };
  const copy = () => run(start, settings);
  copy.other = (go, made) => () => run(go, made);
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
