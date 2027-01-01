/**
 * The 3D scene's host: what the Cell Count Plot and the Cell-Gene Plot each did beside their 3D drawing, written once (plot
 * unification M2; design 8.2). It owns
 *  - the camera the user turns: stored once it rests, rounded, "the default camera is stored as none", with no undo step and
 *    no redraw (`storeView`); the labels follow it WHILE the scene is dragged (utils/scene-camera.js `watchSceneCamera`,
 *    always live), so a panel cannot pass a flag that makes them lag;
 *  - the Reset camera button of the modebar, and the removal of Plotly's own camera buttons;
 *  - the edges the labels stand on now, for Label side: Fixed (`currentEdges`);
 *  - the rule that a scene exports as an image only (`exportOff`);
 *  - the 3D tag of the plot's strip, and the "2D" one when the plot is 2D for a reason of the panel's.
 * The panel keeps what is its own: the figure, the gate (its "2D, over the cap" sentence), its own `leftOut` sentence, and the
 * way its configuration is written (`storeView`, with its own normalizer).
 *
 * Pure but for the DOM and Plotly the graph div carries; tested in Node with a fake `gd` (annzarro/tests/js/scene-host.test.mjs).
 */
import { sceneLabels, labelEdges, DEFAULT_CAMERA } from '../../utils/scene-3d.js';
import { watchSceneCamera, sameCamera } from '../../utils/scene-camera.js';
import { roundCamera } from '../../utils/view-rounding.js';
import { setStatusTag, reserveStatusStrip } from '../../utils/panel-surface.js';
import { notify } from '../../utils/notify.js';

/** Plotly's own camera buttons, which a panel's Reset camera replaces. */
const OWN_CAMERA_BUTTONS = Object.freeze(['resetCameraDefault3d', 'resetCameraLastSave3d']);

/**
 * The axes of a drawn scene that have no range the GL scene can draw (not two finite ends, or both the same to float precision): a scene with
 * one draws nothing, no axes and no points, and says nothing. The titles of those axes.
 * @param {?Object} fl - the graph's _fullLayout
 * @returns {string[]}
 */
// export-unused-ok: held by the Node tests
export function blankSceneAxes(fl) {
    const scene = fl && fl.scene;
    if (!scene) return [];
    const ratio = scene.aspectratio ? ['x', 'y', 'z'].map((a) => Number(scene.aspectratio[a])) : null;
    const widest = ratio ? ratio.filter(Number.isFinite).reduce((m, v) => Math.max(m, v), 0) : 0;
    return ['x', 'y', 'z'].filter((a, i) => {
        // the box: an axis of it a thousandth of the widest or not a number (Plotly's 'data' aspect of a flat axis) is a sliver, nothing is drawn
        if (ratio && (!Number.isFinite(ratio[i]) || !(ratio[i] > 1e-3 * widest))) return true;
        const r = scene[`${a}axis`] && scene[`${a}axis`].range;
        if (!Array.isArray(r) || r.length !== 2) return false;
        const [lo, hi] = r.map(Number);
        return !Number.isFinite(lo) || !Number.isFinite(hi) || !(Math.abs(hi - lo) > 1e-9 * Math.max(Math.abs(lo), Math.abs(hi)));
    }).map((a) => {
        const title = scene[`${a}axis`].title;
        return (title && (title.text || title)) || a;
    });
}

const clone = (v) => JSON.parse(JSON.stringify(v));

/**
 * @param {HTMLElement} gd - the plot's graph div
 * @param {Object} given
 * @param {() => (Object|undefined)} given.cameraOf - the stored camera, or undefined
 * @param {(patch: {camera?: Object|undefined}) => void} given.storeView - write `camera` (undefined: none) into the panel's configuration,
 *   with the panel's own normalizer, with no undo step and no redraw, and tell the session; the panel ignores it in 2D
 * @param {() => (Object|null)} given.labelSpec - the label spec of the drawing shown, or null when it is 2D (a truthy value is a scene)
 * @param {{resetCamera: string, tag: string, leftOut: string, offTag: string, svgOff: string}} given.words
 * @param {string} given.tagKey - the key of the strip's 3D tag ('ccnt-3d', 'cgene-3d')
 * @param {string} [given.key] - the slot of the listeners on `gd`
 */
