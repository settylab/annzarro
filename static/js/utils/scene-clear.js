const ours = new WeakSet();   // the 3D scenes that have it

function clearDepth(plot) {
    if (!plot || !plot.gl || typeof plot.clearRGBA !== 'function') return;
    const clear = plot.clearRGBA;
    plot.clearRGBA = function () {
        plot.gl.depthMask(true);
        plot.gl.colorMask(true, true, true, true);
        return clear.call(this);
    };
}

function take(gd) {
    const box = gd && gd._fullLayout && gd._fullLayout.scene, scene = box && box._scene;
    if (!scene || ours.has(scene)) return;
    ours.add(scene);
    clearDepth(scene.glplot);
    const make = scene.initializeGLPlot;       // Plotly makes the scene's plot anew itself: another projection, graphics lost and back
    if (typeof make === 'function') scene.initializeGLPlot = function () { const made = make.call(this); clearDepth(this.glplot); return made; };
}

/**
 * A 3D scene clears the depth of its canvas at the start of every frame. Plotly asks for it there, but a frame with translucent points ends with
 * the depth locked, and WebGL then leaves it as it is: the axes, their labels and titles were drawn against their own depth of the frame before and
 * lost single pixels wherever a browser keeps the canvas between two frames (Safari, and every image export). No frame is drawn for this.
 * Called with the drawing just begun: the scene is there by then and has drawn no point yet; once more when it is done, for a scene that came later.
 * @param {HTMLElement} gd
 * @param {Promise<*>} drawing - what Plotly.react or Plotly.newPlot returned for gd
 * @returns {Promise<*>} what drawing resolves to
 */
export async function withClearedDepth(gd, drawing) {
    take(gd);
    const drawn = await drawing;
    take(gd);
    return drawn;
}
