/**
 * Keep the camera the user turned a 3D plot to.
 *
 * Turning a 3D plot is a GUI edit, and `uirevision` keeps it across a
 * Plotly.react: for each part of the camera the new layout leaves as it was
 * before the edit, Plotly copies the value from `gd._fullLayout`. Two gaps in
 * plotly.js 2.20 broke that, and clicking a cell to focus it (which recolours
 * a plot coloured by that cell's obsp row) snapped the camera back to the
 * default view, all of it or only the parts that had not changed since the
 * previous turn:
 *
 * - The gl3d scene keeps a reference to the full layout of the draw that last
 *   replotted it and saves the turned camera THERE on mouseup. After the
 *   graph is laid out again without replotting the scene (a resize of the
 *   window or the panel) that is no longer `gd._fullLayout`, whose camera
 *   then stays the default that uirevision restores.
 * - A turn is saved only on a mouseup over the plot's canvas. Released
 *   elsewhere (a drag that leaves the plot), it is lost at the next redraw.
 *
 * A third gap kept a zoom, which has no mouseup, from being kept at all: the
 * scene saves on every `wheel` of its canvas, but the camera it reads lags
 * the input (gl-plot3d shows the view as of 2 * 16 ms ago), so each save is
 * the camera before that step and the last step is never saved. The next
 * redraw (a focus click, a recolour) then restored the camera of an
 * earlier step, or the default view. A zoom is saved once the camera has
 * caught up, as are drags and pinches.
 */

import { CLOUD_CAMERA } from './scene-3d.js';
import { roundCamera } from './view-rounding.js';

/**
 * Make Plotly's record of a 3D graph's camera the camera on screen: point the
 * scene at the current full layout and record the camera as a GUI edit, as
 * Plotly does on mouseup. Call it before a react into a graph that may have a
 * 3D scene; it does nothing otherwise.
 * @param {HTMLElement} gd
 * @returns {boolean} whether the camera had changed since Plotly last saved it
 */
export function syncSceneCamera(gd) {
    const fl = gd && gd._fullLayout;
    const scene = fl && fl.scene && fl.scene._scene;
    if (!scene || typeof scene.getCamera !== 'function' || typeof scene.saveLayout !== 'function'
            || !gd.layout) {
        return false;
    }
    const changed = typeof scene.isCameraChanged === 'function' && scene.isCameraChanged(gd.layout);
    scene.fullLayout = fl;
    scene.saveLayout(gd.layout);
    fl.scene.camera = scene.getCamera();
    return changed;
}

/**
 * `layout` for a Plotly.react that redraws a 3D graph in place, with the
 * camera on screen. The camera kept in the panel's settings is for a new
 * graph (a link, another dataset); on a graph already drawn under the same
 * uirevision it can lag behind the screen. Leaving the camera out instead
 * resets it once Plotly has dropped its record of the user's turn, which it
 * does when a react sends any other camera.
 * @param {HTMLElement} gd
 * @param {Object} layout
 * @returns {Object}
 */
export function withShownCamera(gd, layout) {
    const fl = gd && gd._fullLayout;
    const scene = fl && fl.scene && fl.scene._scene;
    if (!layout || !layout.scene || !scene || typeof scene.getCamera !== 'function'
            || fl.uirevision === undefined || fl.uirevision !== layout.uirevision) {
        return layout;
    }
    syncSceneCamera(gd);
    return { ...layout, scene: { ...layout.scene, camera: scene.getCamera() } };
}

/**
 * A 3D layout whose "Reset camera to default" goes to the camera a new plot opens with: that button clears the camera, and
 * Plotly then takes it from the template, else from its own closer default.
 * @param {Object} layout
 * @returns {Object}
 */
export function withHomeCamera(layout) {
    return layout && layout.scene ? { ...layout, template: { layout: { scene: { camera: JSON.parse(JSON.stringify(CLOUD_CAMERA)) } } } } : layout;
}

/** Save the camera of a drawn 3D graph if it moved since Plotly saved it, and say so: the panel keeps it in its settings. */
export function recordCamera(gd) {
    if (!gd._fullLayout || !gd._fullLayout.scene || !syncSceneCamera(gd)) return;
    if (typeof gd.emit === 'function') gd.emit('plotly_relayout', { 'scene.camera': gd._fullLayout.scene.camera });
}

