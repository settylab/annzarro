/**
 * The 3D scene's geometry, shared by the Cell-Gene Plot and the Cell Count Plot (plot unification M1; design 8.2). Pure but for
 * measuring a font in the page (text-box.js; Node has no page and uses a fitted line), and no Plotly. The scene's camera, aspect ratio, category axes and the labels and titles drawn as scene annotations
 * for a camera (Plotly cannot anchor a category label on its tick, so the panels draw them). Moved from
 * panels/cell-gene/draw.js, where the Count Plot's 3D imported it from.
 */
import { axisTicks } from './bars-3d.js';
import { measuredLineHeight } from './text-box.js';
import { plotlyText } from './escape-html.js';
import { MODEBAR_REMOVE } from './plot-theme.js';
import { DEFAULT_FONT } from './fonts.js';

/** A character's width in em, on average (as draw-annotations.js measures labels). */
export const CHAR_EM = 0.58;
/** A name as Plotly's text: tags, entities and %{...} are literal (utils/escape-html.js). */
export const esc = plotlyText;
export const fmt = (v) => String(Number(v.toPrecision(4)));


/** The camera of a new 3D point cloud: far enough that the axis titles, which stand outside the box, stay on a short canvas. */
export const CLOUD_CAMERA = Object.freeze({
    eye: Object.freeze({ x: 1.55, y: 1.55, z: 1.55 }), center: Object.freeze({ x: 0, y: 0, z: 0 }), up: Object.freeze({ x: 0, y: 0, z: 1 })
});
/** The camera of a new 3D view of bars (UX 6b). */
export const DEFAULT_CAMERA = Object.freeze({
    eye: Object.freeze({ x: 1.6, y: -1.6, z: 1.1 }), center: Object.freeze({ x: 0, y: 0, z: 0 }), up: Object.freeze({ x: 0, y: 0, z: 1 })
});
/** Above this many categories on an axis its labels are hidden; the hover names each bar (UX 6b). */
const LABELS_3D_MAX = 60;
/** x:y of the scene follows the bar counts, clamped to 1:4..4:1; z is this share of the longer side. */
const ASPECT_CLAMP = 4;
const ASPECT_Z = 0.6;

/** The scene's aspect ratio for `xCount` bars along x and `yCount` along y (the Count Plot's 3D shares it). */
function sceneAspect(xCount, yCount) {
    const ratio = Math.min(ASPECT_CLAMP, Math.max(1 / ASPECT_CLAMP, Math.max(xCount, 1) / Math.max(yCount, 1)));
    return ratio >= 1 ? { x: 1, y: 1 / ratio, z: ASPECT_Z } : { x: ratio, y: 1, z: ASPECT_Z };
}

/**
 * The gap, px, between a label and its tick on the box edge, on the label's side (Plot options ▸ Axes ▸ Padding, in 3D).
 * Plotly drops a scene annotation outside the axis ranges, so the anchor is ON the edge and the gap is a screen shift.
 */
const LABEL_GAP_PX = 4;
const PADDING_MAX = 40;
/** A z tick this close to the floor (a share of the z span) is not labelled: the floor corner is where the labels start. */
const Z_FLOOR_SKIP = 0.08;
const Z_TICKS = 5;
/** A capital letter's width in em (Arial's widest are about 0.72): the label band's width for the title's place. */
// export-unused-ok: the Node tests hold it (scene-3d.test.mjs); sceneLabels is its caller
export const LABEL_EM_MAX = 0.7;

/**
 * A scene axis of categories: grid lines at the bar centres, thinned, over a box that is exactly the cells. Plotly
 * centres a 3D tick label on its tick and has no anchor for it, and sets the axis title where its own labels end, so
 * both are hidden here and sceneLabels draws them.
 */
function sceneAxis(labels, positions, extent, th) {
    const base = {
        title: { text: '' }, color: th.textColor, gridcolor: th.gridColor, linecolor: th.axisColor, showticklabels: false,
        zeroline: false, showspikes: false, backgroundcolor: th.bgColor, range: [-0.5, Math.max(extent, 1) - 0.5], autorange: false
    };
    if (labels.length > LABELS_3D_MAX) return base;
    const ticks = axisTicks(labels, LABELS_3D_MAX);
    return { ...base, tickmode: 'array', tickvals: ticks.tickvals.map((k) => positions[k]), ticktext: ticks.ticktext };
}

