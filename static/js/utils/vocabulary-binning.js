/**
 * The words of the binning control's Edges from row (design "Edges from"): the two populations, the sentences that say
 * whose cells the edges came from, and the notice when they move. UI words, US spelling.
 */
const fmt = (n) => Number(n).toLocaleString('en-US');

export const BINNING_WORDS = Object.freeze({
    edgesFrom: 'Edges from',
    all: Object.freeze({
        label: 'All cells',
        tip: 'Every cell of the dataset. The edges stay put when the cell subset changes.',
        undo: 'all cells'
    }),
    shown: Object.freeze({
        label: 'Cell subset',
        tip: 'The cells of the cell subset, the sample and its filter (see the dataset bar). The edges move when the subset changes.',
        undo: 'the cell subset'
    }),
    /** @param {number} n @param {'all'|'shown'} from @param {boolean} [kept] - the factors above keep these cells */
    edgesLine: (n, from, kept = false) => {
        const cells = `${fmt(n)} ${n === 1 ? 'cell' : 'cells'}`;
        if (kept) return `Edges from ${cells}: the ${n === 1 ? 'cell' : 'cells'} of ${from === 'all' ? 'the dataset' : 'the cell subset'} that the factors above keep.`;
        return from === 'all' ? `Edges from all ${fmt(n)} cells of the dataset.` : `Edges from the ${cells} of the cell subset.`;
    },
    population: (n, from, kept = false) => {
        if (kept) return `the ${fmt(n)} ${n === 1 ? 'cell' : 'cells'} the factors above keep`;
        return from === 'all' ? `all ${fmt(n)} cells of the dataset` : `the ${fmt(n)} cells of the cell subset`;
    },
    populationUnknown: 'the cell subset',
    moved: (n, kept = false) => (kept
        ? `Edges now come from ${fmt(n)} ${n === 1 ? 'cell' : 'cells'}: the factors above keep other cells now.`
        : `Edges now come from the ${fmt(n)} cells of the cell subset.`),
    /** The check under Edges from: edges within the cells the factors above keep (a grouping's second factor on). */
    within: Object.freeze({
        label: 'Only the cells that the factors above keep',
        tip: 'The edges come from the cells that are still in a group after the factors above this one. A factor above set to Leave out of all groups takes its cells out of these edges. Moving a factor up or down changes the edges.',
        nothing: 'No factor above leaves cells out, so this changes nothing yet.',
        undoKept: 'edges within kept cells',
        undoAll: 'edges within all cells'
    })
});

/**
 * The words of the binning editor itself (Cell Grouping and Cell Count Plot alike): the method names, the field
 * labels and their tooltips, the sentences of a refused entry, the notes under the editor, the Undo titles. UI words,
 * US spelling.
 */
