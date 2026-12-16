/**
 * The choice of what a Cell or Gene Plot does past 64 categories (`colorsPast`: Similar colors, Other, Repeat colors), offered by
 * the colour-entries tag's pop-over and by Plot Options, ▸ Legend. The tag says what was drawn (`drawn`); the choice is made through
 * the plot's own settings (`__azSetColoursPast`, plot-aesthetics-menu.js), so Undo and links see it like any option.
 */
import { statusTagOf } from '../../utils/panel-surface.js';
import { COLOUR_ENTRIES_TAG, PAST_ACTION } from '../../utils/colour-entries-table.js';

/** What the plot drew of its many-category colour column now (`entriesStatusTag`'s `drawn`), or null: nothing is combined. */
export function drawnColourEntries(host) {
    const tag = statusTagOf(host, COLOUR_ENTRIES_TAG);
    return (tag && tag.drawn) || null;
}

/** Whether a strip action is one of the choices. */
export function isPastAction(action) {
    return typeof action === 'string' && action.startsWith(PAST_ACTION);
}

/** Whether the plot of `host` takes the choice now. */
export function pastAvailable(action, host) {
    return isPastAction(action) && !!host && typeof host.__azSetColoursPast === 'function';
}

/** Make the choice. */
export function runPast(action, host) {
    if (pastAvailable(action, host)) host.__azSetColoursPast(action.slice(PAST_ACTION.length));
}
