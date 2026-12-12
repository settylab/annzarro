/**
 * `purpose: "check"` (amendment 3, "Sizes"): each open plot is drawn at the size its tile would have in a 1440 by 900 window, scale 1,
 * and `layout.png` is composed from them at their places. A page cannot take a screenshot of itself, so the layout is a canvas of the same
 * window size on which each plot's picture is placed at its tile's rectangle.
 */
export const CHECK_WINDOW = [1440, 900];

/**
 * The composed layout as a PNG data URL.
 * @param {Object<string, string>} images - plot id to its PNG data URL
 * @param {Object<string, {x: number, y: number, width: number, height: number}>} places
 * @param {{makeCanvas?: Function, loadImage?: Function}} [env] - passed in for a test
 */
export async function composeLayout(images, places, {
    makeCanvas = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h }),
    loadImage = (src) => new Promise((resolve, reject) => { const img = new Image(); img.onload = () => resolve(img); img.onerror = () => reject(new Error('picture')); img.src = src; }),
} = {}) {
    const [width, base] = CHECK_WINDOW;
    const height = Object.values(places).reduce((low, at) => Math.max(low, at.y + at.height), base);      // plots set two to a row may run below the window
    const canvas = makeCanvas(width, height);
    const context = canvas.getContext('2d');
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, width, height);
    for (const [id, src] of Object.entries(images)) {
        const at = places[id];
        if (!at) continue;
        context.drawImage(await loadImage(src), at.x, at.y, at.width, at.height);
    }
    return canvas.toDataURL('image/png');
}
