/**
 * Presses on the status strips (panel-surface.js). A strip is not written anew while a press on it is held: the button under the
 * pointer would be another one when it is released, and the click would be lost (a badge whose count moves on).
 */
let pressed = null;
let ends = null;

/** Whether a press on this strip is held: what it is to show is then drawn when the press ends. */
export const isPressed = (strip) => strip === pressed;

/**
 * @param {string} selector - a strip
 * @param {(except: HTMLElement|null) => void} closeAll - closes the pop-overs of every other strip
 * @param {(host: HTMLElement) => void} paint - draws a host's strip from its state
 */
export function watchPresses(selector, closeAll, paint) {
    const end = () => {
        clearTimeout(ends);
        const strip = pressed;
        pressed = null;
        if (strip && strip._host) setTimeout(() => paint(strip._host), 0);      // after the click's own handlers
    };
    // A press outside a strip closes its popovers: a press, not a click, so
    // the click a nudge opens a popover with (nudgeStatusTag) keeps it open
    document.addEventListener('pointerdown', (e) => {
        const strip = e.target.closest && e.target.closest(selector);
        closeAll(strip && strip._host ? strip : null);
        end();
        pressed = strip || null;
    }, true);
    document.addEventListener('pointerup', () => { ends = setTimeout(end, 50); }, true);      // the click comes first, also after a touch
    document.addEventListener('pointercancel', end, true);
    document.addEventListener('click', end, true);
}
