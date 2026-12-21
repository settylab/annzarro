/**
 * The words of a colour column with more categories than colours (utils/colour-entries.js): the strip's tag, the pop-over,
 * the legend entry of the grey other, the hover's note, the choices of Past the limit. UI words, US spelling.
 */
export const COLOUR_ENTRY_WORDS = Object.freeze({
    /** The three choices of what happens past 64 categories (`colorsPast`). */
    past: Object.freeze({
        similar: 'Combine similar colors',
        other: 'Collect the smallest into other',
        repeat: 'Repeat the colors'
    }),
    pastHelp: Object.freeze({
        similar: 'Categories with similar dataset colors are drawn together, in a blend of their colors.',
        other: 'The largest categories keep a color of their own; the smallest are drawn together in gray.',
        repeat: 'Colors repeat: the largest category shares its color with the 65th, and so on.'
    }),
    /** The select in Plot options and the pop-over's choice, shown only for a column with more than 64 categories. */
    option: 'More than 64 categories',
    /** The short names of the three choices, as the control lists them. */
    choices: Object.freeze({ similar: 'Similar colors', other: 'Other', repeat: 'Repeat colors' }),
    /** The pop-over's first line: "79 categories are drawn in 64 colors." */
    summary: (categories, entries) => `${categories.toLocaleString('en-US')} categories are drawn in ${entries} colors; at most 64 are told apart.`,
    /** A combined entry's heading in the pop-over's list, and the rest of a long list of members. */
    entryHead: (members, cells) => `${members.toLocaleString('en-US')} categories${cells === null ? '' : `, ${cells.toLocaleString('en-US')} cells`}`,
    moreMembers: (n) => `+${n.toLocaleString('en-US')} more`,
    entriesLabel: 'Entries that draw more than one category',
    unlisted: (n) => `${n.toLocaleString('en-US')} smaller categories are not listed.`,
    cells: (n) => `${n.toLocaleString('en-US')} cells`,
    /** The line under the palette menu. */
    paletteLine: (choice, categories, entries) => ({
        similar: `${categories.toLocaleString('en-US')} categories are drawn in ${entries} blended colors. More than 64 categories in Plot options changes this.`,
        other: `${(categories - entries + 1).toLocaleString('en-US')} categories are drawn together as other. More than 64 categories in Plot options changes this.`,
        repeat: `Colors repeat past 64 categories. More than 64 categories in Plot options changes this.`
    })[choice],
    /** The legend entry of the grey entry: "other (212 categories)". */
    other: (n) => `other (${n.toLocaleString('en-US')} ${n === 1 ? 'category' : 'categories'})`,
    /** The strip's tag, by the choice drawn. */
    tag: (choice, categories, entries) => ({
        similar: `Colors combined: ${categories.toLocaleString('en-US')} categories in ${entries}`,
        other: `Other: ${(categories - entries + 1).toLocaleString('en-US')} categories`,
        repeat: `Colors repeat: ${categories.toLocaleString('en-US')} categories in ${entries} colors`
    })[choice],
    /** What the pop-over says when the choice asked for could not be drawn. */
    fellBack: Object.freeze({
        'no-stored': 'The dataset has no usable colors for this column, so the smallest categories are drawn together as other.',
        'palette': 'Combining needs Dataset colors, so the smallest categories are drawn together as other.',
        'too-many': 'Past 2,048 categories the smallest are drawn together as other.',
        'no-counts': 'The categories could not be counted, so the smallest are drawn together as other.',
        'unparseable': 'Some dataset colors are not plain hex or rgb colors, so the smallest categories are drawn together as other.'
    }),
    /** The pop-over of a column whose category sizes could not be read: only repeating can be drawn there. */
    needsSizes: 'Similar colors and Other need the category sizes, which could not be read for this column.',
    /** The hover of a cell: its own category, then how it is drawn. */
    drawnWith: (n) => `(drawn with ${n.toLocaleString('en-US')} ${n === 1 ? 'other' : 'others'})`,
    inOther: '(in other)',
    /** The pop-over's three counts. */
    kinds: Object.freeze({
        own: (n) => `${n.toLocaleString('en-US')} keep their own color`,
        identical: (n) => `${n.toLocaleString('en-US')} share an identical color`,
        blend: (n) => `${n.toLocaleString('en-US')} are drawn in a blend of similar colors`,
        other: (n) => `${n.toLocaleString('en-US')} are drawn together as other`
    })
});
