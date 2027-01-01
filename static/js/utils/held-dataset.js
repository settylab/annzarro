/**
 * What is computed is computed for the cells the page shows, and may name them by their place. So wherever the page keeps,
 * joins or sends such a thing, the dataset goes by its path AND the mark its cells were shown by (utils/cells-mark.js):
 * other cells, another key; and a request that is sent late goes with the mark of the places in it. Where the server gives
 * no mark, the page's count of openings stands in its place: it keeps the answers apart and is not sent.
 */
const MARK = '\u0002';

/** `dataset` as the page holds it: `as` is a mark (`names.rows`) or `#` and the opening's number. */
export const heldAs = (dataset, as) => (dataset && as ? `${dataset}${MARK}${as}` : dataset || '');

/** The same dataset with all its cells, whichever part is shown. */
export function allOf(held) {
    const [dataset, as = ''] = String(held || '').split(MARK);
    return heldAs(dataset, as.replace(/\..*$/, '.'));
}

/** Whether two marks are of one file's cells. */
export const sameFile = (a = '', b = '') => a.split('.')[0] === b.split('.')[0];

/** Whether what was asked by the mark `sent` is what the page shows by `now`: the same names, and the same cells where they were named. */
export const stillShown = (sent, now) => sameFile(sent, now) && (!sent.split('.')[1] || sent === now);

/** The address' parameters of a request for `subset` (null: all cells) of a held dataset. */
export function askedAs(held, subset) {
    const [dataset, as] = (subset ? held : allOf(held)).split(MARK);
    return { dataset_path: dataset, ...(as && !as.startsWith('#') ? { mark: as } : {}) };
}
