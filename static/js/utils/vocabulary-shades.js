/** The words of "Shades of <first factor>": the choice, the notes under Colors, and what a plot says while its shades may still change. */
export const SHADE_WORDS = Object.freeze({
    choice: (factor) => `Shades of ${factor}`,
    /** The factors changed and fewer than two categorical ones are left. */
    left: 'Shades need two categorical factors: the groups have their own colors again.',
    gray: (names, factor) => (names.length === 1 ? `${names[0]}'s color has no hue, so its shades are gray.`
        : `${names.length} levels of ${factor} have colors with no hue, so their shades are gray.`),
    alike: ([a, b], more) => `${a} and ${b} have similar colors, so their shades look alike.${more ? ` So ${more === 1 ? 'does 1 more pair' : `do ${more} more pairs`}.` : ''}`,
    repeat: (names, factor, n) => (names.length === 1 ? `${names[0]} has more than ${n} groups: its shades repeat every ${n}.`
        : `${names.length} levels of ${factor} have more than ${n} groups: their shades repeat every ${n}.`),
    reading: Object.freeze({ tag: 'Shades may still change', text: 'Shades may still change: reading all groups' }),
    shown: Object.freeze({ tag: 'Shades of the groups shown', text: 'Shades are numbered by the groups shown: they can change when other cells or groups are shown.' }),
    work: 'the shades of a grouping'
});