/** A point cloud is zoomed out to this many times the distance that shows it whole, by any hand: farther out it is drawn slower and shows less. */
const FARTHEST = 2;
const distance = ({ eye, center }) => Math.hypot(eye.x - center.x, eye.y - center.y, eye.z - center.z);
const LIMITS = new WeakMap();   // a graph -> { limit: the one it has, camera: the farthest distance it was drawn with }

/** The distance from which the whole box of a drawn scene is seen: a flat or long box, or a narrow window, needs more than the opening one. 0: not known, or a window too small to look at. */
function wholeBoxDistance({ glplot }) {
    if (!glplot || typeof glplot.getAspectratio !== 'function' || !glplot.shape) return 0;
    const { x, y, z } = glplot.getAspectratio(), [width, height] = glplot.shape;
    if (!(width >= 100 && height >= 100)) return 0;
    const angle = Math.atan(Math.tan(Math.PI / 8) * Math.min(1, width / height));      // half of Plotly's 45 degrees upright, across by the window
    return Math.hypot(x, y, z) / 2 / Math.sin(angle) || 0;
}

/**
 * Give a drawn point cloud its farthest distance: FARTHEST times the opening one or the one that shows its whole box, or that of the camera it is
 * drawn with when that is farther (a stored view opens where it was stored). Plotly's own camera keeps it, for the wheel and every drag, and nothing
 * is drawn. It cuts a camera that is set as well, so one farther than the limit it met is set again. Nothing happens without a 3D scene, or where
 * Plotly's camera has no such limit.
 * @param {HTMLElement} gd
 */
export function limitDistance(gd) {
    const box = gd && gd._fullLayout && gd._fullLayout.scene;
    const scene = box && box._scene;
    const view = scene && scene.camera && scene.camera.view;
    if (!view || typeof view.setDistanceLimits !== 'function' || !box.camera) return;
    const drawn = distance(wholeCamera(box.camera)), met = LIMITS.get(gd);
    const whole = FARTHEST * Math.max(distance(CLOUD_CAMERA), wholeBoxDistance(scene)), kept = (met && met.camera) || 0;
    // farther, not by a rounding: a limit that moved with each reading of a camera that stands at it would draw the scene again
    const camera = drawn > Math.max(whole, kept) * 1.001 ? drawn : kept;
    const limit = Math.min(100, Math.max(whole, camera));      // 100: Plotly's own
    LIMITS.set(gd, { limit, camera });
    view.setDistanceLimits(0.01, limit);
    if (met && drawn > met.limit * 1.001) scene.setViewport(box);
}

let _listening = false;

/** How long after the last input the camera has caught up with it (ms): the
 * camera's own lag is 2 * 16 ms, and a frame to render it. */
export const CAMERA_SETTLE_MS = 150;

/**
 * Record a turn wherever the mouse is released, not only over the plot:
 * every drawn 3D graph whose camera moved since Plotly saved it is saved
 * now, with the `plotly_relayout` Plotly would have sent (the panel keeps
 * the camera in its settings from it). Installed once.
 */
export function recordCameraOnRelease() {
    if (_listening || typeof window === 'undefined' || typeof document === 'undefined') return;
    _listening = true;
    const record = () => {
        for (const gd of document.querySelectorAll('.js-plotly-plot')) {
            recordCamera(gd);
        }
    };
    // and again once the camera has caught up with the input: a wheel zoom
    // (every step, until the last) and the end of a drag or pinch
    let timer = null;
    const recordSettled = () => {
        clearTimeout(timer);
        timer = setTimeout(record, CAMERA_SETTLE_MS);
    };
    window.addEventListener('mouseup', record, true);
    window.addEventListener('touchend', record, true);
    window.addEventListener('mouseup', recordSettled, true);
    window.addEventListener('touchend', recordSettled, true);
    window.addEventListener('wheel', recordSettled, { capture: true, passive: true });
}

/** How long a turned camera must rest before it is stored (ms): a drag is one stored view, not one per frame. */
const CAMERA_STORE_MS = 250;