export function mountSceneHost(gd, { cameraOf, storeView, labelSpec, words, tagKey, key = '__azSceneHost' }) {
    // the plot is in its panel now: the status line's room is held from here, so the first draw adds no line (panel-surface.js)
    reserveStatusStrip(gd);
    /** The camera, as the scene shows it, into the configuration. */
    function store(camera) {
        const rounded = roundCamera(camera);
        storeView({ camera: sameCamera(rounded, DEFAULT_CAMERA) ? undefined : rounded });
    }

    /** Reset camera (the modebar): the default view, and no stored camera. Given to Plotly as it is: a new function on each draw rebuilds the graph (panel-surface.js cameraClick). */
    function reset(div) {
        if (cameraOf()) storeView({ camera: undefined });
        if (typeof window !== 'undefined' && window.Plotly) window.Plotly.relayout(div, { 'scene.camera': clone(DEFAULT_CAMERA) });
    }

    return {
        /** After each draw: the labels follow the camera (while it is dragged), the camera is stored; a 2D drawing takes the watcher away. */
        afterDraw(figure) {
            const spec = (figure && figure.labels3d) || null;
            watchSceneCamera(gd, { labelsFor: spec ? (camera) => sceneLabels(spec, camera) : null, store, key, live: true });
            const blank = spec ? blankSceneAxes(gd && gd._fullLayout) : [];
            if (blank.length) {
                notify('The 3D plot cannot be drawn', `${blank.join(', ')} ${blank.length > 1 ? 'have' : 'has'} no range to draw (all values equal, or not numbers). `
                    + 'Choose another field for that axis.', 'error');
            }
        },
        /** `config` (of Plotly.react) for a scene: no camera buttons of Plotly's own, and Reset camera. */
        modebar(config) {
            config.modeBarButtonsToRemove = [...new Set([...(config.modeBarButtonsToRemove || []), ...OWN_CAMERA_BUTTONS])];
            if (typeof window !== 'undefined' && window.Plotly && window.Plotly.Icons) {
                config.modeBarButtonsToAdd = [{ name: 'resetCameraScene', title: words.resetCamera, icon: window.Plotly.Icons.home, click: reset }];
            }
            return config;
        },
        /** Why `format` is off now: a scene exports as an image only. */
        exportOff(format) {
            return format === 'svg' && labelSpec() ? words.svgOff : '';
        },
        /** The edges the labels stand on now, from the camera on screen (Label side Fixed keeps them). */
        currentEdges() {
            const fl = gd && gd._fullLayout;
            const scene = fl && fl.scene && fl.scene._scene;
            const camera = scene && typeof scene.getCamera === 'function' ? scene.getCamera() : cameraOf() || DEFAULT_CAMERA;
            return labelEdges(camera, fl && fl.scene && fl.scene.aspectratio ? fl.scene.aspectratio : { x: 1, y: 1, z: 0.6 });
        },
        /**
         * The strip's tag: "3D" with what 3D leaves out when the drawing is a scene; else, when the plot is 2D for a reason of the
         * panel's (`refusal`: its sentence, e.g. over the bar cap), "2D" with that reason; else none.
         * @param {boolean} in3d
         * @param {string} [refusal]
         */
        statusTag(in3d, refusal) {
            setStatusTag(gd, tagKey, in3d ? { text: words.tag, title: words.leftOut, pop: { text: words.leftOut } }
                : refusal ? { text: words.offTag, title: refusal, severity: 'warning', pop: { text: refusal } } : null);
        },
        /** The strip's 3D tag goes (the panel is gone or shows no plot). */
        clearTag() { setStatusTag(gd, tagKey, null); },
        destroy() { watchSceneCamera(gd, { labelsFor: null, store, key, live: true }); }
    };
}
