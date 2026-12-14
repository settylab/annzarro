/**
 * The words of the Cell Count Plot's pie of rings (a grouping's factors, one ring each): what a ring's hover and its collected
 * node say. UI words, US spelling.
 */
export const RING_WORDS = Object.freeze({
    oneFactor: (title) => `'${title}' has one factor: its groups are the only ring.`,
    /** The strip's tags. */
    orderTag: 'Order: by factor',
    orderTitle: (title) => `Each ring follows its factor's order in '${title}'.`,
    leftOutTag: 'Ring left out',
    leftOutTitle: (n, title) => `${n} ${n === 1 ? "ring's factor is" : "rings' factors are"} no longer in '${title}'.`,
    /** Plot Options: the Pie section and Ring legends. */
    options: Object.freeze({
        section: 'Pie',
        holeSize: 'Hole size (%)', holeHelp: 'How much of the radius the hole takes.',
        ratio: 'Ring widths', ratioHelp: 'Each ring is this many times as wide as the ring inside it. 1: equal widths.',
        gap: 'Gap before the groups ring (%)', gapHelp: 'An empty band of this share of the radius between the factor rings and the groups ring. 0: none.',
        legend: 'Ring legends', legendHelp: 'Off: only the outermost ring is listed, without a heading.',
        slices: 'Most slices', slicesHelp: 'The largest levels are slices; the rest become one grey slice, other. Bins of a number are all drawn.'
    }),
    /** What a pie says of the levels it collects into other (12d): the binning editor's note, Choose levels' line and tags, the strip's tag. */
    slices: Object.freeze({
        note: (max, more) => `The pie shows the ${max} largest values; ${more} more go into other. Most slices in Plot Options changes this.`,
        levelsLine: (max, more) => `The pie shows the ${max} largest levels; ${more} more go into other.`,
        inOther: 'in other',
        listHead: (n) => `${n} in other`,
        tag: (n) => `Other: ${n} ${n === 1 ? 'level' : 'levels'}`,
        tagTitle: (max) => `The ${max} largest levels are slices. Most slices in Plot Options changes this.`,
        tagRings: 'Other: collected per slice',
        tagRingsTitle: (max) => `The ${max} largest levels of each slice are slices. Most slices in Plot Options changes this.`
    }),
    optionsWhy: Object.freeze({ binsAllDrawn: 'Bins are all drawn.', hole: 'Turn on Hole.', oneRing: 'This pie has one ring.', noGroupsRing: 'This pie has no groups ring.' }),
    /** Values, Slice colors, in rings. */
    colorsFrom: (title) => `Colors come from '${title}'.`,
    paletteWhy: "Rings take the grouping's colors.",
    /** The collected node of a parent's smallest children. */
    other: (levels) => `other (${levels} ${levels === 1 ? 'level' : 'levels'})`,
    /** The hover line of a node's share of the node it splits: "Fraction of T cell". */
    shareOf: (shareWord, parentLabel) => `${shareWord} of ${parentLabel}`
});

/** The ring list's words (its button, its pop-over). */
export const RING_LIST_WORDS = Object.freeze({
    button: 'Rings',
    title: 'Rings',
    help: 'The first is the core; each ring splits the one inside it.',
    groups: 'Groups, outermost',
    groupsWord: 'groups',
    presets: Object.freeze({ groups: 'Groups only', factors: 'All factors', 'factors-groups': 'All factors, then groups' }),
    state: (names) => names.join(' › '),
    lastRing: 'A pie needs one ring.',
    up: (title) => `Move ${title} inward`,
    down: (title) => `Move ${title} outward`,
    tick: (title) => `${title} is a ring`,
    labels: Object.freeze({
        tick: (title, on) => `ring ${title} ${on ? 'on' : 'off'}`,
        move: (title, step) => `ring ${title} ${step < 0 ? 'inward' : 'outward'}`,
        preset: (name) => `rings ${({ groups: 'groups only', factors: 'all factors', 'factors-groups': 'all factors, then groups' })[name]}`,
        groups: (on) => `groups ring ${on ? 'on' : 'off'}`
    })
});

/** The Cell Grouping panel's link to its ring pie. */
export const RING_PIE_WORDS = Object.freeze({
    button: 'Ring pie',
    title: 'Open a Cell Count Plot beside this panel: a pie with one ring per factor, then the groups.',
    allOff: 'Every group is turned off: there is nothing to draw.'
});