/** Whether two cameras are the same view (eye, center and up, to 1e-3). */
export function sameCamera(a, b) {
    return ['eye', 'center', 'up'].every((k) => ['x', 'y', 'z'].every((d) => Math.abs(((a[k] || {})[d] || 0) - ((b[k] || {})[d] || 0)) < 1e-3));
}

/** The camera of a point cloud, whole: none, and each number that is not named, is that of the camera a new one opens with. */
const wholeCamera = (camera) => Object.fromEntries(Object.entries(CLOUD_CAMERA).map(([part, opening]) => [part, { ...opening, ...(camera || {})[part] }]));

/**
 * Whether two cameras of a point cloud (null: none stored) show the same view: the plot library reports the opening one by itself, at a redraw or
 * the first release of a button anywhere, and a stored one comes back rounded, by its distance.
 */
function sameCloudView(a, b = null) {
    const one = wholeCamera(a), two = wholeCamera(b), text = (camera) => JSON.stringify(roundCamera(camera));
    return sameCamera(one, two) || text(one) === text(two);
}

/** A point cloud's camera as its plot stores it: whole and rounded, and null for the one it opens with. */
export const storedCamera = (camera) => (sameCloudView(camera) ? null : roundCamera(wholeCamera(camera)));

/** What makes two label lists differ on screen: where each stands, how it is anchored, shifted and turned. */
const LABEL_FIELDS = Object.freeze(['x', 'y', 'xanchor', 'yanchor', 'xshift', 'yshift', 'textangle']);
/** The fields a zoom moves: the offsets. The others (place, anchor, angle) change only when the scene turns. */
const SHIFT_FIELDS = Object.freeze(['xshift', 'yshift']);
const FIXED_FIELDS = LABEL_FIELDS.filter((f) => !SHIFT_FIELDS.includes(f));
const labelSig = (list) => (list || []).map((a) => LABEL_FIELDS.map((f) => a[f]).join('|')).join(',');

/**
 * Write `fields` of `next` onto the scene's labels where they stand, when they are the same labels (same count, same
 * texts): in the layout the panel holds, in the full layout AND in the one the scene draws from, then draw the scene's annotations. The
 * one writer of annotation fields in place: a zoom moves only the shifts (a Plotly.relayout there replots the scene and the
 * next wheel step is lost), a drag moves all seven fields each frame.
 * @param {HTMLElement} gd
 * @param {Object[]} next - the labels the camera now calls for
 * @param {readonly string[]} fields - the fields to write
 * @returns {boolean} false when the labels differ in count or text (the caller replots)
 */
function writeLabels(gd, next, fields) {
    const fl = gd._fullLayout;
    const mine = gd.layout && gd.layout.scene && gd.layout.scene.annotations;
    const full = fl && fl.scene && fl.scene.annotations;
    if (!mine || !full || mine.length !== next.length || full.length !== next.length || next.some((a, i) => a.text !== mine[i].text)) return false;
    const scene = fl.scene._scene;
    // a relayout of the camera alone makes a new full layout and leaves the scene drawing from the one it last replotted
    const drawn = scene && scene.fullSceneLayout && scene.fullSceneLayout.annotations;
    const lists = drawn && drawn.length === next.length ? [mine, full, drawn] : [mine, full];
    next.forEach((a, i) => {
        // a field a label leaves out is Plotly's default (0 for the shifts), never undefined (a NaN transform)
        for (const f of fields) for (const list of lists) list[i][f] = a[f] !== undefined ? a[f] : 0;
    });
    if (scene && typeof scene.drawAnnotations === 'function') scene.drawAnnotations(scene);
    return true;
}

/** Whether `next` differs from the labels shown only in their shifts (all a zoom changes): same places, anchors and angles. */
const shiftsOnly = (shown, next) => !!shown && shown.length === next.length
    && next.every((a, i) => FIXED_FIELDS.every((f) => (a[f] === undefined ? 0 : a[f]) === (shown[i][f] === undefined ? 0 : shown[i][f])));