export const EDITOR_WORDS = Object.freeze({
    method: Object.freeze({
        equal_count: 'Equal count', equal_width: 'Equal width', log: 'Log-spaced', manual: 'Manual thresholds', categories: 'Categories'
    }),
    fields: Object.freeze({
        method: 'Method', bins: 'Bins', thresholds: 'Thresholds', range: 'Range', auto: 'auto', to: ' to ',
        zero: 'Zero as its own bin', zeroLog: 'At or below 0 as its own bin', binsDrawn: 'Bins drawn', freeze: 'Freeze thresholds', undo: 'Undo'
    }),
    tips: Object.freeze({
        bins: (max, every = false) => (every ? `2 to ${fmt(max)}. Every bin is a slice.` : `A whole number from 2 to ${fmt(max)}.`),
        thresholds: 'Numbers separated by commas; sorted for you. Drag a line on the chart to move one.',
        zero: 'Cells at exactly 0 form one bin; the method divides the rest.',
        zeroLog: 'Cells at or below 0 form one bin, labeled ≤ 0; the log-spaced bins divide the values above 0.',
        rangeSide: 'A number, or empty for auto.',
        freeze: 'Keeps today\'s edges as manual thresholds, so the bins no longer move.',
        even: 'Every bin the same width, with the edges on the axis.',
        value: 'Each bin as wide as its range of values.'
    }),
    even: 'Evenly',
    value: 'At their values',
    refuse: Object.freeze({
        bins: (max) => `Enter a whole number from 2 to ${fmt(max)}.`,
        thresholds: 'Enter numbers separated by commas.',
        thresholdsMany: (max) => `Enter at most ${fmt(max)} thresholds.`,
        number: 'Enter a number, or leave the side on auto.',
        rangeOrder: 'Enter two numbers, the first below the second.',
        rangeLog: 'Log-spaced bins need a range above 0.'
    }),
    notes: Object.freeze({
        degenerate: 'All cells share one value.',
        merged: (asked, made) => `${asked} bins asked, ${made} made: many cells share the same value, so edges merged.`,
        noBin: (n, check = 'Zero as its own bin') => `${fmt(n)} cells at or below 0 have no bin. Turn on ${check} to keep them.`,
        /** A plot that leaves cells out says so here: they have no value, so no bin and no bar. */
        noValue: (n, name) => `${fmt(n)} ${n === 1 ? 'cell has' : 'cells have'} no value for ${name} and ${n === 1 ? 'is' : 'are'} not counted.`,
        clamped: (n) => `${fmt(n)} cells outside the range are in the end bins.`
    }),
    /** The help under Range: who asks decides what happens to values outside (SHR-45). */
    rangeHelp: Object.freeze({
        count: 'Values outside are left out and counted.',
        grouping: 'Values outside go into the first or last bin, labelled ≤ and ≥.'
    }),
    /** The Cell Count Plot's choice for values outside a stored range (A2): none is dropped without being said. */
    outside: Object.freeze({
        label: 'Values outside',
        clamp: Object.freeze({ label: 'in the end bins', tip: 'Cells below the range count in the first bin and cells above it in the last; the bins are labeled ≤ and ≥.' }),
        exclude: Object.freeze({ label: 'left out', tip: 'Cells outside the range are not counted in this plot. The line under the plot says how many.' }),
        /** @param {number} n @param {'clamp'|'exclude'} how */
        sentence: (n, how) => {
            const cells = `${fmt(n)} ${n === 1 ? 'cell is' : 'cells are'}`;
            if (n === 0) return 'No cell is outside the range.';
            return how === 'clamp' ? `${cells} outside the range: ${n === 1 ? 'it is' : 'they are'} in the first and last bin, labeled ≤ and ≥.` : `${cells} outside the range and ${n === 1 ? 'is' : 'are'} left out of this plot.`;
        },
        undo: Object.freeze({ clamp: (name) => `values outside the range of ${name} in the end bins`, exclude: (name) => `values outside the range of ${name} left out` })
    }),
    /** A Cell Grouping of one binned input (design "one binning editor" C1): its section of the bins pop-over and its message. */
    grouping: Object.freeze({
        section: 'Names and order',
        help: 'Bins are named by their edges. To rename, recolor or reorder them, or to use them in other panels, make a Cell Grouping of them.',
        make: 'Make a grouping of these bins\u2026',
        makes: (title) => `Makes the grouping "${title}" beside this plot, with the bins this plot shows. This plot stays as it is.`,
        clamp: (n) => `${fmt(n)} ${n === 1 ? 'cell' : 'cells'} outside the range ${n === 1 ? 'is' : 'are'} left out of this plot; in the grouping ${n === 1 ? 'it is' : 'they are'} in the end bins.`,
        title: (name) => `${name} bins`,
        made: (title) => `Made the grouping "${title}".`,
        use: (row) => `Use it for ${row}`,
        step: (title, row) => `use grouping ${title} for ${row}`
    }),
    /** What the Count Plot's strip says of cells a binned input leaves out (design A3). */
    strip: Object.freeze({
        noGroup: (title) => `in no group of '${title}'`,
        reasonsHead: 'Of the cells shown, in that grouping:',
        noValue: (name) => `without a value for ${name}`,
        notPositive: (name) => `at or below 0, with no log-spaced bin of ${name}`,
        outside: (name) => `outside the range of ${name}`,
        leftOut: (name) => `in levels of ${name} left out`
    }),
    frozen: (method, population) => `Frozen from ${method.toLowerCase()} on ${population}.`,
    undo: Object.freeze({
        method: (method, name) => `${method.toLowerCase()} bins of ${name}`,
        methodLogZero: (method, name) => `${method.toLowerCase()} bins of ${name}, with a bin for values at or below 0`,
        bins: (n, name) => `${n} bins of ${name}`,
        thresholds: (name) => `thresholds of ${name}`,
        range: (name) => `range of ${name}`,
        zero: (on, name) => `${on ? 'zero as its own bin' : 'no zero bin'} of ${name}`,
        zeroNew: (name) => `zero as its own bin of ${name}`,
        move: (i, name) => `move threshold ${i} of ${name}`,
        freeze: (name) => `freeze thresholds of ${name}`,
        unfreeze: (name) => `undo freeze of ${name}`
    }),
    aria: Object.freeze({
        distribution: (name) => `Distribution of ${name} with the edges`,
        threshold: (i, n) => `Threshold ${i} of ${n}`
    })
});
