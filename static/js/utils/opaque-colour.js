/** Pure, so that the figure's edits (panels/plot-utilities/grouping-look.js) and the draw (large-3d-look.js) share it: large-3d-083.md 3.1. */
/**
 * A colour with its alpha removed. A translucent colour anywhere in a 3D scene turns depth blending on (the fork's order-independent
 * transparency), which would defeat the translucency cap; the opacity of a large 3D plot is marker.opacity alone.
 */
export function opaqueColour(c) {
  if (typeof c !== 'string') return c;
  const m = c.match(/^rgba\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*[\d.]+\s*\)$/i);
  if (m) return `rgb(${m[1]}, ${m[2]}, ${m[3]})`;
  if (/^#[0-9a-f]{8}$/i.test(c)) return c.slice(0, 7);
  if (/^#[0-9a-f]{4}$/i.test(c)) return c.slice(0, 4);
  return c;
}