/** About `count` round values from lo to hi (1, 2 or 5 times a power of ten apart), as an axis would tick them. */
function niceTicks(lo, hi, count) {
    if (!(hi > lo)) return [lo];
    const raw = (hi - lo) / Math.max(count, 1);
    const p = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 5, 10].map((m) => m * p).find((v) => v >= raw) || 10 * p;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)));
    return out;
}

const minus = (a, b) => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const unit = (a) => { const n = Math.hypot(a.x, a.y, a.z) || 1; return { x: a.x / n, y: a.y / n, z: a.z / n }; };
const cross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x });
const dot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;

/** The camera looked through: the default one when looking straight down or up, where the camera sets no screen right. */
function lookOf(camera) {
    const c0 = camera.center || DEFAULT_CAMERA.center;
    return Math.hypot(camera.eye.x - c0.x, camera.eye.y - c0.y) < 1e-6 ? DEFAULT_CAMERA : camera;
}

/** The screen's right and up in the scene (orthographic): forward x up, and right x forward. */
function screenAxes(camera) {
    const look = lookOf(camera);
    const forward = minus(look.center || DEFAULT_CAMERA.center, look.eye);
    const right = unit(cross(forward, look.up || DEFAULT_CAMERA.up));
    return { right, up: unit(cross(right, forward)) };
}

/** The screen's right in the scene: forward x up, in the frame Plotly's camera is given in. */
function screenRight(camera) {
    return cross(minus(camera.center || DEFAULT_CAMERA.center, camera.eye), camera.up || DEFAULT_CAMERA.up);
}

/** The anchors Justify may set (Plot options ▸ Axes, in 3D); Auto is none of them. */
const JUSTIFY = Object.freeze(['left', 'right', 'center']);

/**
 * Where each category axis's labels go for a camera (operator: a label is never centred on its tick). Each axis's labels
 * run along the box edge nearer the camera, and the side of the screen that edge's middle falls on sets the anchor: on
 * the right a label starts at its tick (`left`), on the left it ends there (`right`), so it always runs outward, away
 * from the bars. One anchor per axis, so an axis never mixes them. Screen right is forward x up, in the scene's
 * normalised box (the aspect ratio, centred on 0), the frame Plotly's camera is given in. Side Fixed keeps the stored
 * edges; Justify Left, Right or Center sets the anchor.
 * @returns {{x: {edge: 'min'|'max', xanchor: string}, y: {edge: 'min'|'max', xanchor: string}}}
 */
function sceneLabelSides({ camera, aspect, options = {} }) {
    const look = lookOf(camera);
    const eye = look.eye;
    const center = look.center || DEFAULT_CAMERA.center;
    const right = screenRight(look);
    const side = (p) => (p.x * right.x + p.y * right.y > 0 ? 'left' : 'right');
    const fixed = options.side === 'fixed' && options.edges ? options.edges : null;
    const yEdge = fixed ? fixed.x : eye.y < center.y ? 'min' : 'max';
    const xEdge = fixed ? fixed.y : eye.x < center.x ? 'min' : 'max';
    const half = (edge, len) => (edge === 'min' ? -len / 2 : len / 2);
    const justify = JUSTIFY.includes(options.justify) ? options.justify : null;
    const anchor = (p) => justify || side(p);
    return {
        x: { edge: yEdge, xanchor: anchor({ x: 0, y: half(yEdge, aspect.y) }) },
        y: { edge: xEdge, xanchor: anchor({ x: half(xEdge, aspect.x), y: 0 }) }
    };
}

/**
 * The edges the labels are on for a camera (Auto's choice), as Side Fixed stores them: `{x, y}`, each 'min' or 'max', the
 * edge across the box from that axis's labels.
 */
export function labelEdges(camera, aspect) {
    const sides = sceneLabelSides({ camera, aspect });
    return { x: sides.x.edge, y: sides.y.edge };
}

/**
 * The angle on screen (Plotly's textangle: degrees, clockwise, turned to read left to right, -90 to 90) of the edge an axis's labels stand on, as drawn (Rotation ▸ Along the axis; the edge's two ends projected as Plotly's camera does, in perspective, in the scene's box) and which way is out of the box there: `outward` is the screen direction
 * (x right, y down) from the edge's middle away from the box's centre line.
 */
