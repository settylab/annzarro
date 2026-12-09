/**
 * Automatic 3D opacity where the browser cannot blend by depth.
 *
 * A translucent 3D scatter is drawn by depth blending (order-independent transparency); where the browser lacks what that needs, the
 * scene says so (`plotly_oitstatus`, utils/oit-status.js) and falls back to blending in draw order, which is wrong at low alpha. The
 * automatic opacity of such a panel is then 1 (point-style.js noteBlendFallback), and the style is followed again.
 */
import { noteBlendFallback } from './point-style.js';

/** Reasons of a 'legacy' mode that are a choice or a scene without something to blend, not the browser falling short (oit-status.js). */
const NOT_A_FALLBACK = Object.freeze(['off', 'no-oit-objects']);

// the status handler attached to each graph
const HANDLERS = new WeakMap();

/** Whether a scene's OIT status says the browser could not blend by depth. */
// export-unused-ok: held by the Node tests
export function isBlendFallback(status) {
  return !!status && status.mode === 'legacy' && !NOT_A_FALLBACK.includes(status.reason);
}

/**
 * Follow the scene's depth-blending status for `settings`' panel: when it changes, record it and call `follow` (the debounced style pass).
 * Reads the status now and again on every `plotly_oitstatus`; replaces a handler attached before.
 * @param {HTMLElement} gd - the Plotly graph div
 * @param {Object} settings
 * @param {Function} follow
 */
export function followBlendFallback(gd, settings, follow) {
  if (!gd || typeof gd.on !== 'function') return;
  const before = HANDLERS.get(gd);
  if (before && typeof gd.removeListener === 'function') gd.removeListener('plotly_oitstatus', before);
  HANDLERS.delete(gd);
  if (!settings.z) { noteBlendFallback(settings, false); return; }
  const handler = (status) => { if (noteBlendFallback(settings, isBlendFallback(status))) follow(); };
  HANDLERS.set(gd, handler);
  gd.on('plotly_oitstatus', handler);
  const scene = gd._fullLayout && gd._fullLayout.scene && gd._fullLayout.scene._scene;
  handler(scene && typeof scene.getOITStatus === 'function' ? scene.getOITStatus() : null);
}
