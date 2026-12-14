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
    /** @param {number} n @param {'all'|'shown'} from */
    edgesLine: (n, from) => (from === 'all'
        ? `Edges from all ${fmt(n)} cells of the dataset.`
        : `Edges from the ${fmt(n)} ${n === 1 ? 'cell' : 'cells'} of the cell subset.`),
    population: (n, from) => (from === 'all' ? `all ${fmt(n)} cells of the dataset` : `the ${fmt(n)} cells of the cell subset`),
    populationUnknown: 'the cell subset',
    moved: (n) => `Edges now come from the ${fmt(n)} cells of the cell subset.`
});
