/**
 * The words of the level limit (design-091-cgene-levels, Amendment 3d, I3), one vocabulary for every surface that meets it: the Choose levels
 * link, the pop-over's pinned line and counter, the inactive notice, and the refusal texts that say the same thing (the grouping's banner,
 * the source notice, the Count Plot's plan refusal). A test pins that the sentence is the same everywhere. US spelling.
 */
const n = (v) => Number(v).toLocaleString('en-US');

export const LEVEL_LIMIT_WORDS = Object.freeze({
    /** The one sentence: "sample has 5,212 levels. More than 500 can't be drawn; choose a subset." */
    tooMany: (name, count, cap) => `${name} has ${n(count)} levels. More than ${n(cap)} can't be drawn; choose a subset.`,
    /** Too many ticked: "12 levels of sample are ticked; at most 8 can be drawn. Untick some." */
    tooManyTicked: (name, ticked, cap) => `${n(ticked)} ${ticked === 1 ? 'level' : 'levels'} of ${name} ${ticked === 1 ? 'is' : 'are'} ticked; at most ${n(cap)} can be drawn. Untick some.`,
    link: 'Choose levels ▾',
    linkFixed: 'Choose levels (fixed list) ▾',
    linkWarn: '⚠ Choose levels ▾',
    linkWarnTitle: 'Too many levels: choose a subset',
    required: (cap) => `Fixed list (required): more than ${n(cap)} levels can't be drawn`,
    counter: (ticked, cap) => `${n(ticked)} of at most ${n(cap)} ticked`,
    tickAllOver: (cap) => `Tick all is off: more than ${n(cap)} levels can't be drawn.`,
    capReached: (cap) => `At most ${n(cap)} levels can be ticked.`,
    modeOver: 'Over the limit only a fixed list can be kept.',
    /** The status line when a source is back under the limit and the stored mode applies again. */
    under: (name, fixed) => `${name} is under the limit again: new levels start ${fixed ? 'unticked' : 'ticked'}.`
});

/**
 * The text of the Choose levels link for an item.
 * @param {{fixed: boolean}} state
 * @param {{over: boolean, inactive: boolean}} check - utils/plot-levels.js checkOf
 */
// export-unused-ok: the surfaces' links read it (the Cell-Gene switch is the next commit)
export function chooseLinkText(state, check) {
    if (check && check.inactive) return LEVEL_LIMIT_WORDS.linkWarn;
    return state.fixed || (check && check.over) ? LEVEL_LIMIT_WORDS.linkFixed : LEVEL_LIMIT_WORDS.link;
}
