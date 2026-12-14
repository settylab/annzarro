/**
 * The words of the Cell Count Plot's pie of rings (a grouping's factors, one ring each): what a ring's hover and its collected
 * node say. UI words, US spelling.
 */
export const RING_WORDS = Object.freeze({
    /** The collected node of a parent's smallest children. */
    other: (levels) => `other (${levels} ${levels === 1 ? 'level' : 'levels'})`,
    /** The hover line of a node's share of the node it splits: "Fraction of T cell". */
    shareOf: (shareWord, parentLabel) => `${shareWord} of ${parentLabel}`
});
