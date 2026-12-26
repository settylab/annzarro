/**
 * Whether what an agent asks for, drew or may read is of the dataset this page has open. The server says it (`datasets.is_open`, by the real
 * files), for every row of a state answer, about the dataset the page named when it asked. The page compares no names and no paths: two
 * datasets may bear one name, and one dataset may have several. An answer about a dataset that is no longer open says nothing.
 */
const ROWS = ['grants', 'renders', 'drawn', 'proposals', 'guides'];

/** `state` with each row marked by the dataset it was held against, the one named in the question. */
export function heldAgainst(state, asked) {
    const mark = (row) => ({ ...row, held_against: asked || null });
    return { ...state, ...Object.fromEntries(ROWS.filter((key) => Array.isArray(state[key])).map((key) => [key, state[key].map(mark)])) };
}

/** Whether `row` is of the dataset `open` (as the page names what it has open). In doubt it is not. */
export const isOfOpen = (row, open) => !!open && !!row && row.is_open === true && row.held_against === open;

/** `row`, an answer to a decision, which says nothing of the open dataset: what the last state said of it stays. */
export const stillHeld = (row, before) => ({ ...row, is_open: before.is_open, held_against: before.held_against });
