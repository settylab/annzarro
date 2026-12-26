/**
 * What the loading display says (utils/wait.js). An `amount` is a count said by `compactCount` ("11.9M"): the caller formats it.
 */
import { hw } from './host-words.js';

export const WAIT = Object.freeze({
    axis: (amount, unit) => `Reading ${amount} ${unit}…`,
    names: 'Reading cell names…',
    /** A plot that shows its old values while an edit is on its way to it. */
    updating: 'Updating…',
    dontAsk: 'Don\'t ask again for this panel',
    draw: (amount, unit) => `Drawing ${amount} ${unit}…`,
    /** Large plots are drawn one at a time. */
    turn: 'Waiting for another drawing to finish…',
    recolor: (amount, unit) => `Recoloring ${amount} ${unit}…`,
    rows: (amount) => `Reading ${amount} rows…`,
    /** A table whose columns are being read. */
    columns: (n) => `Reading ${n} ${n === 1 ? 'column' : 'columns'}…`,
    /** A plot whose rows come from a table that is opening or being built. */
    source: (title) => `Reading the rows of '${title}'…`,
    /** In the server's line: the place, not a count that is not moving. */
    server: hw.waitingAhead.replace(/:$/, '…'),
    ahead: (n) => `${n.toLocaleString('en-US')} ${n === 1 ? 'computation' : 'computations'} ahead`
});
