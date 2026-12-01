/**
 * The colour of a signed statistic (z-score mean, mean difference vs. rest): the map is red-blue and the scale is centred on 0 unless
 * the user picked a map. One rule for the two plots that colour by such a statistic: the Cell-Gene Plot reads it where it reads its
 * style (panels/cell-gene/options.js, no stored map is a default), the Gene Plot, whose colour settings are always stored, applies it
 * when the colour's statistic changes (`signedColourPatch`) and takes it back when the statistic stops being signed, as long as the user
 * has not moved the map or the centre meanwhile. A map the user picked, a locked range, and any stored setting of an older link are never touched.
 *
 * Pure (no DOM, no page state), so Node tests hold it.
 */

/** The statistics whose values are signed: both ends of the colour bar mean something. */
const SIGNED_STATISTICS = Object.freeze(['zscore_mean', 'mean_vs_rest']);

/** The map a signed colour starts on, centred on 0. */
export const SIGNED_SCALE = 'RdBu';

/** Whether a statistic is signed. */
export const isSignedStatistic = (stat) => SIGNED_STATISTICS.includes(stat);

/**
 * The colour settings a Gene Plot takes when its colour's statistic changed, or null when nothing changes.
 *   - the statistic is signed and the plot is on its default map, not centred and not locked: RdBu, centred, with a note
 *     (`signedColourDefault`) that this was the plot's doing;
 *   - the statistic is no longer signed and the plot is still as that left it: the default map, not centred, no note;
 *   - the note is there but the user changed the map or the centre: only the note goes (what the user chose stays).
 * @param {Object} settings - the plot's settings (`color`, `colorScale`, `centeringActive`, `lockColorRange`, `signedColourDefault`)
 * @param {string} defaultScale - the map a new plot starts on
 * @returns {?Object} the fields to set (`undefined` removes one)
 */
export function signedColourPatch(settings, defaultScale) {
    const signed = !!settings.color && isSignedStatistic(settings.color.stat);
    const adopted = settings.signedColourDefault === true;
    if (signed && !adopted) {
        if (settings.colorScale !== defaultScale || settings.centeringActive || settings.lockColorRange) return null;
        return { colorScale: SIGNED_SCALE, centeringActive: true, signedColourDefault: true };
    }
    if (!signed && adopted) {
        const untouched = settings.colorScale === SIGNED_SCALE && settings.centeringActive === true;
        return untouched ? { colorScale: defaultScale, centeringActive: false, signedColourDefault: undefined } : { signedColourDefault: undefined };
    }
    if (signed && adopted && !(settings.colorScale === SIGNED_SCALE && settings.centeringActive === true)) return { signedColourDefault: undefined };
    return null;
}