// export-unused-ok: the Node tests hold it (scene-3d.test.mjs); sceneLabels is its caller
export function edgeOnScreen(dim, edge, aspect, camera) {
    const look = lookOf(camera);
    const eye = look.eye;
    const forward = unit(minus(look.center || DEFAULT_CAMERA.center, eye));
    const right = unit(cross(forward, look.up || DEFAULT_CAMERA.up));
    const up = cross(right, forward);
    const across = edge === 'min' ? -0.5 : 0.5;
    const at = (t) => (dim === 'x' ? { x: t * aspect.x, y: across * aspect.y, z: -0.5 * aspect.z }
        : { x: across * aspect.x, y: t * aspect.y, z: -0.5 * aspect.z });
    const screen = (p) => { const v = minus(p, eye); const depth = dot(v, forward) || 1e-9; return { x: dot(v, right) / depth, y: dot(v, up) / depth }; };
    const a = screen(at(-0.5));
    const b = screen(at(0.5));
    let deg = Math.atan2(-(b.y - a.y), b.x - a.x) * 180 / Math.PI;
    if (deg > 90) deg -= 180;
    if (deg <= -90) deg += 180;
    // out of the box: from the middle of the opposite edge to the middle of this one, on screen (y down)
    const mid = screen(at(0));
    const opposite = screen(dim === 'x' ? { x: 0, y: -across * aspect.y, z: -0.5 * aspect.z } : { x: -across * aspect.x, y: 0, z: -0.5 * aspect.z });
    return { angle: Math.round(deg * 10) / 10, outward: { x: mid.x - opposite.x, y: -(mid.y - opposite.y) } };
}

/**
 * Rotation ▸ Across the axis: perpendicular to the edge on screen, each name running straight out of the box from its
 * tick, so names along a dense edge stand side by side instead of end to end. Its angle; the end at the tick is
 * `anchorFor`'s, like every angle's.
 */
function acrossAxis(dim, edge, aspect, camera) {
    let deg = edgeOnScreen(dim, edge, aspect, camera).angle + 90;
    if (deg > 90) deg -= 180;
    return Math.round(deg * 10) / 10;
}

/** How near to along the edge (|d . o|, the text's direction against the edge's outward normal) the text runs with its anchor kept to the screen side: about 10 degrees. */
const ALONG_EDGE = 0.17;

/**
 * Which end of a label sits on its tick: the rule of design 8.2, a label always extends away from the scene.
 * `justify` (Left, Right, Center) sets it. Level text (angle 0) takes `side`, the anchor of the screen side the axis is on.
 * Any other angle: with d the direction the text runs on screen (x right, y down, Plotly's clockwise angle) and o the
 * outward normal of the label's edge on screen, the text STARTS at its tick (`left`) when d . o > 0 and ENDS there
 * (`right`) when d . o < 0, so its far end is never nearer the box than its tick. Text that runs along the edge
 * (|d . o| under ALONG_EDGE) has neither end away: it keeps `side` when it runs more across the screen than down it, and
 * a text that runs more down it hangs down from its tick (starts there at a positive angle, ends there at a negative one).
 * @param {{angle: number, outward: {x: number, y: number}, side: 'left'|'right', justify?: string}} given
 * @returns {'left'|'right'|'center'}
 */
// export-unused-ok: the Node tests hold it (scene-3d.test.mjs); sceneLabels is its caller
export function anchorFor({ angle, outward, side, justify }) {
    if (JUSTIFY.includes(justify)) return justify;
    if (!angle) return side;
    const t = angle * Math.PI / 180;
    const n = Math.hypot(outward.x, outward.y) || 1;
    const along = (Math.cos(t) * outward.x + Math.sin(t) * outward.y) / n;
    if (Math.abs(along) < ALONG_EDGE) return Math.abs(Math.cos(t)) >= Math.abs(Math.sin(t)) ? side : (angle > 0 ? 'left' : 'right');
    return along > 0 ? 'left' : 'right';
}

/** What Plotly adds to a label's text line: its padding (1 px each side) and a border pixel. */
const BOX_PADDING_PX = 3;

/**
 * The height (px) of a label's box as Plotly draws it: the font's line, measured in the page for the font that is really
 * drawn (utils/text-box.js), and 3 px of padding. Where nothing can be measured (Node, a font still loading) it is the line of
 * Open Sans, the app's own font: 1.35 x size, fitted to the rendered annotations for 8 to 24 px text (within a pixel). The
 * placement of a turned label uses it, since the corner anchor's offset to the near edge's middle is half of it.
 * @param {number} fontPx
 * @param {string} [family] - the CSS font family of the labels
 */
