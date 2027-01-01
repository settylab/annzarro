/**
 * A dataset whose cells or genes have no names shows numbers in their place, counted from 0 in the order of the file. The server says
 * so with the dataset's structure (`numbered`: core/axis_length.py). A number is a place and no name: a list that comes from outside
 * finds nothing there, for "1017" in it is the name of a gene and not the place of one.
 */
let _axes = [];

/** The notice that says something of the open dataset, while there is one: its `id`. It goes as the next dataset is told. */
export const storeNoticeShown = { id: null };

/** What the open dataset says of itself, kept for `goesByNumbers`; the notice for it, or null. */
export function numberedNotice(said) {
    _axes = (said && said.axes) || [];
    return _axes.length ? { title: 'Numbers in place of names', message: said.message } : null;
}

/** Whether the open dataset has numbers in place of the names of its 'cells' or 'genes'. */
export const goesByNumbers = (entity) => _axes.includes(entity);

/** What a list of genes is answered there (the server's words for a score: axis_length.NO_LIST). */
export const NO_LIST = 'This dataset has no gene names, so a list of genes finds none.';
