/**
 * The plot display defaults of the site, from the effective policy (annzarro/server/display.py): the point size and opacity a new plot
 * starts with, and the two settings of the automatic point style (utils/auto-opacity.js, utils/point-style.js). The policy resolves
 * the config file and the admin's overlay, so a value set on the admin Settings page reaches the page without a restart. A value
 * that is missing or out of range leaves what Config.DEFAULTS holds (the shipped default, or what /api/v1/config said).
 */

/** Config.DEFAULTS name -> [policy key, minimum, maximum]; the limits are those of annzarro/server/display.py. */
// export-unused-ok: held by the Node tests
export const DISPLAY_KEYS = Object.freeze({
  POINT_SIZE: ['ui.defaults.point_size', 0.4, 20],
  POINT_OPACITY: ['ui.defaults.point_opacity', 0.002, 1],
  AUTO_OPACITY_LEVEL: ['ui.defaults.auto_opacity_level', 0.02, 2],
  AUTO_SIZE_SCALE: ['ui.defaults.auto_size_scale', 0.25, 4]
});

/**
 * Put the policy's display values into `defaults`.
 * @param {(key: string) => *} get - Policy.get
 * @param {Object} defaults - Config.DEFAULTS
 * @returns {boolean} whether a value changed
 */
// export-unused-ok: held by the Node tests
export function applyDisplayPolicy(get, defaults) {
  let changed = false;
  for (const [name, [key, min, max]] of Object.entries(DISPLAY_KEYS)) {
    const v = get(key);
    if (typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max && defaults[name] !== v) {
      defaults[name] = v;
      changed = true;
    }
  }
  return changed;
}

/** Apply now, and again whenever the policy changes (a new plot reads the defaults; a plot open keeps its style until it is followed). */
export function followDisplayPolicy(policy, defaults) {
  const apply = () => applyDisplayPolicy((key) => policy.get(key), defaults);
  apply();
  return policy.onChange(apply);
}