// export-unused-ok: the Node tests model the box with it
export function boxHeight(fontPx, family = '') {
    const line = family ? measuredLineHeight(fontPx, family) : null;
    return (line === null ? fontPx * 1.35 + 0.5 : line) + BOX_PADDING_PX;
}

const rounded = (v) => Math.round(v * 1000) / 1000 + 0;

/**
 * Where a label stands on its tick: the centre-line rule (design 8.2). The label's centre line (along its text) passes
 * through its tick, and its near short edge is `pad` px from the tick along the text's own direction, for every angle and
 * every camera. Plotly anchors the BOUNDING BOX of a turned label, not the text, so the anchor is the box corner that the
 * near short edge's end reaches and the shift adds the way from that corner to the edge's middle. With `s` +1 when the text
 * starts at the tick (xanchor left) and -1 when it ends there, `t` the clockwise angle, d = (cos t, sin t) and
 * n = (-sin t, cos t) (screen, y down), `h` the line's height: the edge's middle M = tick + pad * s * d; the box corner on
 * the near side is M - (h/2) * (sx * |sin t|, sy * |cos t|), where sx is s (the box's left for a text that starts at the
 * tick) and sy is -1 (top) when the near end is above (s * sin t > 0), else +1. None of it depends on the text's width.
 * A level label (angle 0) keeps the middle anchor and the plain padding; a vertical one is centred on its tick; a centred
 * label (Justify Center) has no near end and stands on the tick.
 * @param {{xanchor: 'left'|'right'|'center', angle: number, pad: number, lineHeight: number}} given
 * @returns {{xanchor: string, yanchor: string, xshift: number, yshift: number}} (`yshift` points up, as Plotly's)
 */
// export-unused-ok: the Node tests hold it (scene-3d.test.mjs); sceneLabels is its caller
export function placeLabel({ xanchor, angle, pad, lineHeight }) {
    if (xanchor === 'center') return { xanchor, yanchor: 'middle', xshift: 0, yshift: 0 };
    const s = xanchor === 'left' ? 1 : -1;
    if (!angle) return { xanchor, yanchor: 'middle', xshift: s * pad, yshift: 0 };
    const t = angle * Math.PI / 180;
    const sin = Math.sin(t);
    const cos = Math.cos(t);
    const vertical = Math.abs(cos) < 1e-9;
    const half = lineHeight / 2;
    const down = s * sin > 0;            // the near end is the top of the box (screen y down)
    const x = pad * s * cos + (vertical ? 0 : -s * half * Math.abs(sin));
    const y = pad * s * sin + (down ? -1 : 1) * half * Math.abs(cos);
    return { xanchor: vertical ? 'center' : xanchor, yanchor: down ? 'top' : 'bottom', xshift: rounded(x), yshift: rounded(-y) };
}

/**
 * How far a label reaches from its tick along `u` (a unit vector on screen, y down), px: the most any corner of the
 * label's bounding box (the box Plotly draws and anchors, as placeLabel puts it) lies along `u`, for a label of `width` px.
 * The title is a box of its own, so it clears the labels' bounding boxes, not the turned text inside. At angle 0 the old
 * estimate (the padding, the width and the whole height projected on `u`) stays, so a plot at its defaults draws its titles
 * where it always did.
 */
function bandAlong(u, { xanchor, angle, pad, lineHeight, width }) {
    if (!angle) return pad + width * Math.abs(u.x) + lineHeight * Math.abs(u.y);
    const t = angle * Math.PI / 180;
    const d = { x: Math.cos(t), y: Math.sin(t) };
    const s = xanchor === 'left' ? 1 : xanchor === 'right' ? -1 : 0;
    // the box's centre from its near edge's middle (pad along the text), and the bounding box's half sizes
    const centre = { x: pad * s * d.x + s * (width / 2) * d.x, y: pad * s * d.y + s * (width / 2) * d.y };
    const hx = (width * Math.abs(d.x) + lineHeight * Math.abs(d.y)) / 2;
    const hy = (width * Math.abs(d.y) + lineHeight * Math.abs(d.x)) / 2;
    const best = centre.x * u.x + centre.y * u.y + hx * Math.abs(u.x) + hy * Math.abs(u.y);
    return Math.max(0, best);
}

