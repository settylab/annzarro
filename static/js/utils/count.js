/** A count as the interface writes it: 16,285. The one place a count is formatted, so no count follows the browser's language. */
export const count = (n) => Number(n).toLocaleString('en-US');

/** The same for a value that may not be a number (a name, null): written as it is. */
export const countOrText = (n) => (typeof n === 'number' && isFinite(n) ? count(n) : String(n));