/**
 * Keep the camera of a 3D plot the user turns: `store(camera)` is called once the camera has rested (CAMERA_STORE_MS), and
 * the category labels follow (`labelsFor(camera)` gives the scene's annotations for it; they change edge, anchor and
 * angle as the camera turns). The listener is set again on each draw (a purge drops it); `labelsFor` null (a 2D draw)
 * takes it away. A turn released outside the plot is recorded too (recordCameraOnRelease).
 *
 * `live`: the labels also follow WHILE the scene is dragged. A mouse drag sends only plotly_relayouting until the button
 * is released, and plotly_relayout once after. During the drag the labels are set in place in Plotly's own annotation
 * objects (the scene draws them from these on each frame of the drag), at most once per animation frame and only when
 * something changed: a Plotly.relayout mid-drag would put the camera back where the layout last had it. Once the camera
 * has settled (the plotly_relayout after a drag, or a camera set at once), one relayout of the annotations draws them
 * for good.
 * @param {HTMLElement} gd
 * @param {{labelsFor: ?((camera: Object) => Object[]), store: (camera: Object) => void, key?: string, live?: boolean}} opts -
 *   `key` names the listeners' slots on `gd`, one per owner
 */
export function watchSceneCamera(gd, { labelsFor, store, key = '__azCameraWatch', live = false }) {
    if (!gd || typeof gd.on !== 'function') return;
    const liveKey = `${key}Live`;
    const movedKey = `${key}Moved`;
    if (typeof gd.removeListener === 'function') {
        if (gd[key]) gd.removeListener('plotly_relayout', gd[key]);
        if (gd[liveKey]) gd.removeListener('plotly_relayouting', gd[liveKey]);
    }
    gd[key] = null;
    gd[liveKey] = null;
    gd[movedKey] = false;
    if (!labelsFor) return;
    recordCameraOnRelease();
    let timer = null;
    gd[key] = (ev) => {
        const camera = ev && ev['scene.camera'];
        if (!camera) return;
        // the labels are set again only when one changed, or a drag moved them in place (the relayout carries no camera)
        if (window.Plotly && gd.layout && gd.layout.scene) {
            const next = labelsFor(camera);
            // Labels that only moved (the title's offset follows the zoom) are set in place: a Plotly.relayout here
            // replots the scene, and the next wheel step after it was lost (every other scroll step did nothing)
            if (labelSig(next) !== labelSig(gd.layout.scene.annotations) || gd[movedKey]) {
                if (gd[movedKey] || !(shiftsOnly(gd.layout.scene.annotations, next) && writeLabels(gd, next, SHIFT_FIELDS))) window.Plotly.relayout(gd, { 'scene.annotations': next });
            }
            gd[movedKey] = false;
        }
        clearTimeout(timer);
        timer = setTimeout(() => store(camera), CAMERA_STORE_MS);
    };
    gd.on('plotly_relayout', gd[key]);
    if (!live) return;
    let frame = null;
    let latest = null;
    const placeLabels = (camera) => {
        const fl = gd._fullLayout;
        if (!gd.layout || !gd.layout.scene || !fl || !fl.scene) return false;
        const next = labelsFor(camera);
        return labelSig(next) !== labelSig(fl.scene.annotations || []) && writeLabels(gd, next, LABEL_FIELDS);
    };
    // Plotly sends plotly_relayouting per mouse move, but the scene's camera is damped and goes on turning for some frames
    // after the last one. So the labels follow the scene's own camera, frame by frame, until it has rested.
    const shownCamera = () => {
        const fl = gd._fullLayout;
        const scene = fl && fl.scene && fl.scene._scene;
        return scene && typeof scene.getCamera === 'function' ? scene.getCamera() : null;
    };
    // a camera is stored only once it has rested, so a drawing made before that was laid out for an earlier one
    const drawn = shownCamera();
    if (drawn) placeLabels(drawn);
    const REST_FRAMES = 3;
    let previous = null;
    let still = 0;
    const tick = () => {
        frame = null;
        const camera = shownCamera() || latest;
        if (!camera) return;
        if (placeLabels(camera)) gd[movedKey] = true;
        still = previous && sameCamera(previous, camera) ? still + 1 : 0;
        previous = { eye: { ...camera.eye }, center: { ...camera.center }, up: { ...camera.up } };
        if (still < REST_FRAMES) frame = requestAnimationFrame(tick);
    };
    gd[liveKey] = (ev) => {
        latest = ev && ev['scene.camera'];
        if (!latest) return;
        still = 0;
        if (frame === null) frame = requestAnimationFrame(tick);
    };
    gd.on('plotly_relayouting', gd[liveKey]);
}