/**
 * The 3D labels' options as the drawing reads them, in one place: the shared Plot options' Axes fields (WP-5a;
 * cell-gene/options.js PLOT_OPTION_FIELDS): `labels3d` (side, edges, justify, rotation and angle, padding), and the gene and
 * group label switches (`annotations.labels`). `rotation` comes back as 'horizontal', 'along', 'across', 'xvertical' (the x labels at 90, the y labels level) or the angle.
 * @param {Object} model - the drawing model
 * @returns {{side?: string, edges?: Object, justify?: string, rotation: ('horizontal'|'along'|'xvertical'|number), padding: number,
 *   show: {genes: boolean, groups: boolean}}}
 */
// export-unused-ok: the 3D labels' options in one place, for the Node tests and any later reader of the schema's fields
export function labelOptions3d(model) {
    const l3 = (model && model.labels3d) || {};
    const shown = (model && model.annotations && model.annotations.labels) || {};
    // Rotation ▸ Angle is its angle (a number); the others by name
    const angle = typeof l3.angle === 'number' && Number.isFinite(l3.angle) ? Math.max(-90, Math.min(90, l3.angle)) : 0;
    const rotation = l3.rotation === 'along' || l3.rotation === 'across' || l3.rotation === 'xvertical' ? l3.rotation
        : l3.rotation === 'angle' ? angle : typeof l3.rotation === 'number' && Number.isFinite(l3.rotation) ? l3.rotation : 'horizontal';
    const padding = typeof l3.padding === 'number' && Number.isFinite(l3.padding) ? Math.max(0, Math.min(PADDING_MAX, l3.padding)) : LABEL_GAP_PX;
    return { ...l3, rotation, padding, show: { genes: shown.genes !== false, groups: shown.groups !== false } };
}

/**
 * The labels as scene annotations for a camera (figure3d's `labels3d`, again for each camera the user turns to):
 * - each category label at its tick on the near edge of the box, on the floor, anchored by sceneLabelSides and Padding
 *   px off it, at the Rotation's angle (Horizontal, Along the axis, or an angle);
 * - each axis's title at the middle of that edge, moved on screen along the edge's outward normal past the label band
 *   (labels estimated at CHAR_EM per character; with the labels hidden, by the padding alone);
 * - the height's labels and title on the vertical edge at the left of the screen, ending at the edge; the tick at the
 *   floor is not labelled, since the floor corner is where the category labels start (operator: the 0 collided).
 * An axis whose labels are hidden (Plot options ▸ Labels) has neither labels nor title.
 * @param {{x: {labels, positions, extent, title, show?, showLabels?, showTitle?}, y: {...}, aspect, z: number, zTicks?: number[],
 *   zRange?: number[], zTitle?: string, showZLabels?: boolean, showZTitle?: boolean, font: Object, options?: Object}} spec - `show`
 *   false leaves an axis out; `showLabels`, `showTitle`, `showZLabels` and `showZTitle` (Plot options' Tick labels and Axis titles) false leave out that part - `options` is labelOptions3d's
 * @param {{eye, center?, up?}} camera
 * @returns {Object[]}
 */
