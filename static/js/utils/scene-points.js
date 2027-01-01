/**
 * How AnnZarro has Plotly draw the points of a 3D scene. Both are options of our plotly.js fork that are off unless a figure asks:
 * upstream Plotly does not know them and ignores them, so a figure that carries them draws there too, the plain way.
 *
 * - markerrender 'auto': a circle marker is one point sprite, not a mesh of about a hundred vertices (memory and speed of a large cloud).
 * - oit 'auto': translucent points blend by their depth, not in the order of the traces; utils/oit-status.js says when a browser cannot.
 */
export const SCENE_POINTS = Object.freeze({ markerrender: 'auto', oit: 'auto' });

/**
 * A layout whose 3D scene asks for them; what the scene sets itself is kept. A layout without a scene is returned as it is.
 * @param {Object} layout
 * @returns {Object}
 */
export function withScenePoints(layout) {
    return layout && layout.scene ? { ...layout, scene: { ...SCENE_POINTS, ...layout.scene } } : layout;
}
