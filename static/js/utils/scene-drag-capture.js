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
 * dragging. Only a primary press (left or right button) on a canvas of a graph with a 3D scene captures: the modebar, 2D plots and their lasso and box
 * select are not touched.
 *
 * A press only sets the place a drag starts at. The camera turns, pans or zooms by the way from the last place it heard of at EVERY event with
 * a button down, the press too, and that place is old where the pointer came unseen: from another program (Plotly then takes the plot's corner),
 * from under a dialog, or from outside with the button held. So it goes that way only between two events with the same buttons, and never at a press.
 */

let installed = false;

/** Whether a graph div has a 3D scene (any scene id: scene, scene2, ...). */
function hasScene(fl) {
    return !!fl && Object.keys(fl).some((k) => /^scene\d*$/.test(k) && fl[k]);
}

/**
 * Install the capture once for the whole document: one listener on the document sees the press on every 3D scene, whichever path
 * drew it (regular, large-plot mode, Gene Plot, Cell-Gene, Cell Count), and survives a redraw that replaces the canvas. Left
 * (turn, or pan with shift) and right (pan) buttons are both captured. Installs itself on import; calling it again does nothing.
 */
export function captureSceneDrags() {
    if (installed || typeof document === 'undefined' || typeof document.addEventListener !== 'function') return;
    installed = true;
    const root = document;
    let held = null;                       // { canvas, id, button }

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
            h.canvas.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, button: h.button, buttons: 0,
                clientX: ev ? ev.clientX : 0, clientY: ev ? ev.clientY : 0, view: window }));
        }
    };
    const onEnd = (ev) => { if (held && ev.pointerId === held.id) end(false, ev); };
    const onLost = () => { if (held) end(true, null); };
    const onMove = (ev) => { if (held && ev.pointerId === held.id && ev.buttons === 0) end(true, ev); };

    root.addEventListener('pointerdown', (ev) => {
        if (held) end(true, ev);
        if (!ev.isPrimary || (ev.button !== 0 && ev.button !== 2)) return;
        const canvas = ev.target;
        if (!canvas || canvas.tagName !== 'CANVAS' || !canvas.setPointerCapture || !canvas.closest) return;
        const gd = canvas.closest('.js-plotly-plot');
        if (!gd || !hasScene(gd._fullLayout)) return;
        try { canvas.setPointerCapture(ev.pointerId); } catch { return; }
        held = { canvas, id: ev.pointerId, button: ev.button };
        window.addEventListener('pointermove', onMove, true);
        window.addEventListener('pointerup', onEnd, true);
        window.addEventListener('pointercancel', onEnd, true);
        canvas.addEventListener('lostpointercapture', onLost);
    }, true);

    let buttons = new WeakMap();           // a scene's camera -> the buttons of the last mouse event there, since the window has the focus
    const onMouse = (ev) => {
        const gd = ev.target && ev.target.closest && ev.target.closest('.js-plotly-plot'), fl = (gd && gd._fullLayout) || {};
        for (const k of Object.keys(fl)) {
            const scene = /^scene\d*$/.test(k) && fl[k] && fl[k]._scene, camera = scene && scene.camera;
            if (!camera || !scene.container || !scene.container.contains(ev.target)) continue;
            if (ev.type === 'mousedown' || buttons.get(camera) !== ev.buttons) camera._lastX = camera._lastY = -1;       // "none": it takes this place, and moves nothing
            buttons.set(camera, ev.buttons);
        }
    };
    // all that Plotly's camera listens to, and heard before it
    for (const type of ['mousedown', 'mousemove', 'mouseup', 'mouseover', 'mouseout']) root.addEventListener(type, onMouse, true);
    if (typeof window !== 'undefined' && window.addEventListener) window.addEventListener('blur', () => { buttons = new WeakMap(); });
}

// Installed on import: every module that draws a plot reaches this file through plot-make-helper.js, so no draw path has to ask.
captureSceneDrags();