export function sceneLabels(spec, camera) {
    const opts = spec.options || {};
    const pad = typeof opts.padding === 'number' ? opts.padding : LABEL_GAP_PX;
    const sides = sceneLabelSides({ camera, aspect: spec.aspect, options: opts });
    const out = [];
    const edgeAt = (edge, extent) => (edge === 'min' ? -0.5 : Math.max(extent, 1) - 0.5);
    const fontPx = (spec.font && spec.font.size) || 12;
    const lineH = fontPx * 1.3;
    const boxH = boxHeight(fontPx, spec.font && spec.font.family);
    for (const dim of ['x', 'y']) {
        const axis = spec[dim];
        if (axis.show === false) continue;
        const labelsOn = axis.showLabels !== false;
        const titleOn = axis.showTitle !== false;
        const other = spec[dim === 'x' ? 'y' : 'x'];
        const across = edgeAt(sides[dim].edge, other.extent);
        const shown = labelsOn && axis.labels.length <= LABELS_3D_MAX;
        const edgeShape = edgeOnScreen(dim, sides[dim].edge, spec.aspect, camera);
        const angle = opts.rotation === 'across' ? acrossAxis(dim, sides[dim].edge, spec.aspect, camera)
            : opts.rotation === 'along' ? edgeShape.angle
            : opts.rotation === 'xvertical' ? (dim === 'x' ? 90 : 0) : typeof opts.rotation === 'number' ? opts.rotation : 0;
        const xanchor = anchorFor({ angle, outward: edgeShape.outward, side: sides[dim].xanchor, justify: opts.justify });
        if (axis.title && titleOn) {
            // square to the edge as drawn (in perspective; x right, y down), on the side out of the box: the label band is
            // a strip along the edge, so this is the shortest way past it
            const e = edgeShape.angle * Math.PI / 180;
            let ux = -Math.sin(e);
            let uy = Math.cos(e);
            if (ux * edgeShape.outward.x + uy * edgeShape.outward.y < 0) { ux = -ux; uy = -uy; }
            // the label band's depth along that direction: a label is a w x lineH box turned by its angle, its widths
            // at a capital's em (names are often capitals, which CHAR_EM's average under-reads)
            const longest = shown ? axis.labels.reduce((m, l) => (String(l).length > m ? String(l).length : m), 0) : 0;
            const band = shown ? bandAlong({ x: ux, y: uy }, { xanchor, angle, pad, lineHeight: angle ? boxH : lineH, width: longest * LABEL_EM_MAX * fontPx }) : 0;
            const titleW = String(axis.title).length * CHAR_EM * (fontPx + 1);
            const push = band + pad + (titleW / 2) * Math.abs(ux) + (lineH / 2) * Math.abs(uy);
            let mid = (Math.max(axis.extent, 1) - 1) / 2;
            if (opts.rotation === 'xvertical' && dim === 'y') {
                // the upright x names hang from the x edge across the corner it shares with this edge: the title moves
                // three quarters of the way along the edge, away from that corner, to clear them
                const hi = Math.max(axis.extent, 1) - 0.5;
                const corner = sides.x.edge === 'min' ? -0.5 : hi;
                mid = corner + 0.75 * ((corner === -0.5 ? hi : -0.5) - corner);
            }
            out.push({ name: `${dim} title`, x: dim === 'x' ? mid : across, y: dim === 'x' ? across : mid, z: spec.z, text: axis.title,
                showarrow: false, xanchor: 'center', yanchor: 'middle', font: { ...spec.font, size: fontPx + 1 },
                // Plotly's yshift is up
                xshift: Math.round(ux * push), yshift: Math.round(-uy * push), textangle: 0 });
        }
        if (!shown) continue;
        const ticks = axisTicks(axis.labels, LABELS_3D_MAX);
        const place = placeLabel({ xanchor, angle, pad, lineHeight: boxH });
        ticks.tickvals.forEach((k, n) => {
            const at = axis.positions[k];
            out.push({ name: `${dim} label`, x: dim === 'x' ? at : across, y: dim === 'x' ? across : at, z: spec.z,
                text: esc(ticks.ticktext[n]), showarrow: false, font: spec.font, textangle: angle, yshift: 0, ...place });
        });
    }
    if (spec.zTicks && spec.zTicks.length) out.push(...zLabels(spec, camera, pad, fontPx, lineH));
    return out;
}

/** The height's tick labels and title on the floor corner furthest left on screen, ending at its vertical edge. */
function zLabels(spec, camera, pad, fontPx, lineH) {
    const { right } = screenAxes(camera);
    const X = Math.max(spec.x.extent, 1) - 0.5;
    const Y = Math.max(spec.y.extent, 1) - 0.5;
    const xMid = (X - 0.5) / 2;
    const yMid = (Y - 0.5) / 2;
    const corners = [[-0.5, -0.5], [X, -0.5], [-0.5, Y], [X, Y]];
    const screenX = ([x, y]) => ((x - xMid) / (X + 0.5)) * spec.aspect.x * right.x + ((y - yMid) / (Y + 0.5)) * spec.aspect.y * right.y;
    const [cx, cy] = corners.reduce((a, b) => (screenX(b) < screenX(a) ? b : a));
    const [lo, hi] = spec.zRange;
    const out = [];
    const labelled = spec.zTicks.filter((v) => v - lo > Z_FLOOR_SKIP * (hi - lo));
    let widest = 0;
    for (const v of spec.showZLabels === false ? [] : labelled) {
        const text = fmt(v);
        widest = Math.max(widest, text.length);
        out.push({ name: 'z label', x: cx, y: cy, z: v, text, showarrow: false, font: spec.font, xanchor: anchorFor({ angle: 0, outward: { x: -1, y: 0 }, side: 'right' }), yanchor: 'middle',
            xshift: -pad, yshift: 0, textangle: 0 });
    }
    if (spec.zTitle && spec.showZTitle !== false) {
        out.push({ name: 'z title', x: cx, y: cy, z: (lo + hi) / 2, text: spec.zTitle, showarrow: false, font: { ...spec.font, size: fontPx + 1 },
            xanchor: 'center', yanchor: 'middle', textangle: -90,
            xshift: -Math.round(pad + widest * CHAR_EM * fontPx + pad + lineH / 2), yshift: 0 });
    }
    return out;
}

