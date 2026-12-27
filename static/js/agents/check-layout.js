/**
 * `purpose: "check"` (amendment 3, "Sizes"): each open plot is drawn at the size its tile would have in a 1440 by 900 window, scale 1,
 * and `layout.png` is composed from them at their places. A page cannot take a screenshot of itself, so the layout is a canvas of the same
 * window size on which each plot's picture is placed at its tile's rectangle.
 *
 * An image holds its plot's whole legend, so it can be taller than the tile (utils/legend-export.js): it is placed at full size from the top and cut
 * at the tile's lower edge, never squeezed. A tile with no picture is a frame with its kind, never a title or an id of the set.
 */
import { limits } from './contract.js';
import { kindLabel } from './panel-kinds.js';
import { typeOfTile } from './draw-plan.js';
import { arrayMax } from '../utils/array-stats.js';

const MAX_LAYOUT_SIDE = limits.imageSide;      // the upload's limit

const CUT_WORDS = ['legend goes on:', "see this plot's own picture"];
const INK = '#444444';

/** The line at the lower edge of a plot that was cut, and what it means, at the right, where a legend stands. */
function markCut(context, { x, y, width, height }, factor) {
    const size = Math.max(9, 11 * factor);
    context.font = `${size}px sans-serif`;
    context.textAlign = 'right';
    context.textBaseline = 'bottom';
    const wide = arrayMax(CUT_WORDS.map((words) => context.measureText(words).width)) + 8;
    const high = CUT_WORDS.length * size * 1.2 + 4;
    context.fillStyle = '#ffffff';
    context.fillRect(x + width - wide, y + height - high, wide, high);
    context.fillStyle = INK;
    CUT_WORDS.forEach((words, i) => context.fillText(words, x + width - 4, y + height - 2 - (CUT_WORDS.length - 1 - i) * size * 1.2));
    context.fillRect(x, y + height - 1, width, 1);
}

/** The place of a panel that has no picture. */
function markEmpty(context, id, { x, y, width, height }, factor) {
    context.strokeStyle = '#bbbbbb';
    context.strokeRect(x + 2.5, y + 2.5, width - 5, height - 5);
    context.font = `${Math.max(9, 14 * factor)}px sans-serif`;
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.fillStyle = INK;
    context.fillText(`${kindLabel(typeOfTile(id))}: not drawn`, x + width / 2, y + height / 2);
}

/**
 * The composed layout as a PNG data URL: the rows as placed, `width` by `height` (the page is taller than its window when it has several rows), at
 * most 8192 high. A taller picture is scaled down as a whole (the plot images themselves stay at scale 1).
 * @param {Object<string, string>} images - plot id to its PNG data URL
 * @param {Object<string, {x: number, y: number, width: number, height: number}>} places
 * @param {{width: number, height: number, others?: Object<string, object>}} size - the whole picture, and the places of the panels that are no plot of it
 * @param {{makeCanvas?: Function, loadImage?: Function}} [env] - passed in for a test
 * @returns {Promise<{png: string, scaled: boolean, cut: number}>} `cut`: how many plots go on below their tile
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
    let cut = 0;
    for (const [id, place] of Object.entries({ ...size.others, ...places })) {
        const at = { x: place.x * factor, y: place.y * factor, width: place.width * factor, height: place.height * factor };
        if (!images[id]) { markEmpty(context, id, at, factor); continue; }
        const img = await loadImage(images[id]);
        const [wide, high] = [img.naturalWidth || place.width, img.naturalHeight || place.height];
        const ratio = at.width / wide;
        if (high * ratio <= at.height + 1) { context.drawImage(img, at.x, at.y, at.width, high * ratio); continue; }
        context.drawImage(img, 0, 0, wide, at.height / ratio, at.x, at.y, at.width, at.height);
        markCut(context, at, factor);
        cut += 1;
    }
    return { png: canvas.toDataURL('image/png'), scaled: factor < 1, cut };
}
