/**
 * The automatic point opacity: the opacity at which the densest pixels of a plot reach a fixed coverage
 * (design-091-auto-opacity.md).
 *
 *   k  = n * s^2 / A                 mean overdraw: n points in view, s the size drawn (px), A the area they cover (px^2)
 *   a* = 1 - exp(-level / k)         the dense pixel (about D times the mean) reaches the coverage 1 - e^(-c); level = c / D
 *   a  = clamp(a*, FLOOR, base)      rounded to 2 significant digits
 *
 * `level` is the site setting `ui.defaults.auto_opacity_level` (default 0.2, the operator's choice on the comparison
 * sheet: D = 10, c = 2, a dense pixel reaches 86%). `base` is the site default opacity (1): the cap for few points, no
 * longer a multiplier. `size` is the size drawn, the automatic one or one the user set.
 *
 * FLOOR: the 2D canvas keeps 8 bits per channel, so a fragment of alpha a stops changing a pixel once its coverage
 * reaches 1 - 1/(510 a): 0.90 at 0.02, 0.61 at 0.005. Below about 0.02 no number of stacked points reaches the target.
 *
 * 3D (scatter3d blends by depth, order independent): the same rule with the 3D size and area; a value of SNAP_3D or
 * more is drawn as 1, so small 3D plots stay on the opaque path.
 */
import { roundSig } from './slider-scales.js';

/** Default of the site setting: c / D. */
export const AUTO_OPACITY_LEVEL = 0.2;
/** The lowest automatic opacity. */
// export-unused-ok: held by the Node tests
export const AUTO_OPACITY_FLOOR = 0.02;
/** In 3D an automatic value from here up is 1 (the opaque path). */
const AUTO_OPACITY_SNAP_3D = 0.9;

/**
 * @param {Object} p
 * @param {number} p.n - points in view (drawn)
 * @param {number} p.size - the size drawn, in px
 * @param {number} p.area - the area the points cover, in CSS px^2
 * @param {boolean} [p.is3D]
 * @param {number} [p.base] - the site default opacity: the cap
 * @param {number} [p.level] - c / D
 * @returns {number}
 */
export function autoOpacity({ n, size, area, is3D = false, base = 1, level = AUTO_OPACITY_LEVEL }) {
  const cap = Math.min(1, Math.max(AUTO_OPACITY_FLOOR, base));
  if (!(n > 0) || !(size > 0) || !(area > 0) || !(level > 0)) return cap;
  const overdraw = n * size * size / area;
  const value = roundSig(Math.min(cap, Math.max(AUTO_OPACITY_FLOOR, 1 - Math.exp(-level / overdraw))));
  return is3D && value >= AUTO_OPACITY_SNAP_3D ? 1 : value;
}
