/**
 * The words of the binning control's Edges from row (design "Edges from"): the two populations, the sentences that say
 * whose cells the edges came from, and the notice when they move. UI words, US spelling.
 */
const fmt = (n) => Number(n).toLocaleString('en-US');

export const BINNING_WORDS = Object.freeze({
    edgesFrom: 'Edges from',
    all: Object.freeze({ label: 'all cells', tip: 'The same edges for every subset.', undo: 'all cells' }),
    shown: Object.freeze({ label: 'cells shown', tip: 'Edges follow the subset.', undo: 'cells shown' }),
    /** @param {number} n @param {'all'|'shown'} from */
    edgesLine: (n, from) => (from === 'all'
        ? `Edges from all ${fmt(n)} cells of the dataset.`
        : `Edges from the ${fmt(n)} ${n === 1 ? 'cell' : 'cells'} shown.`),
    population: (n, from) => (from === 'all' ? `all ${fmt(n)} cells of the dataset` : `the ${fmt(n)} cells shown`),
    populationUnknown: 'the cells shown',
    moved: (n) => `Edges now come from the ${fmt(n)} cells shown.`
});
