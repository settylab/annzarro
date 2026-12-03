/**
 * A button that does its one thing on a click and opens a menu when it is held, right-clicked, or asked from the keyboard (the X of a
 * panel: Close on a click, Close and delete in the menu). panels-groups-083.md 2.
 *
 * What the user sees: nothing for the first 150 ms, so an ordinary click never flashes; from 150 ms a ring around the button fills
 * clockwise and is complete at 600 ms, when the menu opens (the ring stays full until it closes). Released before 600 ms the ring goes
 * and the click does what it always did. The pointer leaving the button, moving more than 8 px (a finger's slop), a cancelled pointer
 * or Escape end the hold with no click. After a hold that opened the menu, the click the release makes is swallowed, so the hold never
 * also closes the panel.
 *
 * The same menu opens on `contextmenu` (right-click, a touch's long press on Android), on Shift+F10 or the Menu key on the focused
 * button, and on the `az-open-menu` event (a shortcut elsewhere asks for it, with the focus on the menu's first item).
 */

// export-unused-ok: the Node test holds it
export const HOLD_SHOW_MS = 150;
// export-unused-ok: the Node test holds it
export const HOLD_MS = 600;
// export-unused-ok: the Node test holds it
export const HOLD_SLOP_PX = 8;
/** The event a shortcut sends a button to open its menu. */
const OPEN_MENU_EVENT = 'az-open-menu';

/**
 * What a press that has lasted `elapsedMs` and moved `movedPx` is now.
 * @returns {'click'|'cue'|'open'|'cancel'} `click`: too short to show anything; `cue`: the ring shows; `open`: the menu opens; `cancel`: moved too far
 */
// export-unused-ok: the Node test holds it
export function holdPhase(elapsedMs, movedPx) {
    if (movedPx > HOLD_SLOP_PX) return 'cancel';
    if (elapsedMs >= HOLD_MS) return 'open';
    if (elapsedMs >= HOLD_SHOW_MS) return 'cue';
    return 'click';
}

const SVG = 'http://www.w3.org/2000/svg';

function ringElement() {
    const svg = document.createElementNS(SVG, 'svg');
    svg.setAttribute('class', 'hold-ring');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const circle = document.createElementNS(SVG, 'circle');
    circle.setAttribute('cx', '12');
    circle.setAttribute('cy', '12');
    circle.setAttribute('r', '10');
    svg.appendChild(circle);
    return svg;
}

/**
 * @param {HTMLElement} button
 * @param {{open: (opts: {focusFirst: boolean}) => void, isOpen: () => boolean}} menu
 * @returns {() => void} detach
 */
export function attachHoldMenu(button, menu) {
    let start = null;                  // {x, y, at} of the press in progress
    let cueTimer = 0;
    let openTimer = 0;
    let ring = null;
    let swallow = false;               // the click after a hold that opened the menu

    const clearTimers = () => { clearTimeout(cueTimer); clearTimeout(openTimer); cueTimer = openTimer = 0; };
    const removeRing = () => { if (ring) { ring.remove(); ring = null; } button.classList.remove('hold-holding'); };
    const cancel = () => { start = null; clearTimers(); if (!menu.isOpen()) removeRing(); };

    const showRing = () => {
        ring = ring || ringElement();
        button.classList.add('hold-holding');
        button.appendChild(ring);
    };

    const onDown = (e) => {
        swallow = false;
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        if (e.button !== undefined && e.button !== 0) return;
        if (menu.isOpen()) return;
        start = { x: e.clientX, y: e.clientY, at: performance.now() };
        clearTimers();
        cueTimer = setTimeout(() => { if (start) showRing(); }, HOLD_SHOW_MS);
        openTimer = setTimeout(() => {
            if (!start) return;
            start = null;
            swallow = true;
            button.classList.add('hold-held');
            menu.open({ focusFirst: true });
        }, HOLD_MS);
    };
    const onMove = (e) => {
        if (!start) return;
        if (holdPhase(performance.now() - start.at, Math.hypot(e.clientX - start.x, e.clientY - start.y)) === 'cancel') cancel();
    };
    const onUp = () => { if (start) cancel(); };
    const onLeave = () => { if (start) cancel(); };
    const onClick = (e) => {
        if (!swallow) return;
        swallow = false;
        e.preventDefault();
        e.stopImmediatePropagation();
    };
    const onContext = (e) => {
        e.preventDefault();
        cancel();
        swallow = false;
        menu.open({ focusFirst: true });
    };
    const onKey = (e) => {
        if ((e.key === 'F10' && e.shiftKey) || e.key === 'ContextMenu') {
            e.preventDefault();
            menu.open({ focusFirst: true });
        }
    };
    const onEscape = (e) => { if (e.key === 'Escape' && start) cancel(); };
    const onAsked = () => { cancel(); menu.open({ focusFirst: true }); };

    // `click` first, in the capture phase of the button itself: the handler that closes the panel is added after this one
    button.addEventListener('click', onClick, true);
    button.addEventListener('pointerdown', onDown);
    button.addEventListener('pointermove', onMove);
    button.addEventListener('pointerup', onUp);
    button.addEventListener('pointercancel', cancel);
    button.addEventListener('pointerleave', onLeave);
    button.addEventListener('contextmenu', onContext);
    button.addEventListener('keydown', onKey);
    button.addEventListener(OPEN_MENU_EVENT, onAsked);
    document.addEventListener('keydown', onEscape, true);
    return () => {
        cancel();
        removeRing();
        button.removeEventListener('click', onClick, true);
        button.removeEventListener('pointerdown', onDown);
        button.removeEventListener('pointermove', onMove);
        button.removeEventListener('pointerup', onUp);
        button.removeEventListener('pointercancel', cancel);
        button.removeEventListener('pointerleave', onLeave);
        button.removeEventListener('contextmenu', onContext);
        button.removeEventListener('keydown', onKey);
        button.removeEventListener(OPEN_MENU_EVENT, onAsked);
        document.removeEventListener('keydown', onEscape, true);
    };
}

/** After the menu closed: the ring and the held look go. */
export function endHold(button) {
    button.classList.remove('hold-held', 'hold-holding');
    const ring = button.querySelector('.hold-ring');
    if (ring) ring.remove();
}