// --- the scene's figure

/** The scene axis made plain: no grid, line or panes (Plot options' Axis box off). */
const boxless = (axis) => ({ ...axis, showgrid: false, showline: false, zeroline: false, showbackground: false });

/**
 * The 3D figure of bars, laid out once for both panels (design 8.2): the layout (backgrounds, font, margins, the two category axes
 * by `sceneAxis`, the height axis with an explicit range from the bars, `niceTicks`, its labels and title hidden because
 * `sceneLabels` draws them, the manual aspect, the camera, the annotations), the config that takes Plotly's own camera buttons
 * away, and the label spec the camera watcher re-places the labels from. The panel makes the bars (`bars`, a mesh3d of
 * utils/bars-3d.js: its heights, colors, hover and colour bar) and what is its own (`legendTraces`).
 * @param {Object} given
 * @param {Object} given.bars - the mesh3d trace; `lighting` is flattened here when `view3d.lighting` is false
 * @param {[number, number]} given.zRange - the bars' extent in height (bars3d's `zRange`)
 * @param {{labels: string[], positions: number[], extent: number, title: string, show?: boolean}} given.x - the category axis along x; `title` is escaped
 * @param {Object} given.y - the same along y
 * @param {string} given.zTitle - the height's title, escaped
 * @param {Object} given.th - the plot theme (styleTheme): colors, font
 * @param {Object} [given.camera] - the stored camera; the default one when absent
 * @param {Object[]} [given.legendTraces] - the panel's extra traces (the Count Plot's level markers)
 * @param {Object} [given.legendTitle] - the legend's title, when the panel has a level legend
 * @param {string} [given.title] - the plot's title (unescaped); the Cell-Gene Plot draws its own, the Count Plot's is drawn by applyPlotStyle
 * @param {Object} [given.labelOptions] - labelOptions3d's: the labels' side, justification, rotation, padding
 * @param {string} given.uirevision - the panel's own, so a redraw in place keeps the camera on screen
 * @param {{box?: boolean, lighting?: boolean, zTickCount?: number}} [given.view3d] - Plot options' 3D section and Ticks per axis
 * @returns {{data: Object[], layout: Object, config: Object, labels3d: Object}}
 */
export function sceneFigure({ bars, zRange, x, y, zTitle, th, camera, legendTraces = [], legendTitle = null, title = '', labelOptions = null, uirevision, view3d = {} }) {
    if (view3d.lighting === false) bars.lighting = { ambient: 1, diffuse: 0, specular: 0, roughness: 1, fresnel: 0 };
    const aspect = sceneAspect(x.extent, y.extent);
    const frame = (axis) => (view3d.box === false ? boxless(axis) : axis);
    // the height's axis: a range over the bars from the floor (0, or below it), round ticks, labelled by sceneLabels
    const zLo = Math.min(0, zRange[0]);
    const zTop = Math.max(0, zRange[1]);
    const zHi = zTop > zLo ? zTop + 0.02 * (zTop - zLo) : zLo + 1;
    const zTicks = niceTicks(zLo, zHi, view3d.zTickCount || Z_TICKS);
    const font = { color: th.textColor, size: th.fontSize || 12, family: th.fontFamily || DEFAULT_FONT };
    const labels3d = { x, y, aspect, z: zLo, zTicks, zRange: [zLo, zHi], zTitle, ...(labelOptions ? { options: labelOptions } : {}), font };
    const shownCamera = camera ? JSON.parse(JSON.stringify(camera)) : JSON.parse(JSON.stringify(DEFAULT_CAMERA));
    const layout = {
        paper_bgcolor: th.bgColor, plot_bgcolor: th.bgColor, showlegend: legendTraces.length > 0, hovermode: 'closest', uirevision,
        font: { family: font.family, size: font.size, color: th.textColor },
        margin: { l: 0, r: 0, t: title ? 40 : 10, b: 0 }, annotations: [],
        ...(legendTitle ? { legend: { title: legendTitle } } : {}),
        scene: {
            xaxis: frame(sceneAxis(x.labels, x.positions, x.extent, th)),
            yaxis: frame(sceneAxis(y.labels, y.positions, y.extent, th)),
            // Plotly's own z labels and title stand where they collide with the category labels at the floor corner, so
            // sceneLabels draws them (zLabels); the grid stays at the same ticks
            zaxis: frame({ title: { text: '' }, showticklabels: false, tickmode: 'array', tickvals: zTicks, range: [zLo, zHi], autorange: false,
                color: th.textColor, gridcolor: th.gridColor, linecolor: th.axisColor, zerolinecolor: th.axisColor, showspikes: false,
                backgroundcolor: th.bgColor }),
            aspectmode: 'manual', aspectratio: aspect,
            camera: shownCamera, annotations: sceneLabels(labels3d, shownCamera),
            bgcolor: th.bgColor
        }
    };
    if (title) layout.title = { text: esc(title), font: { color: th.textColor } };
    const config = { responsive: true, displaylogo: false, modeBarButtonsToRemove: [...MODEBAR_REMOVE, 'resetCameraDefault3d', 'resetCameraLastSave3d'] };
    return { data: [bars, ...legendTraces], layout, config, labels3d };
}

