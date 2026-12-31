/**
 * For which cells each open panel was built or last told, so that a step of the history keeps none that shows anything else
 * (history-apply.js). A panel whose load was ended, or whose notice of a change was cut off, is for none until it is built anew: the mark
 * stands on the panel itself, whoever ended the load and however many steps come between.
 */
import { DataManager } from '../data-manager.js';
import { loadingHosts } from '../utils/load-scope.js';

const _drawnFor = new WeakMap();      // panel -> the count of the cells (DataManager.getDatasetGeneration())

/** A panel just constructed: it reads the cells of now. @returns {Object} the panel */
export function drawnNow(panel, cells = DataManager.getDatasetGeneration()) {
    _drawnFor.set(panel, cells);
    return panel;
}

/** What `panels` show is not what their settings and the cells say. */
export function undrawn(panels) { for (const panel of panels) _drawnFor.delete(panel); }

/**
 * Before `panels` are told of other cells: what to call with the outcomes (utils/notify-panels.js) once the round has ended without being cut off.
 * A panel that is not told, for it does not read which cells are shown, is as right as it was before.
 */
export function toldFor(panels) {
    const cells = DataManager.getDatasetGeneration(), all = [...panels], were = new Set(all.filter((panel) => _drawnFor.has(panel)));
    return (outcomes) => {
        const ok = new Map(outcomes.map((one) => [one.id, one.ok]));
        for (const panel of all) {
            if (ok.get(panel.getId()) ?? were.has(panel)) drawnNow(panel, cells);
            else _drawnFor.delete(panel);
        }
    };
}

/** Before every load of the page is ended: those of `panels` that have one; all of them where a load names no panel. */
export function undrawnWhereLoading(panels) {
    const hosts = loadingHosts(), tileOf = (panel) => document.querySelector(`.tile[data-tile-id="${panel.getId()}"]`);
    undrawn(hosts.includes(null) ? panels : panels.filter((panel) => { const tile = tileOf(panel); return !tile || hosts.some((host) => tile.contains(host)); }));
}

/** Whether `panel` was built for the cells on screen now, with nothing of it cut off since. */
export const isDrawnForNow = (panel) => _drawnFor.get(panel) === DataManager.getDatasetGeneration();
