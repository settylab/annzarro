/** The words of a shortened legend (utils/legend-length.js): the "+ N more" line, its hover and the Plot Options row. UI words, US spelling. */
const fmt = (n) => n.toLocaleString('en-US');

export const LEGEND_LENGTH_WORDS = Object.freeze({
    /** The last line of a shortened legend. */
    more: (n) => `+ ${fmt(n)} more`,
    /** The hover's rest, past the names it lists, and its way out. */
    andMore: (n) => `and ${fmt(n)} more`,
    wayOut: 'Plot Options › Legend lists all.',
    /** The Cell-Gene Plot's tile that cannot hold every line of "All". */
    noRoom: 'No room for the rest: enlarge the plot, or give the legend more Space.',
    /** The Plot Options row: its label, the tick, the reason the box is off while it is on, and the help. */
    label: 'Entries, at most',
    all: 'All',
    allOn: 'All entries are listed.',
    help: 'Past it: the first ones in the legend\'s order, then "+ N more". The plot still draws every one.'
});
