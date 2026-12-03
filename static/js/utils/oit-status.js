/**
 * What a 3D plot says when its transparency is not blended by depth.
 *
 * The bundled Plotly blends the translucent points of a 3D scatter by depth (order-independent transparency) and
 * reports how it draws: `getOITStatus()` of the scene, and a `plotly_oitstatus` event with the same fields and the
 * scene's id. `mode` is 'none' (nothing translucent), 'legacy' (the old pass: points blended in draw order) or a
 * depth-blending mode. 'legacy' is a fallback when the browser lacks what the depth blending needs (`reason`); it is also
 * what `oit: 'off'` and a scene with nothing it can blend report, which the user is not told about.
 * Pure: the strip itself is set in panel-surface.js.
 */

/** Why the browser cannot blend by depth, as the end of "Transparency drawn in draw order: ...". */
const WHY = Object.freeze({
  'no-float-target': 'this browser lacks float render targets',
  'no-float-blend': 'this browser cannot blend float render targets',
  'alloc-failed': 'the graphics memory it needs could not be allocated',
  'no-highp-fragment': 'this browser lacks high precision shaders',
  'few-texture-units': 'this browser has too few texture units',
  'webgl2-context': 'this graphics context is not supported',
  'probe-failed': 'its graphics feature test failed'
});

/** Reasons of a 'legacy' mode that are a choice or a scene without an OIT object, not the browser falling short. */
const NOT_A_FALLBACK = Object.freeze(['off', 'no-oit-objects']);

/**
 * The status strip tag for an OIT status, or null when nothing needs saying.
 * @param {{mode?: string, reason?: string|null}|null|undefined} status
 * @returns {{text: string, title: string, severity: string, pop: {text: string}}|null}
 */
export function oitTag(status) {
  if (!status || status.mode !== 'legacy' || NOT_A_FALLBACK.includes(status.reason)) return null;
  const why = WHY[status.reason] || 'this browser\'s graphics do not support it';
  const sentence = `Transparency drawn in draw order: ${why}`;
  return {
    text: 'Transparency in draw order', title: sentence, severity: 'notice',
    pop: { text: `${sentence}. Where translucent points overlap, the one drawn last shows on top, whatever its depth.` }
  };
}
