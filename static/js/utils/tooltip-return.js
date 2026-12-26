/**
 * A tooltip whose button is still hovered or focused when its fade-in ends stays, or comes back.
 *
 * Bootstrap's Tooltip (5.2.3) forgets at the end of the fade-in that somebody is there (`_isHovered = false`). When the pointer has left
 * during the fade and the keyboard has just reached the button, the timer of that focus then finds nobody and shows nothing, or the timer
 * of the leaving pointer hides the tooltip of a focused button. Bootstrap says `shown` just before it forgets, so this one listener on
 * the document is enough for every tooltip of a page: once that step is through, whoever is still there enters again.
 */

/**
 * @param {Function} Tooltip - Bootstrap's Tooltip class
 * @param {EventTarget} doc - where the tooltips' events arrive
 */
function keepWanted(Tooltip, doc) {
    // a microtask runs after the step that sent the event, and before any timer
    doc.addEventListener('shown.bs.tooltip', (event) => queueMicrotask(() => {
        const tip = Tooltip.getInstance(event.target);
        if (tip && tip._isWithActiveTrigger()) tip._enter();
    }));
}

if (globalThis.bootstrap && globalThis.bootstrap.Tooltip && globalThis.document) keepWanted(globalThis.bootstrap.Tooltip, globalThis.document);
