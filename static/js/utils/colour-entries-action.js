/**
 * The choice of what a Cell or Gene Plot does past 64 categories (`colorsPast`: Similar colors, Other, Repeat colors), offered by
 * the colour-entries tag's pop-over and by Plot options, Legend. The tag says what was drawn (`drawn`); the choice is made through
 * the plot's own settings (`__azSetColoursPast`, panels/plot-utilities/plot-aesthetics-menu.js), so Undo and links see it like any
 * option. The strip's action names are `colours-past:<choice>`.
 */

/** The strip's actions that choose what happens past 64 categories. */
export const PAST_ACTION = 'colours-past:';

/** What the plot drew of its many-category colour column now (`entriesStatusTag`'s `drawn`, kept by the palette menu's select), or null. */
export function drawnColourEntries(host) {
    const select = host && host.id ? document.getElementById(host.id.replace(/^plot-container-/, 'category-palette-')) : null;
    return (select && select._colourEntries) || null;
}

/** Whether a strip action is one of the choices. */
function isPastAction(action) {
    return typeof action === 'string' && action.startsWith(PAST_ACTION);
}

/** Whether the plot of `host` takes the choice now. */
export function pastAvailable(action, host) {
    return isPastAction(action) && !!host && typeof host.__azSetColoursPast === 'function';
}

/** Make the choice. @returns {boolean} whether it was made */
export function runPast(action, host) {
    if (!pastAvailable(action, host)) return false;
    host.__azSetColoursPast(action.slice(PAST_ACTION.length));
    return true;
}
