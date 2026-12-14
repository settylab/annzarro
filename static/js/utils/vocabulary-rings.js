/**
 * The words of the Cell Count Plot's pie of rings (a grouping's factors, one ring each): what a ring's hover and its collected
 * node say. UI words, US spelling.
 */
export const RING_WORDS = Object.freeze({
    /** The Slices select of a grouping: groups as before, a ring a factor, the factors then the groups. */
    selectLabel: 'Slices are',
    choices: Object.freeze({ groups: 'Groups', factors: 'Rings by factor', 'factors-groups': 'Rings by factor, then groups' }),
    oneFactor: (title) => `'${title}' has one factor: its groups are the only ring.`,
    /** The strip's tags. */
    orderTag: 'Order: by factor',
    orderTitle: (title) => `Each ring follows its factor's order in '${title}'.`,
    leftOutTag: 'Ring left out',
    leftOutTitle: (n, title) => `${n} ${n === 1 ? "ring's factor is" : "rings' factors are"} no longer in '${title}'.`,
    /** Values, Slice colors, in rings. */
    colorsFrom: (title) => `Colors come from '${title}'.`,
    paletteWhy: "Rings take the grouping's colors.",
    /** The collected node of a parent's smallest children. */
    other: (levels) => `other (${levels} ${levels === 1 ? 'level' : 'levels'})`,
    /** The hover line of a node's share of the node it splits: "Fraction of T cell". */
    shareOf: (shareWord, parentLabel) => `${shareWord} of ${parentLabel}`
});
