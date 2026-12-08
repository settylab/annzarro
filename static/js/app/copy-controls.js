/**
 * Cmd/Ctrl+C copies the current panel's plot as an image: Export's Copy, with the panel's Export settings (utils/plot-copy.js).
 *
 * The panel is the one under the pointer, else the one holding the focus (utils/panel-target.js), else the one whose Plot Options pop-over
 * holds it. The key is taken only when copyKey (utils/view-steps.js) says nothing else has a claim on Copy and the panel's Copy accepts
 * (a plot is drawn); in every other case the event is not touched and the browser copies as ever.
 */
import { copyKey, copyFree } from '../utils/view-steps.js';
import { plotCopyOf } from '../utils/plot-copy.js';

/** The panel whose Plot Options pop-over holds `el`, or null. */
function popoverOwner(el) {
    const pop = el && typeof el.closest === 'function' ? el.closest('[data-popover="plot-options"]') : null;
    const anchor = pop && pop.id && document.querySelector(`[aria-controls="${CSS.escape(pop.id)}"]`);
    return anchor ? anchor.closest('.tile') : null;
}

/**
 * @param {{targetTile: function({guess?: boolean}): ?Element, mac: boolean}} io  targetTile: utils/panel-target.js installPanelTarget
 * @returns {function(): boolean}  starts the current panel's copy: true when one was started (the key is then the app's)
 */
export function installCopyControls({ targetTile, mac }) {
    const copyCurrent = () => {
        const tile = targetTile({ guess: false }) || popoverOwner(document.activeElement);
        const copy = plotCopyOf(tile);
        return !!copy && !!copy();
    };
    document.addEventListener('keydown', (event) => {
        if (copyKey(event, { mac, active: document.activeElement, selection: document.getSelection() }) && copyCurrent()) event.preventDefault();
    }, true);
    // the desktop app's Edit > Copy asks the page first (annzarro/desktop/electron/dataset-open.js editCopy): taken here under the same rules
    document.addEventListener('annzarro:edit-copy', (event) => {
        if (copyFree({ active: document.activeElement, selection: document.getSelection() }) && copyCurrent()) event.preventDefault();
    });
    return copyCurrent;
}
