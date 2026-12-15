/**
 * The words of a one-row section over cells (Box, Violin, Swarm): what each cell holds, said on the section's card, in the hover
 * of its box and in the CSV. `method` is a method's short name ("mean"), never fixed here. UI words, US spelling.
 */
export const ONE_ROW_WORDS = Object.freeze({
    /** The card's line: "Each cell: mean of 12 genes · logged_counts." */
    line: (method, count, layer) => `Each cell: ${method} of ${count} ${count === 1 ? 'gene' : 'genes'} · ${layer}.`,
    /** The line under the box's title in its hover. */
    hover: (method, layer) => `${method} · ${layer}`,
    /** The `box` cell of the CSV. */
    csv: (title, method) => `${title} · ${method}`
});
