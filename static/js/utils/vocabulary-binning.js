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
