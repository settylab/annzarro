/**
 * Which of a plot's traces are the page's own: known by their `meta`, never by their name, for a dataset may name a group
 * "Focused cell" or "Not in table" too. (A legend's own marks, 'az-legend' and 'az-points', are in plot-make-helper.js.)
 */

/** `meta` of the marker on the focused cell or gene. */
export const FOCUS = 'az-focus';
/** `meta` of the ring of a focused cell the subset does not show. */
export const FOCUS_RING = 'focused-ring';
/** `meta` of the points a table link greys out. */
export const GREY = 'az-grey';

/** The trace that marks the focused cell or gene: a dot, or the ring of a cell outside the subset. */
export const isFocusTrace = (trace) => !!trace && (trace.meta === FOCUS || trace.meta === FOCUS_RING);

/** The ring of a focused cell the subset does not show. */
export const isRingTrace = (trace) => !!trace && trace.meta === FOCUS_RING;

/** The points a table link greys out. */
export const isGreyTrace = (trace) => !!trace && trace.meta === GREY;
