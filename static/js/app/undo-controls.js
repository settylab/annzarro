/**
 * The Undo and Redo of the view: two buttons left of the focus fields, and the keys Cmd or Ctrl+Z and Shift+Cmd or Ctrl+Z (Ctrl+Y).
 * Both ask the view history (app/view-history.js) to step; neither is ever disabled for a load, only dimmed when there is no entry to step to.
 * The tooltip names the step ("Undo: close Cell Plot 2"); after a step lands the status line says what was done.
 */
import { keepsKey, stepKey, stepTitle } from '../utils/view-steps.js';

/**
 * @param {{history: {status: Function, step: Function, subscribe: Function}}} options
 * @returns {{start: Function}}
 */
export function createUndoControls({ history }) {
    const undo = document.getElementById('view-undo');
    const redo = document.getElementById('view-redo');
    const live = document.getElementById('dataset-status');
    const mac = /Mac|iPod|iPhone|iPad/.test(navigator.platform);

    /** Show the steps the history reaches: the name in the tooltip, the key, and whether there is a step. */
    function paint() {
        const now = history.status();
        for (const [button, kind, way] of [[undo, 'undo', now.undo], [redo, 'redo', now.redo]]) {
            button.title = stepTitle(kind, way, { mac });
            button.setAttribute('aria-label', stepTitle(kind, way, { mac, keys: false }));
            button.setAttribute('aria-disabled', way.n ? 'false' : 'true');
        }
    }

    // the history says it changed on every write of the view (a drag makes many): one repaint a frame
    let queued = false;
    function repaintSoon() {
        if (queued) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; paint(); });
    }

    /** Take a step, from a button or a key. */
    function take(direction) {
        history.step(direction);
    }

    function start() {
        if (!undo || !redo) return;
        undo.setAttribute('aria-keyshortcuts', mac ? 'Meta+Z' : 'Control+Z');
        redo.setAttribute('aria-keyshortcuts', mac ? 'Meta+Shift+Z' : 'Control+Shift+Z Control+Y');
        undo.addEventListener('click', () => take(-1));
        redo.addEventListener('click', () => take(1));
        // in the capture phase, so no widget that stops a key from travelling hides it; outside text fields and dialogs the key is the view's
        document.addEventListener('keydown', (event) => {
            const step = stepKey(event, { mac, active: document.activeElement });
            if (!step) return;
            event.preventDefault();
            take(step === 'undo' ? -1 : 1);
        }, true);
        // the desktop app's Edit > Undo and Redo ask the page first (annzarro/desktop/electron/dataset-open.js editStep): taken here unless the
        // focus is in a text field or a dialog, whose undo is the menu's own
        document.addEventListener('annzarro:edit-step', (event) => {
            if (keepsKey(document.activeElement) || !['undo', 'redo'].includes(event.detail)) return;
            event.preventDefault();
            take(event.detail === 'undo' ? -1 : 1);
        });
        history.subscribe(({ said } = {}) => {
            repaintSoon();
            if (said && live) live.textContent = said;
        });
        if (window.navigation && typeof window.navigation.addEventListener === 'function') window.navigation.addEventListener('currententrychange', repaintSoon);
        window.addEventListener('pageshow', repaintSoon);
        paint();
    }

    return { start };
}