// --- the stored options of the labels

const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
const isNumber = (v) => typeof v === 'number' && Number.isFinite(v);

const LABEL_SIDES = Object.freeze(['auto', 'fixed']);
const LABEL_JUSTIFY = Object.freeze(['auto', 'left', 'right', 'center']);
const EDGES = Object.freeze(['min', 'max']);
/** The edges of the default camera, for a fixed Side stored without its own (draw.js labelEdges of DEFAULT_CAMERA). */
const DEFAULT_LABEL_EDGES = Object.freeze({ x: 'min', y: 'max' });

/**
 * The 3D labels' options (Plot options ▸ Axes, in 3D): `{side?: 'fixed', edges?: {x, y}, justify?: 'left'|'right'|'center',
 * rotation?: 'along'|'across'|'xvertical'|'angle', angle?: number, padding?: number}`, defaults left out; null when nothing but
 * defaults is left.
 */
export function cleanLabels3d(raw, problems) {
    if (!isObject(raw)) {
        problems.push('labels3d: not an object, left out');
        return null;
    }
    const out = {};
    if ('side' in raw && !LABEL_SIDES.includes(raw.side)) problems.push(`labels3d: side ${JSON.stringify(raw.side)} is not auto or fixed, auto used`);
    if ('justify' in raw && !LABEL_JUSTIFY.includes(raw.justify)) problems.push(`labels3d: justify ${JSON.stringify(raw.justify)} is not known, auto used`);
    if (raw.side === 'fixed') {
        const e = raw.edges;
        out.side = 'fixed';
        out.edges = isObject(e) && EDGES.includes(e.x) && EDGES.includes(e.y) ? { x: e.x, y: e.y } : { ...DEFAULT_LABEL_EDGES };
    }
    if (LABEL_JUSTIFY.includes(raw.justify) && raw.justify !== 'auto') out.justify = raw.justify;
    // Rotation: Horizontal (the default, absent), Along or Across the axis, or Angle with `angle` from -90 to 90 (Plotly's,
    // clockwise; 0 absent). A number as the rotation is read as an Angle of it
    if ('rotation' in raw) {
        if (raw.rotation === 'along' || raw.rotation === 'across' || raw.rotation === 'xvertical' || raw.rotation === 'angle') out.rotation = raw.rotation;
        else if (isNumber(raw.rotation)) { out.rotation = 'angle'; out.angle = raw.rotation; }
        else if (raw.rotation !== 'horizontal') problems.push(`labels3d: rotation ${JSON.stringify(raw.rotation)} is not known, horizontal used`);
    }
    if (out.rotation === 'angle') {
        const a = isNumber(out.angle) ? out.angle : isNumber(raw.angle) ? raw.angle : 0;
        if ('angle' in raw && !isNumber(raw.angle)) problems.push('labels3d: angle is not a number, 0 used');
        const clamped = Math.max(-90, Math.min(90, a));
        if (clamped !== 0) out.angle = clamped; else delete out.angle;
    }
    // Padding: px between a label and its tick, 0 to 40; 4 is the default (absent)
    if ('padding' in raw) {
        if (isNumber(raw.padding)) {
            const pad = Math.max(0, Math.min(40, raw.padding));
            if (pad !== 4) out.padding = pad;
        } else {
            problems.push('labels3d: padding is not a number, 4 used');
        }
    }
    return Object.keys(out).length ? out : null;
}
