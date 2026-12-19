/**
 * `purpose: "check"` (amendment 3, "Sizes"): each open plot is drawn at the size its tile would have in a 1440 by 900 window, scale 1,
 * and `layout.png` is composed from them at their places. A page cannot take a screenshot of itself, so the layout is a canvas of the same
 * window size on which each plot's picture is placed at its tile's rectangle.
 */
import { limits } from './contract.js';

const MAX_LAYOUT_SIDE = limits.imageSide;      // the upload's limit

/**
 * The composed layout as a PNG data URL: the rows as placed, `width` by `height` (the page is taller than its window when it has several rows), at
 * most 8192 high. A taller picture is scaled down as a whole (the plot images themselves stay at scale 1).
 * @param {Object<string, string>} images - plot id to its PNG data URL
 * @param {Object<string, {x: number, y: number, width: number, height: number}>} places
 * @param {{width: number, height: number}} size - the whole picture
 * @param {{makeCanvas?: Function, loadImage?: Function}} [env] - passed in for a test
 * @returns {Promise<{png: string, scaled: boolean}>}
 */
export async function composeLayout(images, places, size, {
    makeCanvas = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h }),
    loadImage = (src) => new Promise((resolve, reject) => { const img = new Image(); img.onload = () => resolve(img); img.onerror = () => reject(new Error('picture')); img.src = src; }),
} = {}) {
    const factor = size.height > MAX_LAYOUT_SIDE ? MAX_LAYOUT_SIDE / size.height : 1;
    const canvas = makeCanvas(Math.max(1, Math.round(size.width * factor)), Math.max(1, Math.round(size.height * factor)));
    const context = canvas.getContext('2d');
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    for (const [id, src] of Object.entries(images)) {
        const at = places[id];
        if (!at) continue;
        context.drawImage(await loadImage(src), at.x * factor, at.y * factor, at.width * factor, at.height * factor);
    }
    return { png: canvas.toDataURL('image/png'), scaled: factor < 1 };
}
