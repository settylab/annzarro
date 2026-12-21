/**
 * The words of the item chooser (ui/item-chooser.js), the search field joined to a layer row's item select. UI words, US spelling.
 */
export const ITEM_CHOOSER_WORDS = Object.freeze({
    placeholderGenes: 'Search genes and sets',
    placeholderCells: 'Search cells and sets',
    labelGenes: 'Search genes and sets',
    labelCells: 'Search cells and sets',
    setTag: 'set',
    /** What a Venn or UpSet condition calls the gene it follows, in its row and source line. */
    /** The lock button's reason when the row holds a named item: only the focused one can be locked or follow. */
    namedLock: (entity) => `A named ${entity === 'cells' ? 'cell' : 'gene'} does not follow the focus. Choose focused ${entity === 'cells' ? 'cell' : 'gene'} to follow it.`,
    followedGene: (gene) => `Focused gene (${gene})`
});
