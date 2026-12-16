/**
 * A drag that started on a 3D scene keeps turning or panning it wherever the pointer goes (operator, 2026-12-15).
 *
 * gl-plot3d reads the mouse events of the scene's own canvas, so a drag stopped as soon as the pointer left the plot. The press
 * captures the pointer on the canvas (setPointerCapture), which sends the compatibility mouse events that follow to that canvas
 * until the button is up, over any other element, panel or the area outside the window. The press is not stopped, so the camera
 * and the gesture code (trackGesture, the level of detail's gesture) see the drag start and end as before.
 *
 * A release the page never saw (the button let go outside the window, or capture lost to another gesture) ends the drag at the
 * next pointer move with no button down: the capture is dropped and a mouseup is sent to the canvas, so the scene is never left
 * dragging. Only a primary press on a canvas of a graph with a 3D scene captures: the modebar, 2D plots and their lasso and box
 * select are not touched.
 */

const installed = new WeakSet();

/** @param {HTMLElement} gd - the graph div; called once per div */
export function captureSceneDrags(gd) {
    if (!gd || installed.has(gd) || typeof gd.addEventListener !== 'function') return;
    installed.add(gd);
    let held = null;                       // { canvas, id }

    const end = (sendUp, ev) => {
        const h = held;
        if (!h) return;
        held = null;
        window.removeEventListener('pointermove', onMove, true);
        window.removeEventListener('pointerup', onEnd, true);
        window.removeEventListener('pointercancel', onEnd, true);
        h.canvas.removeEventListener('lostpointercapture', onLost);
        try { if (h.canvas.hasPointerCapture(h.id)) h.canvas.releasePointerCapture(h.id); } catch { /* gone with the element */ }
        if (sendUp) {
            h.canvas.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, button: 0, buttons: 0,
                clientX: ev ? ev.clientX : 0, clientY: ev ? ev.clientY : 0, view: window }));
        }
    };
    const onEnd = (ev) => { if (held && ev.pointerId === held.id) end(false, ev); };
    const onLost = () => { if (held) end(true, null); };
    const onMove = (ev) => { if (held && ev.pointerId === held.id && ev.buttons === 0) end(true, ev); };

    gd.addEventListener('pointerdown', (ev) => {
        if (held) end(true, ev);
        if (!ev.isPrimary || ev.button !== 0) return;
        const canvas = ev.target;
        const fl = gd._fullLayout;
        if (!canvas || canvas.tagName !== 'CANVAS' || !fl || !fl.scene || !canvas.setPointerCapture) return;
        try { canvas.setPointerCapture(ev.pointerId); } catch { return; }
        held = { canvas, id: ev.pointerId };
        window.addEventListener('pointermove', onMove, true);
        window.addEventListener('pointerup', onEnd, true);
        window.addEventListener('pointercancel', onEnd, true);
        canvas.addEventListener('lostpointercapture', onLost);
    }, true);
}
