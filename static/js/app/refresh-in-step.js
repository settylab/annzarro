/**
 * Refresh pressed while a step of the history still looks for another dataset.
 *
 * The dataset on screen is then the one the step leaves: read again, it would open over the step. So the press waits till the step
 * has found its dataset, says so at once, and gives up with a word when that takes too long. A step within the dataset on screen
 * is not waited for: a read that hangs is what Refresh is pressed for.
 */
import { aWhile } from './owed-cells.js';

/**
 * @param {Object} o
 * @param {() => boolean} o.elsewhere - whether a step still looks for a dataset other than the one on screen
 * @param {(title: string, message: string, type: string, duration?: number) => () => void} o.say - shows a notice (0: until taken away); gives back what takes it away
 * @param {number} [o.ms] - how long the press waits
 * @returns {Promise<boolean>} whether the Refresh goes on
 */
export async function stepHasItsDataset({ elsewhere, say, ms = 30000 }) {
    if (!elsewhere()) return true;
    const away = say('Refresh waits', 'The view you went back to is of another dataset, which is still being looked for. It is read again once it is found.', 'info', 0);
    const end = Date.now() + ms;
    while (elsewhere() && Date.now() < end) await aWhile();
    away();      // what it says holds as long as the wait, no longer
    if (elsewhere()) {
        say('Not refreshed', 'The dataset of the view you went back to was not found in time. Press Refresh again once it is open, or reload the page.', 'warning');
        return false;
    }
    return true;
}
