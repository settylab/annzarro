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
    /** Plot options: the Pie section and Ring legends. */
    options: Object.freeze({
        section: 'Pie',
        holeSize: 'Hole size (%)', holeHelp: 'How much of the radius the hole takes.',
        ratio: 'Ring widths', ratioHelp: 'Each ring is this many times as wide as the ring inside it. 1: equal widths.',
        gap: 'Gap before the groups ring (%)', gapHelp: 'An empty band of this share of the radius between the factor rings and the groups ring. 0: none.',
        legend: 'Ring legends', legendHelp: 'Off: only the outermost ring is listed, without a heading.',
        sliceMin: 'Smallest slice (%)', sliceMinHelp: 'Slices under this share of the pie are drawn together. 0: every slice is drawn.',
        slices: 'Most slices', slicesHelp: 'At most this many slices; past it the smallest are drawn together too. Empty: no limit. Bins of a number are never collected by count: their thin neighbors are drawn together where they are.'
    }),
    /** What a pie says of the levels it collects into other and the thin bins it draws together (12d-A): the editor's notes, the lists' tags, the strip's tag. */
    slices: Object.freeze({
        valuesNote: (pct, n) => `Values under ${pct}% of the pie go into other: ${n} ${n === 1 ? 'value' : 'values'}. Smallest slice in Plot options changes this.`,
        mergedNote: (pct, bins, slices) => `Bins under ${pct}% of the pie are drawn together with their thin neighbors: ${bins} bins as ${slices} ${slices === 1 ? 'slice' : 'slices'}. Smallest slice in Plot options changes this.`,
        levelsLine: (pct, n, max) => `Levels under ${pct}% of the pie go into other: ${n} ${n === 1 ? 'level' : 'levels'}.${max ? ` The pie shows at most ${max}.` : ''}`,
        inOther: 'in other',
        merged: 'merged',
        listHead: (n) => `${n} in other`,
        run: (range) => `drawn together: ${range}`,
        tag: (n) => `Other: ${n} ${n === 1 ? 'level' : 'levels'}`,
        tagTitle: (pct, max) => `Levels under ${pct}% of the pie are drawn together${max ? `, and the pie shows at most ${max}` : ''}. Smallest slice in Plot options changes this.`,
        tagRings: 'Other: collected per slice',
        tagRingsTitle: (pct, max) => `Levels under ${pct}% of the pie are drawn together in each slice${max ? `, at most ${max} of each` : ''}. Smallest slice in Plot options changes this.`,
        bins: (n) => `${n} bins`
    }),
    optionsWhy: Object.freeze({ binsNoCap: 'Bins are never collected by count.', hole: 'Turn on Hole.', oneRing: 'This pie has one ring.', noGroupsRing: 'This pie has no groups ring.' }),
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
