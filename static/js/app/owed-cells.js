/**
 * What the panels are owed. A step of the history, or a newer choice of cells, stops the panels before they have drawn what the page has.
 * Whoever was telling them (a choice of cells, a dataset load) tells them again, once nothing is under way any more that may bring something else.
 */

/** A short wait before the next look. */
export const aWhile = () => new Promise((done) => setTimeout(done, 50));

/**
 * Tell the panels as long as they are owed it. Nothing is waited for, and nobody told, where nothing is owed.
 * @param {{cells: boolean}} owed - set by who stops the panels, struck by who tells them
 * @param {{mine: Function, wait: Function, here?: Function, tell: Function}} by - mine(): still the one who pays, else the newer one does; wait(): what
 *   must be over first (a promise), else a falsy value; here(): what the page has is still what was told; tell(): strikes the debt, resolves when the panels have drawn or were stopped
 */
export async function payOwed(owed, { mine, wait, here = () => true, tell }) {
    while (owed.cells && mine()) {
        const first = wait();
        if (first) await first;
        else if (here()) await tell();
        else return;
    }
}
