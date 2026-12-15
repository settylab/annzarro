/**
 * The interface words of Cell Grouping, the Cell-Gene Plot and the count plot, in one place (UX 6.1).
 *
 * Every later step reads a word, a plural or a phrase from here and writes none as a literal, so a change of word is
 * one edit and the table of UX 6.1 has one home. Product strings use US spelling.
 *
 * `word` is the word for each concept, `plural` its plural, `never` the words the same table forbids for it (a test
 * checks that no word of `word` is on any such list). `phrase` builds the level and bin labels of SHR-9, so
 * the text of a label is not assembled anywhere else.
 */

import { hw } from './host-words.js';
const word = Object.freeze({
    factor: 'factor',
    level: 'level',
    group: 'group',
    grouping: 'grouping',
    set: 'set',
    statistic: 'statistic',
    aggregation: 'aggregation',
    scoreOption: 'score option',
    fractionOfCells: 'Fraction of cells',
    fractionOfGenes: 'Fraction of genes',
    cellsShown: 'cells shown',
    notInAnyGroup: 'not in any group',
    smallGroup: 'small group',
    noValue: 'no value',
    split: 'split'
});

const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const fmt = (n) => Number(n).toLocaleString('en-US');
// the way out of a grouping with every place in use: the places of the saved records no row has, else the places a group no longer needs
const capWay = (held) => (held > 0 ? ' Drop the groups under Not in these groups first.' : ' Reset a group that no longer needs its place first.');

const plural = Object.freeze({
    factor: 'factors',
    level: 'levels',
    group: 'groups',
    grouping: 'groupings',
    set: 'sets',
    statistic: 'statistics',
    aggregation: 'aggregations',
    scoreOption: 'score options'
});

/** For each concept, the words the interface must never use for it. */
const never = Object.freeze({
    factor: Object.freeze(['partitioning', 'split', 'key']),
    level: Object.freeze(['partition', 'class']),
    group: Object.freeze(['cluster', 'subset', 'cell set']),
    grouping: Object.freeze(['cell set', 'clustering']),
    set: Object.freeze(['factor']),
    statistic: Object.freeze(['measure', 'metric']),
    aggregation: Object.freeze(['statistic']),
    scoreOption: Object.freeze(['statistic']),
    fractionOfCells: Object.freeze(['fraction expressing']),
    cellsShown: Object.freeze(['visible', 'selected cells']),
    notInAnyGroup: Object.freeze(['other', 'excluded']),
    smallGroup: Object.freeze(['Other']),
    noValue: Object.freeze(['NA', 'NaN'])
});

/** The label of a level or a bin, from the name of its source and what it holds (SHR-9). */
const phrase = Object.freeze({
    smallGroups: (threshold) => `Small groups (under ${threshold} cells)`,
    other: (name) => `${name} other`,
    noValue: (name) => `${name} ${word.noValue}`,
    zero: (name, belowToo = false) => `${name} ${belowToo ? '≤' : '='} 0`,
    equals: (name, value) => `${name} = ${value}`,
    inTable: (title) => `in ${title}`,
    notInTable: (title) => `not in ${title}`,
    negated: (name) => `not ${name}`,
    qualified: (name, label) => `${name}=${label}`,
    below: (name, x) => `${name} < ${x}`,
    between: (name, lo, hi) => `${name} ${lo} to ${hi}`,
    atLeast: (name, x) => `${name} ≥ ${x}`,
    positiveBelow: (name, x) => `0 < ${name} < ${x}`,
    suffixed: (name, n) => `${name} (${n})`,
    /** A grouping that cannot be computed yet: "'Grouping 3' has no factors yet." */
    noFactors: (name) => `${name} has no ${plural.factor} yet.`
});

/**
 * The words of the Cell-Gene Plot's values (UX 3.2 to 3.3): statistic names, the scale select and the titles it gives
 * a colour bar, the two lists of a gene-set row's aggregations, and the words of the CSV export.
 */
/**
 * The name of the pop-over that sets how the plotted value is shown (color map and range, printed numbers, dot sizes), one key for
 * the Cell-Gene Plot's and the Cell Count Plot's button and title (A5 M7a, operator 2026-11-29). Nothing else spells it.
 */
const valuesMenu = Object.freeze({ name: 'Values', button: 'Values ▾' });

const cellGene = Object.freeze({
    statistic: Object.freeze({
        zscore_mean: 'Z-score mean',
        mean: 'Mean',
        mean_vs_rest: 'Mean difference vs. rest',
        fraction_of_cells: 'Fraction of cells',
        mean_expressing: 'Mean of expressing cells',
        sum: 'Sum',
        sd: 'SD',
        count: 'Cell count'
    }),
    /** The hover of a box and a violin (design-next cellgene-box-legend-083 A.4). `unit` is what a box holds. */
    box: Object.freeze({
        unit: Object.freeze({ groups: ['group', 'groups'], genes: ['gene', 'genes'], cells: ['cell', 'cells'] }),
        holds: (n, count, unit) => {
            const word = (k) => unit[k === 1 ? 0 : 1];
            return n === count ? `${fmt(count)} ${word(count)}` : `${fmt(n)} of ${fmt(count)} ${unit[1]}`;
        },
        noValue: 'No value',
        /** A one-row box over cells: the method and layer of its score, under the title. */
        oneRow: (method, layer) => `${method} \u00b7 ${layer}`,
        max: 'Max', upperWhisker: 'Upper whisker', q3: 'Q3', median: 'Median', q1: 'Q1', lowerWhisker: 'Lower whisker', min: 'Min', mean: 'Mean',
        outliers: (n, drawn) => (drawn === n ? `${fmt(n)} ${n === 1 ? 'outlier' : 'outliers'}` : `${fmt(n)} outliers, ${fmt(drawn)} drawn`),
        zeros: (percent) => `0 in ${percent}% of cells`,
        valueTitle: 'Value',
        cappedTag: 'Outliers capped',
        cappedNote: (n) => `${fmt(n)} outliers are beyond the whiskers and not drawn: a plot draws at most 20,000, the most extreme of each box first. The boxes and their hover count them all.`,
        /** The control that says what one box holds (A.3): the label follows the mode. */
        arrangement: Object.freeze({
            label: Object.freeze({ box: 'One box per', violin: 'One violin per', swarm: 'One swarm per' }),
            aria: 'One box per: what each box holds',
            title: (word) => `Gene, over groups: a ${word} holds the gene's value in every group. Gene, over cells: a ${word} holds the gene's value in every cell. Group, over genes: a ${word} holds the group's value for every gene of a section.`,
            needsServer: hw.needsComputes,
            entries: Object.freeze({ gene_groups: 'Gene, over groups', gene_cells: 'Gene, over cells', group_genes: 'Group, over genes', group_cells: 'Group, over cells' })
        }),
        value: 'Value',
        /** What the value axis says of a Scale, over single cells (the two z entries are one). */
        /** Gene, over cells (A.3): what a box of single cells has no use for, said where it is greyed. */
        cells: Object.freeze({
            groups: 'Not used: each box holds single cells.',
            stat: 'Each box holds single cells, so there is no statistic of a group.',
            scaleGroup: 'Each box holds single cells, so there are no groups.',
            cluster: 'Clustering needs the values per group.',
            /** The Value row when the server makes the boxes (above the matrix limit): a change there is a new request. */
            serverValue: hw.computesBoxes
        }),
        cellsScaled: Object.freeze({ none: '', group: '', var: 'scaled 0 to 1 per gene', z_groups: 'z-score per gene', z_pooled: 'z-score per gene' }),
        notIn3d: 'Box and Violin are drawn in 2D.',
        /** Plot Options for Box and Violin (A.6): the Boxes section and the two fields added to Axes and Legend. */
        options: Object.freeze({
            heading: Object.freeze({ box: 'Boxes', violin: 'Violins' }),
            whiskers: 'Whiskers', whiskersChoice: Object.freeze({ tukey: '1.5 × IQR', range: 'Min to max' }),
            points: 'Points', pointsChoice: Object.freeze({ outliers: 'Outliers', all: 'All values', none: 'None' }),
            width: 'Box width (fraction of the cell)', opacity: 'Fill opacity', color: 'Box color', inner: 'Inner box',
            valueTitle: 'Value axis title', groupLegend: 'Group legend', mean: 'Mean marker',
            /** Values ▾ in Box and Violin (0.8.3): the range is the value axis's, and the axis can be logarithmic (a box only). */
            values: Object.freeze({
                heading: 'Value axis', what: 'Value', min: 'Value minimum', max: 'Value maximum',
                undoMin: 'value minimum', undoMax: 'value maximum', undoRange: 'value range to auto', undoLog: (on) => (on ? 'log scale' : 'linear scale'),
                reset: 'Reset', resetHelp: 'The value axis goes back to its automatic range and a linear scale.',
                log: 'Log scale',
                logNeedsPositive: (lowest) => `Log scale needs values above 0; these go down to ${fmt(lowest)}.`,
                logNotViolin: "A violin's shape is a density in linear values; use Box for a log axis.",
                logMinIgnored: 'Min is not used on a log axis: it needs values above 0.',
                refLine: 'Reference line', refLineHelp: 'A dashed line at this value, such as 0 for z-scores. Empty: none. Double-click the thumb to remove it.', refLineNotLog: 'A log axis has no reference line at or below 0.',
                undoRef: 'reference line', undoRefOff: 'no reference line', printMedians: 'Print medians', undoMedians: (on) => (on ? 'print medians' : 'no medians printed')
            }),
            why: Object.freeze({
                notDrawn: 'Not drawn in Box and Violin.',
                violinPoints: 'A violin draws no points.',
                allValuesCells: 'Single cells are not loaded; outliers are drawn.',
                valuesNotLoaded: 'The values are not loaded; outliers are drawn.',
                eachColor: "Each box has its group's color.",
                oneColor: 'The boxes have one color.',
                groupLegendOff: 'The Group legend is off.',
                axis: Object.freeze({ genes: 'This axis is not drawn: each box holds the genes.', groups: 'This axis is not drawn: each box holds the groups.',
                    cells: 'This axis is not drawn: each box holds the cells.' })
            })
        }),
        csv: Object.freeze({
            /** The `box` cell of a one-row section over cells: the title, then the method of its score. */
            oneRow: (title, method) => `${title} \u00b7 ${method}`,
            header: ['section', 'box', 'values', 'no value', 'min', 'lower whisker', 'q1', 'median', 'q3', 'upper whisker', 'max', 'mean', 'sd', 'outliers']
        }),
        undo: Object.freeze({
            dots: 'show as dots', heatmap: 'show as a heatmap', box: 'show as boxes', violin: 'show as violins', swarm: 'show as swarms',
            gene_groups: 'one box per gene, over groups', gene_cells: 'one box per gene, over cells', group_genes: 'one box per group', group_cells: 'one box per group, over cells'
        })
    }),
    /** The Scale select's options. */
    scaling: Object.freeze({
        none: 'None',
        var: '0 to 1 per gene',
        group: '0 to 1 per group',
        z_groups: 'z-score per gene, across groups',
        z_pooled: 'z-score per gene, against all grouped cells'
    }),
    /** Why a Scale option is disabled under a Color that is already a z-score (aggregation-unify-080, 2.2). */
    scaleWhy: Object.freeze({ zscore: 'Color is already a z-score.' }),
    /** What a statistic's values are in (a colour bar's second line, a hover). Only a z-score has one of its own. */
    unit: Object.freeze({ zscore_mean: 'SD' }),
    /** Said once when a link, or a change of Color, takes the Scale away (the colour is a z-score already). */
    scaleMoved: (was) => `Scale changed to None: Color is already a z-score, so ${was} would draw the same picture again.`,
    /** A gene with no spread over the dataset has no z-score. */
    constantGene: 'constant over all cells: no z-score',
    /** What the Size and Gene Plot lists say of z-score mean (consumers that cannot show it). */
    zscoreCannot: Object.freeze({
        size: 'Z-score mean is signed; dot size cannot show a sign. Use it for Color.',
        countPlot: 'Not available for a Count Plot statistic yet. "Mean, as z-score against all counted cells" is the bar\'s own.',
        genes: 'Z-score mean of a cell group is not available in the Gene Plot yet: it needs every gene\'s mean and SD over all cells.',
        genesLayout: 'Z-score mean of a cell group cannot read this layer\'s storage format.',
        genesLayoutUnknown: 'Z-score mean of a cell group is offered once the layer\'s storage layout is known.'
    }),
    /** Why Mean difference vs. rest is disabled where it is not offered (A5 P1), and what the strip says of the rest. */
    vsRestCannot: Object.freeze({
        size: 'Mean difference vs. rest is signed; dot size cannot show a sign. Use it for Color.',
        countPlot: 'Not offered for a Count Plot statistic: the plot\'s bars stand beside each other already.'
    }),
    vsRest: Object.freeze({
        fewTag: 'Few cells',
        few: (name, n) => `'${name}' has ${n} cells. A difference against so few cells mostly shows those cells.`,
        fewRest: (name, n) => `The rest of '${name}' has ${n} cells. A difference against so few cells mostly shows those cells.`,
        fewMany: (k, t) => `${k} groups have fewer than ${t} cells, in the group or in its rest. Their differences mostly show those cells.`,
        noRestTag: 'No rest',
        noRest: (name) => `'${name}' holds every grouped cell, so there is nothing to compare it with.`,
        whatRest: (others, title) => `The rest is all ${others} other groups of '${title}', not only the other levels of one factor.`,
        /** With groups turned off: the rest is of the groups that are on. The same words as the Cell-Gene Plot's button. */
        whatRestOn: (others, title) => `The rest is all ${others} other groups of '${title}' that are on, not only the other levels of one factor.`,
        restOff: (groups, cells) => (groups === 1 ? `The rest leaves out the group that is turned off (${cells.toLocaleString('en-US')} cells).`
            : `The rest leaves out the ${groups} groups that are turned off (${cells.toLocaleString('en-US')} cells).`),
        /** The Gene Plot's and Gene Table's "vs. rest" (A5 P2b): what the group and its rest hold, and what was left out of the rest. */
        counts: (group, n, rest) => `${group}: ${Number(n).toLocaleString('en-US')} cells \u00b7 rest: ${Number(rest).toLocaleString('en-US')} cells`,
        tableRest: 'The rest is all other cells shown.',
        tableNoRest: (name) => `'${name}' holds every cell shown, so there is nothing to compare it with.`,
        /** While the moments of the groups that are off are read, to leave them out of the rest. */
        reading: (done, total) => `Reading ${total === 1 ? '1 group' : `${total} groups`} that ${total === 1 ? 'is' : 'are'} turned off, to leave ${total === 1 ? 'it' : 'them'} out of the rest (${done} of ${total}).`,
        readingMerge: (done, total) => `Reading ${total === 1 ? '1 other group' : `${total} other groups`} for the rest (${done} of ${total}).`
    }),
    /** What a colour bar or a CSV header says of the scaling. */
    scaled: Object.freeze({
        none: 'not scaled',
        var: 'scaled 0 to 1 per gene',
        group: 'scaled 0 to 1 per group',
        z_groups: 'z-score per gene, across groups',
        z_pooled: 'z-score per gene, against all grouped cells'
    }),
    /**
     * The words of a one-row section's values (aggregation-unify-080.md 11): the set as one gene, by the rule of each
     * channel's statistic (cell-gene-model.js ROW_RULE).
     */
    rowStep: Object.freeze({
        name: Object.freeze({ rows_mean: 'Mean of the gene rows', rows_sum: 'Sum of the gene rows' }),
        /** A score where the step is named on its own (the CSV, the hover): "z-score mean score". */
        score: (method) => `${method} score`,
        /** Over cells (Box, Violin, Swarm) a one-row section is one score per cell by the section's method: the line of the card. */
        cellReading: (method, count, layer) => `Each cell: ${method} of ${count} ${count === 1 ? 'gene' : 'genes'} \u00b7 ${layer}.`,
        /** Under fraction of cells the set is the share of cells expressing at least one gene (aggregation-unify-080.md 10.1a). */
        anyGeneHow: 'any gene',
        anyGene: (title, up, down, t, layer) => `Fraction of cells expressing at least one of ${title}'s ${up} ${down > 0 && up > 0 ? 'up ' : ''}genes (> ${t}) \u00b7 ${layer}`,
        /** What a one-row section shows under each statistic, for its tooltip (the rule of cell-gene-model.js ROW_RULE). */
        reading: Object.freeze({
            mean: "the mean of the genes' means", mean_vs_rest: "the mean of the genes' mean differences vs. the rest", zscore_mean: 'the z-score mean score of the set', fraction_of_cells: 'the fraction of cells expressing at least one gene',
            mean_expressing: "the mean of the genes' means over their expressing cells", sum: "the sum of the genes' sums", sd: "the mean of the genes' SDs",
            count: "the group's size", downMean: "the signature's mean score (up minus down)"
        }),
        /** The cell step of a score, in the legend. */
        cells: Object.freeze({
            zscore_mean: () => 'mean', mean: () => 'mean', mean_vs_rest: () => 'mean difference vs. rest', sum: () => 'sum', sd: () => 'SD'
        }),
        /** The legend's and hover's name of a row's quantity: the two steps, in the order they are taken. */
        quantity: Object.freeze({
            rows: (stat, how) => `cells: ${stat}; genes: ${how}`,
            score: (method, cells) => `genes: ${method}; cells: ${cells}`
        }),
        how: Object.freeze({ rows_mean: 'mean', rows_sum: 'sum' })
    }),
    noExpressingCells: 'no expressing cells',
    /** A size legend whose dots are drawn smaller than the plot's, to fit their slot: 1 to `n` (draw.js sizeLegendParts). */
    legendScaled: (n) => `(legend scaled 1:${n})`,
    csv: Object.freeze({ section: 'Section', row: 'Row', group: 'Group', cells: 'Cells', note: 'Note',
        genesCombined: Object.freeze({ color: 'Color: genes combined by', size: 'Size: genes combined by' }) }),
    /** The 3D view (UX 6b, WP-12): the toggle, the Height measure, the scene's axes, the strip and the export. */
    view3d: Object.freeze({
        button: '3D',
        buttonHelp: 'Show the matrix as 3D bars: height and color, and in dots the footprint area for Size.',
        buttonOnHelp: 'Back to the 2D plot.',
        height: 'Height',
        sameAsColor: 'Same as Color',
        heightAsColor: 'Height: as Color',
        heightHelp: 'Same as Color draws the colors\' numbers, scaling included. A statistic of its own is drawn unscaled.',
        genes: 'Genes',
        groups: 'Groups',
        leftOut: '3D does not draw dendrograms, strips, section brackets, totals or printed values.'
    }),
    /** The Cell-Gene Plot when every group of its grouping is turned off (group-off-rev3-082.md 3). */
    allOff: (title) => `Every group of '${title}' is turned off: there is nothing to draw.`,
    openGrouping: 'Open grouping',
    /** What a narrow plot gave up so the matrix keeps its columns readable (panels/cell-gene/draw.js fitMatrix): the strip. */
    narrow: Object.freeze({
        tag: 'Narrow',
        totals: 'Totals hidden at this width.',
        dendrogram: "The groups' dendrogram hidden at this width.",
        legend: 'Legends narrowed at this width.'
    }),
    /**
     * Cluster ▾ and Plot Options (UX 3.1, 3.3, 3.4; panels/cell-gene/options.js): the menus' labels, the clustering's
     * sentences (CXG-24, CXG-25, Q2) and the scaling's help lines.
     */
    options: Object.freeze({
        cluster: 'Cluster ▾',
        plotOptions: 'Plot Options',
        clusterGenes: 'Cluster genes',
        clusterGroups: 'Cluster groups',
        off: 'Off',
        withinSections: 'Within sections',
        all: 'All',
        within: (factor) => `Within ${factor}`,
        summary: (linkage, distance) => `${linkage} linkage, ${distance}, on the values as displayed.`,
        /** The Linkage select's entries, and the linkage as the summary names it. */
        linkage: Object.freeze({ complete: 'complete', average: 'average', ward: 'Ward (Euclidean distance only)' }),
        linkageName: Object.freeze({ complete: 'Complete', average: 'Average', ward: 'Ward' }),
        distance: Object.freeze({ correlation: 'Pearson correlation', euclidean: 'Euclidean' }),
        wardSwitched: 'Ward needs Euclidean distance, so Distance is now Euclidean.',
        wardOnly: 'Ward needs Euclidean distance.',
        undo: 'Undo',
        leftOut: (n, noun) => `${fmt(n)} ${n === 1 ? noun : `${noun}s`} not clustered: too few values in common, or constant. They are at the end.`,
        /** The status strip's tag when the clustering left rows or groups out; its pop-over gives the sentences. */
        notClusteredTag: 'Partly clustered',
        tooMany: (title, n, limit) => `Not clustered: ${title} has ${fmt(n)} rows; clustering stops at ${fmt(limit)}.`,
        heading: Object.freeze({
            dots: 'Dots', colors: 'Colors', colorMap: 'Color map', colorRange: 'Color range', printValues: 'Print values', dotSizeRange: 'Dots size range', sections: 'Sections', labels: 'Labels', clustering: 'Clustering', legend: 'Legend', totals: 'Totals'
        }),
        /** Plot Options ▸ Dots: the largest dot as a share of its cell, the smallest in px. */
        largestDotOfCell: 'Largest dot (% of cell)',
        smallestDotPx: 'Smallest dot (px)',
        legendDotMin: 'Smallest legend dot (px)',
        notIn3d: 'Not drawn in 3D.',
        legendDotMinHelp: 'The size legend starts at the value whose dot is this wide, so its first entry is clearly visible. The dots in the plot keep their sizes.',
        /** Plot Options ▸ Legend: the size legend's dots (design cellgene-box-legend-083 B.2). */
        sizeCount: 'Size legend dots',
        sizeCountHelp: 'How many dots the size legend shows. Empty: up to 5, as many as fit. Fewer are drawn when the legend has no room for them.',
        sizeSpacing: 'Size legend spacing',
        sizeSpacingChoice: Object.freeze({ value: 'Even in value', area: 'Even in area', round: 'Round values' }),
        sizeSpacingHelp: 'Even in value: equal steps of the value. Even in area: equal steps of the dots\' area. Round values: values such as 0.2, 0.4, 0.6; the number of dots is then approximate.',
        sizeOrientation: 'Size legend orientation',
        sizeOrientationChoice: Object.freeze({ vertical: 'Vertical', horizontal: 'Horizontal' }),
        /** Largest dot's help: past the slider's end a share is typed, up to a ceiling. */
        largestDotHelp: (slider, ceiling) => `Over ${slider}%, type the share; values over ${ceiling}% are set to ${ceiling}%.`,
        /** Largest dot of a link saved before the dots filled their cells: its px, until the slider is moved. */
        largestPx: (px) => `${fmt(px)} px (saved)`,
        rangeWhat: Object.freeze({ color: 'Color', size: 'Size', height: 'Height' }),
        sizeMin: 'Size min',
        sizeMax: 'Size max',
        outlineColor: 'Dot outline color',
        outlineWidth: 'Dot outline width (px)',
        dotOpacity: 'Dot opacity',
        colorScale: 'Map',
        min: 'Min',
        max: 'Max',
        center: 'Center',
        centerDiverging: 'A center applies to a diverging color scale.',
        printValues: 'Print values in cells',
        gap: 'Gap between sections',
        gapUnit: 'cells',
        gapHelp: 'Empty space between two sections, in columns (rows when the axes are swapped). 0 puts them side by side; a fraction such as 0.5 is fine.',
        sectionTitles: 'Show section titles',
        geneLabels: 'Gene labels',
        groupLabels: 'Group labels',
        plotTitle: 'Plot title',
        colorTitle: 'Color bar title',
        sizeTitle: 'Size legend title',
        linkageLabel: 'Linkage',
        distanceLabel: 'Distance',
        dendrograms: 'Dendrograms',
        colorBar: 'Color bar',
        sizeLegend: 'Size legend',
        strips: 'Strip legend',
        totals: 'Cells per group',
        /** The band of each group in its own colour, beside the factors' strips, and its switch in Plot Options. */
        groupBand: 'Group',
        colorStrips: 'Color strips',
        colorStripsChoice: Object.freeze({ factors: 'Factors', group: 'Group', none: 'None' }),
        sortGroups: 'Sort groups by size',
        scalingNote: 'Groups with no value are skipped; a constant gene gives 0.',
        pooledNote: 'A one-row section has no pooled cells of its own, so it is z-scored across its own groups.',
        csv: 'Download CSV',
        /** The strips' legend, past the levels it has room for. */
        more: (n) => `+ ${fmt(n)} more`,
        // 0.8.0 WP-2: Cluster ▾, Color ▾ and Plot Options as pop-overs (design note options-ux-080, decisions c to g)
        colorMenu: valuesMenu.button,
        popoverTitle: Object.freeze({ cluster: 'Cluster', color: valuesMenu.name, plotOptions: 'Plot Options' }),
        reverse: 'Reverse',
        dendrogramGenes: 'Genes',
        dendrogramGroups: 'Groups',
        exportHeading: 'Export',
        resetColor: 'Reset',
        resetColorHelp: 'The color scale, its direction and range, and the dot sizes go back to their defaults.'
    }),
    /**
     * What the plot says in each of its states (UX 3.5; SHR-27, SHR-32, SHR-47, SHR-48, CXG-17, CXG-19, CXG-27):
     * panels/cell-gene/states.js words its notices, its checklist and its strip with these alone. No string names a
     * command (N3).
     */
    states: Object.freeze({
        checklist: Object.freeze({
            label: 'To draw this plot', groups: 'Choose groups', genes: 'Add genes', groupsButton: 'Groups ▾', genesButton: 'Add genes ▾'
        }),
        genes: (n) => `${n.toLocaleString('en-US')} ${n === 1 ? 'gene' : 'genes'}`,
        rows: (n) => `${n.toLocaleString('en-US')} ${n === 1 ? 'row' : 'rows'}`,
        million: 'million',
        billion: 'billion',
        grouping: (cells) => `Grouping ${cells} cells…`,
        reading: (genes, done, total) => `Reading ${genes}${total > 0 ? `: ${done.toLocaleString('en-US')} of ${total.toLocaleString('en-US')}` : ''}`,
        waiting: hw.waiting,
        waitingFor: (title) => `Waiting for ${title} to finish.`,
        held: (edits, duration) => `Showing the previous plot. ${edits === 1 ? '1 change' : `${edits.toLocaleString('en-US')} changes`} not applied.` +
            `${duration ? ` ${duration.charAt(0).toUpperCase()}${duration.slice(1)}.` : ''}`,
        ask: (genes, cells, duration, values) => `Reading ${genes} over ${cells} cells: up to ${duration} (${values} stored values).`,
        refusedCost: (duration, limit = '') => `Not run: it is estimated at ${duration}${limit}.`,
        costWayOut: 'Use fewer genes, a smaller subset, or a layer stored by gene (CSC).',
        /** The same, for a layer that is already stored by gene (CSC): that way is closed. */
        costWayOutCsc: 'Use fewer genes or a smaller subset.',
        refusedCsr: (layer, genes, n, duration) => `${layer} is stored by cell (CSR), so ${genes} ${n === 1 ? 'means' : 'mean'} reading the whole matrix: ${duration}.`,
        csrWayOut: 'A copy of the layer stored by gene (CSC) makes this fast; see the documentation.',
        tooLarge: (groups, rows, cells, limit) => `${groups} × ${rows} = ${cells} cells of the matrix; the limit is ${limit}.`,
        tooLargeWayOut: 'Remove a section or use fewer groups.',
        /** A Box or Violin whose boxes the server would hold in memory above `box_values` (A7b). */
        boxValues: (count, limit) => `Each group's box would hold ${count} values in all; the limit is ${limit}.`,
        oneCell: `One cell per group: ${word.fractionOfCells} is 0 or 1.`,
        failed: (reason) => `Could not be computed: ${reason}.`,
        noAnswer: hw.stoppedResponding,
        matrix: (groups, rows) => `${groups} × ${rows}`,
        noValue: (n) => `${n.toLocaleString('en-US')} ${n === 1 ? 'cell of the matrix has' : 'cells of the matrix have'} ${word.noValue}`,
        buttons: Object.freeze({
            compute: 'Compute', fewer: 'Fewer genes', update: 'Update', retry: 'Retry', heatmap: 'Show as Heatmap',
            oneRow: (title) => `Show ${title} as one row`, removeSection: (title) => `Remove ${title}`, openGrouping: 'Open grouping',
            cancel: (sharers) => (sharers > 1 ? `Cancel for ${sharers} plots` : 'Cancel')
        }),
        tags: Object.freeze({
            computing: 'Computing…', queued: 'Plot queued', awaiting: 'Not computed', refused: 'Plot refused', tooLarge: 'Too large',
            failed: 'Plot failed', held: 'Out of date', noSize: 'No size', notDrawn: 'Not drawn'
        }),
        /** Plotly threw while drawing: the figure is cleared and the next change draws it afresh. */
        notDrawn: (why) => `The plot could not be drawn (${why}). Change a setting to draw it again.`
    }),
    /**
     * Color and Size sources (WP-4, FB-2a, decision 31): each measure's `statistic of layer above threshold`, every
     * statistic and layer listed, and the limit counted in values (finding 9).
     */
    sources: Object.freeze({
        of: 'of',
        above: 'Expressed above',
        threshold: 'expressed above',
        thresholdHelp: 'A cell counts as expressing above this value.',
        /**
         * Expressed above where something else sets it (aggregation-hover-082.md 7.2): the menu has no box by default, only
         * the owner's level and a link to where it is set; an override of this plot's own is a second line with Change and
         * Remove, and "Use a different level here…" makes one. `ownerWord` is "Grouping 1's Methods".
         */
        thresholdSetIn: (owner, value) => `Expressed above ${value}, set in ${owner}'s Methods.`,
        thresholdMethods: (owner) => `${owner}'s Methods`,
        thresholdHere: (value, owner, ownerValue) => `Expressed above ${value} here (${owner} uses ${ownerValue}).`,
        thresholdOther: 'Use a different level here\u2026',
        thresholdChange: 'Change',
        thresholdRemove: 'Remove',
        /** The box a different level is typed in: its placeholder is the owner's level. */
        thresholdAuto: (value, owner) => `${value} (${owner})`,
        /** "3 genes on 2 layers": genes (in words) read on `n` layers, or at `n` thresholds. */
        geneReads: (genes, n, cause) => (cause === 'layers' ? `${genes} on ${n} layers` : cause === 'thresholds' ? `${genes} at ${n} thresholds` : genes),
        tooManyValues: (groups, features, values, limit) => `${groups} × ${features} = ${values} values; the limit is ${limit}.`,
        features: (n) => `${n.toLocaleString('en-US')} ${n === 1 ? 'value per group' : 'values per group'}`,
        readTwice: Object.freeze({
            layers: (n) => `Color and Size read different layers, so each gene is read ${n === 2 ? 'twice' : `${n} times`}.`,
            thresholds: (n) => `Color and Size use different thresholds, so each gene is read ${n === 2 ? 'twice' : `${n} times`}.`
        }),
        tooManyValuesWayOut: 'Remove a section, use fewer groups, or read Color and Size on one layer.'
    })
});

/**
 * The words of the Cell Count Plot (UX 4.1 to 4.5): its modes, the labels of its rows, the entries of Height and Color,
 * the titles a value axis and a hover take, and the CSV headers. `count`, `fill`, `hoverCount`, `hoverShare`, `share`,
 * `measure` and `topLevel` are what panels/cell-count/draw.js reads as its `words`. (`measure` is the code's name for a
 * statistic of a per-cell source; the interface says "statistic".)
 */
const countPlot = Object.freeze({
    count: 'Cells',
    fill: 'Fraction of cells in each bar',
    hoverCount: 'Cells',
    hoverShare: 'Fraction',
    /** A value axis of shares, by its base (plan 1.6 share bases), with the inputs' names. */
    share: (base, names = {}) => {
        switch (base) {
            case 'x': case 'column': return `Fraction within each ${names.x || 'X'}`;
            case 'split': return `Fraction within each ${names.split || 'color'}`;
            case 'row': return `Fraction within each ${names.y || 'Y'}`;
            default: return `Fraction of ${word.cellsShown}`;
        }
    },
    /** A value axis of a statistic of a source ("Mean of Mrpl15 · logged_counts"). */
    measure: (stat, source, above) => {
        switch (stat) {
            case 'sum': return `Sum of ${source}`;
            case 'fraction_of_cells': return `Fraction of cells with ${source} above ${above === undefined ? 0 : above}`;
            case 'mean_expressing': return `Mean of ${source} in cells above ${above === undefined ? 0 : above}`;
            case 'fraction_of_total': return `% of total ${source}`;
            case 'sd': return `SD of ${source}`;
            case 'zscore': return `Mean of ${source}, as z-score against all counted cells`;
            default: return `Mean of ${source}`;
        }
    },
    topLevel: (name) => `Most frequent ${word.level} of ${name}`,
    csv: Object.freeze({ count: 'Cells', share: 'Fraction', measure: capital(word.statistic) }),
    /** The Mode select: its groups in order, each with its modes (UX 4.1). */
    modeGroups: Object.freeze([
        Object.freeze({ label: 'Counts', modes: Object.freeze(['bar', 'histogram', 'pie']) }),
        Object.freeze({ label: 'Two inputs', modes: Object.freeze(['hist2d', 'heatmap']) }),
        Object.freeze({ label: 'Smoothed', modes: Object.freeze(['density', 'density2d']) }),
        Object.freeze({ label: 'Sets', modes: Object.freeze(['venn', 'upset']) })
    ]),
    modes: Object.freeze({
        bar: 'Bar', histogram: 'Histogram', pie: 'Pie', hist2d: '2D histogram', heatmap: 'Heatmap',
        density: 'Density', density2d: '2D density', venn: 'Venn', upset: 'UpSet'
    }),
    /** The labels of the rows (UX 4.1); a pie's X is its slices. */
    rows: Object.freeze({
        mode: 'Mode', x: 'X', y: 'Y', split: 'Color by', slices: 'Slices', height: 'Height', color: 'Color', labels: 'Labels',
        sets: capital(plural.set), factor: 'Of', source: 'Of', above: 'Above'
    }),
    /** The two buttons of a measure line, each titled with the step it takes: cells to a bar, then a set's genes to a cell. */
    measureStat: Object.freeze({
        label: "Statistic over each bar's cells",
        aggregationOver: (name) => `Aggregation over ${name}'s genes`
    }),
    arrangement: Object.freeze({ stack: 'Stacked', dodge: 'Side by side', overlay: 'Overlaid', fill: 'Filled' }),
    /** Why an arrangement does not apply (its title, where it is disabled). */
    arrangementRefused: Object.freeze({
        dodgeBins: 'Bins of a number cannot sit side by side. Overlaid shows each level over the others.'
    }),
    /** Why a view cannot draw the X (the Mode select's title of a disabled view). */
    viewRefused: Object.freeze({ histogramNumeric: 'Histogram needs a numeric axis.' }),
    /** What a switch of view by the X axis type says, once. */
    viewSwitched: Object.freeze({
        toHistogram: 'A number as X: shown as Histogram. Bar shows its bins as categories.',
        toBar: 'Histogram needs a numeric axis: shown as Bar.',
        fallback: 'Histogram needs a numeric axis, so this plot is drawn as Bar.'
    }),
    /** The entries of Height and Color (UX 4.5), and the help line of each. */
    value: Object.freeze({
        none: 'None',
        count: 'Count',
        share: Object.freeze({
            all: `Fraction of all ${word.cellsShown}`, x: 'Fraction within each X', split: 'Fraction within each color',
            row: 'Fraction of the row', column: 'Fraction of the column', total: 'Fraction of the total'
        }),
        /** The statistic of the source below (the Value select's one entry), and the statistics a 3D height can read (the shared table's names). */
        statistic: `${capital(word.statistic)} of…`,
        stat: Object.freeze({ mean: 'Mean', fraction_of_cells: 'Fraction of cells', mean_expressing: 'Mean of expressing cells', sum: 'Sum', sd: 'SD',
            fraction_of_total: '% of total', zscore: 'Mean, as z-score against all counted cells' }),
        topLevel: `Most frequent ${word.level} of…`,
        groups: Object.freeze({ share: 'Fraction', stat: capital(word.statistic) })
    }),
    valueHelp: Object.freeze({
        none: 'One color for every bar.',
        countUpset: 'Each bar colored by its cells, on the color scale.',
        count: 'Cells in the bar.',
        countColor: 'Cells in the rectangle.',
        share: 'As a fraction, 0 to 1.',
        heatmapShare: 'As a fraction, 0 to 1: of the row, of the column, of the total.',
        stat: 'A statistic of the source below, over the cells of the bar.',
        zscore: "The bar's mean, as a z-score against all counted cells.",
        topLevel: `Colors each rectangle by its commonest ${word.level}.`
    }),
    labels: Object.freeze({ none: 'None', count: 'Count', share: 'Fraction', percent: 'Percent', measure: capital(word.statistic) }),
    /** A Venn's own controls (next to a pie's Labels and Names): what its regions print, the set names, and area by count. */
    venn: Object.freeze({
        labels: Object.freeze({ both: 'Count and fraction', countPercent: 'Count and %', count: 'Count', share: 'Fraction', percent: '%', none: 'None' }),
        names: 'Names', namesTitle: 'Print each set\'s letter and name beside its circle (the whole name is in its hover)',
        area: 'Area reflects counts',
        areaTitle: 'Draw each circle\'s area in proportion to its set and each overlap\'s in proportion to the cells in both (exact for two sets, approximate for three; a region with no cells may vanish)'
    }),
    /** A pie's slices: their names, and their colours (continuous for bins of a number, the level palette for categories). */
    slices: Object.freeze({
        names: 'Names', namesTitle: 'Print each slice\'s name on it (a slice too small for it shows it in its hover only)',
        colours: 'Slice colors', continuous: 'Continuous', levels: 'Level palette',
        refused: 'Slices that are categories have no order to color by; bins of a number do.',
        byCentre: 'Slices take the color of their bin\'s center. The bar shows the numbers.',
        byOrder: 'These bins are drawn evenly (log, equal-count or manual), so slices take the color of their bin\'s order: each bin is one step.',
        barCentre: (name) => `${name} (bin center)`, barOrder: (name) => `${name} (bin order)`
    }),
    buttons: Object.freeze({
        sort: 'Sort by height', reverse: 'Reverse', horizontal: 'Horizontal', options: 'Plot Options', ring: 'Hole', log: 'Log count axis',
        fade: 'Fade by its fraction', csv: 'Download CSV', chooseLevels: `Choose ${plural.level}`, undo: 'Undo',
        adjust: 'Smoothing', bySize: 'Scale curves by level size'
    }),
    /**
     * The 3D view (UX 6b, WP-11): the toolbar's `3D` toggle, the Height row, why 3D is not offered, what the strip says and
     * Plot Options' 3D section.
     */
    view3d: Object.freeze({
        button: '3D',
        buttonHelp: 'Show the plot as 3D bars: the colors as they are, the height of each bar from its own source.',
        buttonOnHelp: 'Back to the 2D plot.',
        heightRow: '3D height',
        sameAs: (what) => `Same as ${what}`,
        heightHelp: 'Same as the color draws the color\'s numbers as heights. A count, a fraction or a statistic can be the height instead.',
        hoverHeight: 'Height',
        leftOut: '3D does not draw printed values, a log count axis, horizontal bars, arrangements or the fade by fraction.',
        refused: Object.freeze({
            mode: '3D is for the 2D histogram, the heatmap and the bar plot with a Color by.',
            needSplit: '3D needs a Color by: the bars stand over X and Color by.',
            layers: 'A 2D histogram with a Color by is drawn in layers. 3D draws it without the Color by.'
        })
    }),
    /** The layers of a 2D density, each a box of Plot Options. */
    layers: Object.freeze({
        image: 'Density as opacity', imageOne: 'Density as color scale', lines: 'Isolines', fill: 'Filled isolines', points: 'Cell points',
        last: 'At least one layer stays on: with none, nothing would be drawn.'
    }),
    adjustProblem: 'Enter a number from 0.1 to 10.',
    /**
     * The Values pop-over, named as the Cell-Gene Plot's, `valuesMenu` (A5 M7a): the colour map, Reverse, the range (of the colour scale, or of a
     * density) and the palette of a Color by's levels. The Cell points' size and opacity are Plot Options' Points section.
     */
    colour: Object.freeze({
        button: valuesMenu.name, title: valuesMenu.name, pointsSection: 'Points', sectionMap: 'Color map', sectionRange: 'Color range', map: 'Map', reverse: 'Reverse', min: 'Min', max: 'Max', center: 'Center', auto: 'auto',
        densityRange: 'Density range', points: 'Cell points', pointSize: 'Point size (px)', pointOpacity: 'Point opacity', pointFade: 'Density as opacity',
        palette: 'Level palette', reset: 'Reset',
        problem: 'Enter a number, or leave it empty for automatic.',
        centerNote: 'Center has no effect while both Min and Max are set.', printHint: Object.freeze({ lead: 'Numbers in the cells:', link: 'Labels', tail: ', in the plot\'s controls.' })
    }),
    /** The inputs a mode does not read, still stored (CNT-6, UX 4.2). */
    kept: (items) => `Kept for other modes: ${items.join(' · ')}`,
    /** The compact binning line of a numeric input (UX 4.4). */
    bins: (parts) => `Bins: ${parts.join(' · ')}`,
    empty: Object.freeze({ choose_x: 'Choose X to count cells.', choose_y: 'Choose Y to count cells.', choose_sets: `Add two or more ${plural.set}.` }),
    needsNumeric: (mode, input, name) => `${mode} needs a numeric ${input}. ${name} is categorical.`,
    tooManySets: 'Venn shows 2 or 3 sets.',
    notDrawn: (mode) => `${mode} is not available in this build.`,
    counting: (n) => `Counting ${n.toLocaleString('en-US')} cells…`,
    /** A plan refused before any request (UX 4.3): the count and the limit; `colorsAs` names a mode in "… colors up to". */
    limit: Object.freeze({
        levels: (name, n, mode, max) => `${name} has ${fmt(n)} ${plural.level}; ${mode} shows up to ${fmt(max)}.`,
        bins: (name, n, mode, max) => `${name} has ${fmt(n)} bins; ${mode} shows up to ${fmt(max)}.`,
        pair: (names, counts, mode, limits) => `${names[0]} × ${names[1]} is ${fmt(counts[0])} × ${fmt(counts[1])}; ${mode} shows up to ${fmt(limits[0])} × ${fmt(limits[1])}.`,
        colorBy: (name, n, mode, max) => `Color by ${name} has ${fmt(n)} ${plural.level}; ${mode} colors up to ${fmt(max)}.`,
        colorsAs: Object.freeze({ histogram: 'a histogram', density: 'a density', hist2d: '2D histogram', density2d: '2D density' }),
        sets: (mode, max) => `${mode} shows up to ${fmt(max)} ${plural.set}.`,
        grid: (mode, n, max) => `${mode} would count ${fmt(n)} cells of a grid; it counts up to ${fmt(max)}.`
    }),
    /** What a notice of the route's states calls a count (utils/source-notices.js `describeSource`). */
    notice: Object.freeze({
        thing: 'count', source: 'count', result: 'count', Computing: 'Counting', found: 'cells',
        act: Object.freeze({ to: 'count', ing: 'counting' }), computing: 'Counting…', off: `Cell Count Plot is turned off${hw.offSuffix}.`
    }),
    /** Choose levels when an input's levels, asked for alone, cannot be listed. */
    levelsList: Object.freeze({
        tooMany: (name, n, max) => `${name} has ${fmt(n)} ${plural.level} that hold a cell; Choose ${plural.level} lists up to ${fmt(max)}.`,
        notRead: (name, message) => `The ${plural.level} of ${name} could not be read${message ? `: ${String(message).replace(/[.\s]+$/, '')}` : ''}.`,
        retry: 'Retry'
    }),
    /** The way out of a refusal or of an input the mode cannot use (UX 4.2, 4.3). */
    wayOut: Object.freeze({
        bin: 'Bin it', levels: `Choose ${plural.level}`, removeSplit: 'Remove Color by', showAs: (mode) => `Show as ${mode}`,
        // the ways out of a size cap (T-CAP, utils/count-plot-model.js waysOut)
        splitBy: 'Split by another column ▾', switchTo: (mode) => `Switch to ${mode}`, fewerBins: 'Fewer bins',
        // what the status line says after each, so the step is never silent
        did: Object.freeze({
            switched: (mode) => `Switched to ${mode}.`,
            fewerBins: (bins) => `Bins set to ${Object.entries(bins).map(([f, n]) => `${f.toUpperCase()} ${n}`).join(', ')}.`
        }),
        // a column in the picker that is over the cap, greyed with its count
        overCap: (name, n, max) => `${name}: ${fmt(n)} ${plural.level}, at most ${fmt(max)}`
    }),
    /** The status strip (CNT-22, UX 4.7), its parts joined by `join`. */
    strip: Object.freeze({
        counted: (n) => `${fmt(n)} cells counted`,
        noValue: (n, name) => `${fmt(n)} without a value for ${name}`,
        outside: (n) => `${fmt(n)} outside the range`,
        leftOut: (n) => `${fmt(n)} in ${plural.level} left out`,
        off: (groups, title, cells) => `${groups === 1 ? '1 group' : `${fmt(groups)} groups`} of '${title}' ${groups === 1 ? 'is' : 'are'} turned off: ${fmt(cells)} cells not counted`,
        offGap: (groups, title) => `${groups === 1 ? '1 group' : `${fmt(groups)} groups`} of '${title}' turned off`,
        join: ' · '
    }),
    /** Save as grouping (CNT-7, UX 4.7). */
    saveGrouping: Object.freeze({
        button: `Save as ${word.grouping}`,
        title: `Save as ${word.grouping}`,
        factors: (names, groups) => `${capital(plural.factor)}: ${names.join(', ')}. ${count(groups, 'group')}.`,
        binned: (name, n) => `${name} (${fmt(n)} bins)`,
        clamp: (n) => `${n === 1 ? '1 cell' : `${fmt(n)} cells`} outside the range will go into the end bins (a ${word.grouping} keeps every cell).`,
        overGroups: (n, max) => `Would make ${fmt(n)} ${plural.group}; a ${word.grouping} holds up to ${fmt(max)}. Use fewer bins first.`,
        overBins: (name, n, max) => `${name} has ${fmt(n)} bins; a ${word.factor} of a ${word.grouping} holds up to ${fmt(max)}. Use fewer bins first.`,
        cancel: 'Cancel',
        save: 'Save'
    }),
    /** A 2D density drawn on the cell locations: the strip's notice and why it is refused. */
    points: Object.freeze({
        label: 'Cell points',
        above: ' The points are drawn above all the densities.',
        all: (drawn, total) => `Cells drawn as points: ${drawn.toLocaleString('en-US')} of ${total.toLocaleString('en-US')}.`,
        sample: (drawn, loaded, total) => `Cells drawn as points: ${drawn.toLocaleString('en-US')} of a random sample of ${loaded.toLocaleString('en-US')} of the ${total.toLocaleString('en-US')} cells.`,
        tooMany: (total, limit) => `Cell points load the position of every cell, and ${total.toLocaleString('en-US')} cells are more than the ${limit.toLocaleString('en-US')} it takes. Turn on a subset to use them.`,
        source: (input) => (input === 'split' ? 'Cell points take a Color by that is an obs column of categories.'
            : `Cell points take the ${input.toUpperCase()} axis from an obs column, an embedding or a gene.`),
        loading: 'Loading cell locations…',
        failed: (why) => `Cell points could not be loaded: ${why}`
    }),
    /** A density's sentences (CNT-10, UX 4.4): in Plot Options and the strip. */
    density: Object.freeze({
        axis: 'Density',
        axisBySize: 'Density, scaled by level size',
        bandwidth: (hs, adjust, dims) => `Bandwidth ${hs.join(' and ')} (Scott's rule × ${adjust})${dims === 2 ? ', per axis; it ignores correlation between X and Y' : ''}.`,
        range: (outside) => `Range from the 0.1st to the 99.9th percentile: ${outside === 0 ? 'all cells are counted'
            : `${outside.toLocaleString('en-US')} ${outside === 1 ? 'cell outside is' : 'cells outside are'} not counted`}.`,
        floor: 'Bandwidth raised to the grid\'s resolution.'
    })
});

/** The sets of a Venn or UpSet (UX 4.6, CNT-5, CNT-12): the set list, Add set and an UpSet's own options. */
const countSets = Object.freeze({
    add: `Add ${word.set}`,
    /** The kinds Add set offers, in its order. */
    kinds: Object.freeze({
        table: 'Cell table…', boolean: 'Boolean column…', levels: 'Levels of a column…', condition: 'Condition on a number…',
        group: `${capital(word.group)} of a ${word.grouping}…`,
        neighbors: 'Neighbors of a cell…'
    }),
    /** Where each kind of set reads from, after its label in the Add set menu (as Add factor's entries have). */
    kindSources: Object.freeze({ table: 'table', boolean: 'obs', levels: 'obs', condition: 'obs, layer', group: 'grouping', neighbors: 'obsp' }),
    /** A row's source line: the type it reads from and its name. */
    sourceLine: (type, name) => `${type} ${name}`,
    sourceTitle: 'What this set reads from',
    sourceTypes: Object.freeze({ obs: 'obs', layer: 'layer', table: 'table', grouping: 'grouping', score: 'score', obsp: 'obsp' }),
    /** A neighbors set: the cells that have a value in a cell's row of an obsp matrix (the grouping's Add factor, Neighbors of a cell). */
    neighbors: Object.freeze({
        text: (cell, key) => `Neighbors of ${cell} (${key})`,
        matrix: 'Matrix', cell: 'Cell', useFocused: 'Use focused cell',
        needsMatrix: 'This dataset has no obsp matrix.', needsCell: 'Type a cell.'
    }),
    /** The Venn with Area reflects counts says how well its areas follow the counts (venn-area-082.md 3.2, 4.3): always, under the plot. */
    fit: Object.freeze({
        match: 'Areas match the counts.',
        within: (pct) => `Areas match the counts within ${pct}% of the cells in the sets.`,
        withEllipses: ', drawn with ellipses',
        ellipsesNote: 'Drawn with ellipses.',
        approximate: (pct) => `Areas are approximate, within ${pct}% of the cells in the sets.`,
        large: (names) => `Drawn too large: ${names}.`,
        small: (names) => `Drawn too small: ${names}.`,
        poor: (pct) => `Areas do not follow the counts well (within ${pct}%).`,
        notDrawn: (list, cells) => `Not drawn: ${list}, ${cells.toLocaleString('en-US')} cells.`,
        cannot: (reason) => `Areas cannot follow these counts: ${reason}. Showing equal circles.`,
        drawnOf: (area) => `drawn ${area} of the area`,
        drawnOfCells: (area, cells) => `drawn ${area} of the area, ${cells} of the cells`,
        mark: '\u2020',
        markNote: (mark) => `${mark} marks a region drawn off scale.`,
        poorTag: 'Poor fit',
        poorTitle: 'These counts cannot be drawn to scale with circles or ellipses.',
        equalButton: 'Show equal circles',
        equalStep: 'show equal circles',
        notDrawnTag: 'Regions not drawn',
        setSized: (letter, name, size) => `${letter} \u00B7 ${name} (${size.toLocaleString('en-US')})`
    }),
    tooMany: (max) => `UpSet shows up to ${max} ${plural.set}.`,
    cells: (n) => `${n.toLocaleString('en-US')} cells`,
    noValue: (n) => `${n.toLocaleString('en-US')} without a value, counted as out`,
    universe: (shown, none) => `Universe: the ${shown.toLocaleString('en-US')} ${word.cellsShown}. ${none.toLocaleString('en-US')} are in no ${word.set}.`,
    /** A set's row text when it has no name of its own. */
    levels: (column, labels) => `${column} is ${labels.join(', ')}`,
    /** The comparisons of a condition, as a row writes them. */
    ops: Object.freeze({ '>': '>', '>=': '≥', '<': '<', '<=': '≤' }),
    condition: (name, op, value, layer) => `${name} ${op} ${value}${layer ? ` (${layer})` : ''}`,
    group: (grouping, name) => `${grouping}: ${name}`,
    follows: '(follows the bin)',
    deleted: 'deleted',
    choose: 'Choose…',
    computingGroups: `Computing ${plural.group}…`,
    noGroups: `No ${plural.group} yet.`,
    tooManyCategories: (n, max) => `${n.toLocaleString('en-US')} categories; a ${word.set} picks from up to ${max.toLocaleString('en-US')}. Use a condition or a ${word.grouping}.`,
    needsNumber: 'Choose a numeric source.',
    needsValue: 'Enter a number.',
    buttons: Object.freeze({
        more: `More for this ${word.set}`, remove: 'Remove', rename: 'Rename', chooseAnother: 'Choose another',
        definition: `Change what the ${word.set} is`, colour: (name) => `Color of ${name}`, saveName: 'Save the name', cancel: 'Cancel'
    }),
    setTitle: (letter) => `${capital(word.set)} ${letter}`,
    shareTitle: `Fraction of the ${word.cellsShown}`,
    renameHint: 'Double-click to rename. Enter saves, Escape cancels, Tab saves and moves to the next set.',
    renameLabel: `Name of the ${word.set}`,
    /** An UpSet's own options (UX 4.2): Sort, Show top, Minimum size. */
    sort: 'Sort',
    sortBy: Object.freeze({ size: 'By size', degree: 'By degree' }),
    top: 'Show top',
    minSize: 'Minimum size',
    topProblem: (max) => `Enter a whole number from 1 to ${max.toLocaleString('en-US')}.`,
    minSizeProblem: 'Enter a whole number, 0 or more.'
});

/**
 * What a notice says while a computation waits or runs (SHR-47, SHR-48, UX 3.5): the server's place for it and the
 * time left. The page never names whose a job ahead is unless it is its own; these are the fallback sentences.
 */
const progress = Object.freeze({
    /** An off-screen plot asks for nothing: the page computes it when it is on screen. */
    offScreen: 'Computes when this plot is on screen.',
    offScreenTag: 'Not on screen',
    ahead: (n) => `${hw.waitingAhead} ${n.toLocaleString('en-US')} ${n === 1 ? 'computation' : 'computations'} ahead.`,
    sharing: (n) => `${hw.sharing} ${n.toLocaleString('en-US')} other ${n === 1 ? 'computation' : 'computations'}.`,
    left: (duration, sharing) => `${duration} left${sharing ? ' while sharing' : ''}`,
    keepWorking: `${capital(plural.grouping)} and counts keep working.`,
    /** Under a refusal by cost: the limit of the confirm tier, from the estimate's `max_s` (SHR-32). */
    overLimit: (minutes) => `The limit is ${minutes.toLocaleString('en-US')} ${minutes === 1 ? 'minute' : 'minutes'}.`,
    /** ... and the way out, by the store's refusal reason (utils/derived-store.js). */
    wayOut: Object.freeze({
        score_too_expensive: 'Use fewer genes.',
        groups_too_expensive: `Use fewer genes or ${plural.group}, or a subset.`
    }),
    // a control that waits for the page to finish starting before it acts (a panel set's Load)
    loading: 'Loading…'
});

/**
 * The refusals of a source's own gates, decided in the page before anything is asked (utils/group-sources.js): what refused it,
 * with its figure and its limit, and the way out. A notice says these where it would otherwise say "too large to compute".
 */
const gateRefusal = Object.freeze({
    nested_too_deep: Object.freeze({
        head: (depth, limit) => `nests ${word.grouping}s ${depth.toLocaleString('en-US')} deep; a ${word.grouping} can use ${plural.grouping} at most ${limit.toLocaleString('en-US')} deep`,
        headNoFigures: `nests ${plural.grouping} deeper than a ${word.grouping} can`,
        wayOut: `Use a column of a deeper ${word.grouping} instead.`
    }),
    table_too_many_cells: Object.freeze({
        head: (cells, limit) => `reads a cell table of ${cells.toLocaleString('en-US')} cells; a cell table lists up to ${limit.toLocaleString('en-US')}`,
        headNoFigures: 'reads a cell table of more cells than a cell table lists',
        wayOut: 'Use a subset, or divide by a column.'
    })
});

/**
 * The sentence a notice says for a reason the server gives (the engine's limits, E6a's route, E6b's busy wait), and
 * whether trying again can help: a limit gives the same answer every time, so it offers no Retry.
 */
const reasons = Object.freeze({
    too_many_measures: Object.freeze({ retry: false,
        text: `It asks for more ${plural.statistic} at once than one computation takes. Use fewer ${plural.statistic}.` }),
    too_many_thresholds: Object.freeze({ retry: false,
        text: 'It compares one gene with more thresholds than one computation takes. Use fewer thresholds for that gene.' }),
    range_too_wide: Object.freeze({ retry: false,
        text: 'Its values span more than a number can hold, so no bin width fits. Set a range, or leave out the extreme values.' }),
    unsupported_column: Object.freeze({ retry: false,
        text: 'It reads a column whose values are not numbers, categories or text (dates, for example). Use another column.' }),
    too_many_values: Object.freeze({ retry: false,
        text: `It asks for too many values at once (${plural.group} times genes and ${plural.statistic}). Use fewer ${plural.group} or fewer genes.` }),
    too_many_partitionings: Object.freeze({ retry: false,
        text: `It has more ${plural.factor} than a ${word.grouping} holds. Remove a ${word.factor}.` }),
    obsp_too_large: Object.freeze({ retry: false,
        text: 'A row of an obsp matrix can be a source for up to 1M cells. Use a subset of up to 1M cells, or an obs or obsm column.' }),
    set_length_mismatch: Object.freeze({ retry: true,
        text: `A ${word.set} no longer matched the ${word.cellsShown}; they changed while it was sent. Try again.` }),
    read_busy: Object.freeze({ retry: true,
        text: hw.busy }),
    store_changing: Object.freeze({ retry: true,
        text: 'The dataset is being written to. Try again when writing has stopped.' })
});

/**
 * What a z-score mean of a group says of the reference it is taken against: each gene's mean and SD over all cells, kept by the
 * server in a file beside its other caches (G1b to G1d). `when` is a duration in words ("about 6 minutes"); a "part" is one
 * run of the layer's stored chunks the file sums on its own, so one changed chunk costs one part.
 */
const reference = Object.freeze({
    /** The first use of a layer: asked before the gene statistics are computed. */
    build: (layer, when) => `Z-score mean scales each gene by its mean and SD over all cells. Computing them for '${layer}' takes ${when}, once; they are kept for later plots.`,
    /** A layer that changed on disk since its statistics were kept: asked before they are updated. */
    update: (layer, when) => `'${layer}' has changed on disk. Each gene's mean and SD over all cells are updated first (${when}).`,
    /** The question before a "vs. rest" computes the kept gene statistics it takes the rest from (A5 P2b). */
    buildVsRest: (layer, when) => `Mean difference vs. rest compares the group with all other cells. Computing each gene's mean and SD over all cells of '${layer}' takes ${when}, once; they are kept for later plots.`,
    /** After a request that found the layer changed and brought its kept statistics up to date. */
    updated: (layer) => `'${layer}' has changed on disk. Each gene's mean and SD over all cells were updated.`,
    /** The tooltip of the "Data changed" tag: how much of the layer was read again. */
    updatedDetail: (n, of, layer) => `${Number(n).toLocaleString('en-US')} of ${Number(of).toLocaleString('en-US')} chunk groups of '${layer}' ${n === 1 ? 'was' : 'were'} read again.`,
    /** While this panel's request computes them. */
    summing: (layer, share) => `Computing each gene's mean and SD over all cells of '${layer}'${share ? `: ${share}` : ''}.`,
    /** While another plot's request is computing them for the same layer: this plot is drawn when that finishes. */
    waiting: (layer, share) => `Each gene's mean and SD over all cells of '${layer}' are already being computed for another plot${share ? ` (${share})` : ''}. `
        + 'This plot is drawn when that finishes.',
    /** The layer is being written to: the page asks again by itself (utils/store-retry.js). `statistic` is the statistic's label. */
    changing: (layer, statistic) => `'${layer}' is being written to. ${statistic} is drawn when writing has stopped.`,
    /** After the page has asked again for about a minute: Retry starts a new series. */
    stillChanging: (layer) => `'${layer}' is still being written to.`,
    /** Refresh dataset found the layer's kept statistics out of date. */
    refreshFound: (layer) => `'${layer}' has changed on disk.`,
    tags: Object.freeze({ changing: 'Dataset changing', updated: 'Data changed' })
});

/** "1 group", "28 groups", "1,204 levels". `noun` is a key of `word` that has a plural. */
function count(n, noun) {
    return `${n.toLocaleString('en-US')} ${n === 1 ? word[noun] : plural[noun]}`;
}

/**
 * The words of the per-cell export of a Cell Grouping (GRP-18): its entry and hint, the two column headers, the text of a
 * cell in no group, and the reasons it gives when it is disabled or cannot be done. panels/cell-grouping/cell-export.js
 * reads them as its `words`.
 */
const cellExport = Object.freeze({
    entry: 'Export cells',
    entryTitle: 'Download each cell and its group as CSV',
    cellName: 'Cell name',
    groupName: 'Group name',
    notInAnyGroup: capital(word.notInAnyGroup),
    tooManyCells: (limit) => `Exporting each cell works up to ${limit.toLocaleString('en-US')} cells.`,
    failed: 'The cells could not be exported: the groups could not be read'
});

/**
 * What a menu of source types and a column chooser's tab call a source a panel makes, beside the dataset's own obs,
 * obsm, obsp and layers (whose AnnData names stay). Never the provider's type id.
 */
/** What an aggregation is called; its symbols are utils/aggregation-symbols.js's, its names the method tables' labels. */
const aggregation = Object.freeze({
    label: 'Aggregation',
    sections: Object.freeze({ genes: 'Genes', cells: 'Cells', signatures: 'Gene signatures', tables: 'Gene tables', groupings: 'Cell groupings', cellTables: 'Cell tables' }),
    /** The `grouping` entry of a Count Plot's first select (0.8.2 UX 4.6): groupings and cell tables, each by title, then a new grouping. */
    groupingEntry: Object.freeze({
        entry: 'grouping',
        choose: 'Choose a grouping',
        newGrouping: `New ${word.grouping}\u2026`,
        closed: (title) => `${title} (closed)`,
        deleted: (title) => `${title} (deleted)`,
        /** What a plot says once, in its status line, after "New grouping…" made an empty Cell Grouping beside it (grouping-top-level T2). */
        made: `Made an empty Cell Grouping. Add a factor to it to see groups here.`,
        /** After an Undo that took the row back: the grouping was edited, so it is not closed. */
        stays: (title) => `The Cell Grouping '${title}' stays open.`,
        undo: 'Undo'
    })
});

/** An obsp row in a large plot (0.8.2): the strip's count of the cells that have a value, and the prompt before a cell is clicked. */
const obspRow = Object.freeze({
    colors: (have, total) => `${have} of ${total} cells have a value`,
    clickFirst: 'Click a cell first',
    clickFirstTitle: 'Large plots use the row of the cell you click',
    needsClick: (role) => `click a cell: its row of this matrix ${role === 'color' ? 'colors' : 'places the cells of'} the plot`
});

const sourceType = Object.freeze({ score: 'Gene score', groupStatTab: 'Cell groupings' });

/** Show as table (UX 7): a plot's CSV rows as an HTML table, in every plot that offers it (count plot, Cell-Gene Plot). */
const table = Object.freeze({
    show: 'Show as table',
    hide: 'Hide table',
    cut: (shown, all) => `Showing the first ${fmt(shown)} of ${fmt(all)} rows; Download CSV has them all.`
});

/**
 * The 3D view's refusal (UX 6b): one base sentence and a hint per panel, so each panel names what to reduce.
 * `tooMany(max, count, hint)` reads "3D draws at most 40,000 bars; this plot has 262,144. Use fewer bins."
 */
const view3d = Object.freeze({
    /** The words both panels' 3D views share (panels/plot-utilities/scene-host.js): the strip's tags, Reset camera and the export's sentence. */
    tag: '3D',
    offTag: '2D',
    resetCamera: 'Reset camera',
    svgOff: '3D exports as an image only.',
    /** Plot Options' 3D section (both panels): its heading and the four fields beside the labels'. */
    options: Object.freeze({
        section: '3D', footprint: 'Bar footprint (fraction of the cell)', lighting: 'Lighting', box: 'Axis box', zTitle: 'Height title',
        footprintInDots: 'In dots the footprint shows Size.'
    }),
    /** Plot Options ▸ Label side, justification, rotation, angle and padding (both panels; option-groups.js `labels3dFields`). */
    labels: Object.freeze({
        side: 'Label side',
        sides: Object.freeze({ auto: 'Auto', fixed: 'Fixed' }),
        justify: 'Label justification',
        justifies: Object.freeze({ auto: 'Auto', left: 'Left', right: 'Right', center: 'Center' }),
        rotation: 'Label rotation',
        rotations: Object.freeze({ horizontal: 'Horizontal', along: 'Along the axis', across: 'Across the axis', xvertical: 'X vertical, Y horizontal', angle: 'Angle' }),
        angle: 'Label angle (°, clockwise)',
        padding: 'Label padding (px)',
        sideHelp: 'Auto puts the names on the edges nearer you as the plot turns; Fixed keeps the edges they are on now.',
        help: 'Side Auto puts the names on the edges nearer you as the plot turns; Fixed keeps the edges they are on now. '
            + 'Justify Auto runs each name outward from the plot. Rotation Along the axis tilts the names with their edge as '
            + 'the plot turns. Padding is the gap between a name and its tick.'
    }),
    tooManyBase: (max, count) => `3D draws at most ${fmt(max)} bars; this plot has ${fmt(count)}.`,
    hint: Object.freeze({ bins: 'Use fewer bins.', matrix: 'Use fewer genes or groups.' }),
    tooMany: (max, count, hint = 'bins') => `${view3d.tooManyBase(max, count)} ${view3d.hint[hint] || view3d.hint.bins}`
});

/**
 * Why a Plot Options control is off (plot unification M3): the controls a plot cannot act on are shown disabled, with one of these
 * sentences, instead of doing nothing. A disabled control keeps its stored value.
 */
const plotOptionsWhy = Object.freeze({
    noAxes: 'This plot has no axes.',
    noLegend: 'This plot has no legend.',
    noStripLegend: 'There is no strip legend.',
    legendOff: 'Show legend is off.',
    noColorBar: 'The color bar is off.',
    noSizeLegend: 'The size legend is off.',
    notIn3d: 'Not drawn in 3D.',
    categoryTicks: 'Both axes are categories: one tick per level.'
});

/** The range boxes' words (ui/range-boxes.js): Min and Max boxes of one scale, auto with the value drawn, a reset. */
const range = Object.freeze({
    auto: 'auto',
    smallest: 'smallest',
    largest: 'largest',
    reset: '\u21BA',
    resetHelp: (what) => `Back to auto: ${what ? `${what.toLowerCase()} ` : ''}limits follow the drawn values`,
    problem: 'Enter a number, or leave it empty for automatic.',
    follows: (end, value) => `Follows the drawn values (${end} ${value}). Type a value to override it for this plot.`,
    followsNone: 'Follows the drawn values. Type a value to override it for this plot.',
    fixed: (value) => `Overrides the drawn values (set to ${value}). Clear to follow them.`
});

/**
 * The Cell Plot's and Gene Plot's own words (WP-5b): the 3D toggle reads "3D", as in the Cell-Gene and Cell Count Plots'
 * toolbars (operator, 2026-11-23); its title says what it does.
 */
const plotPanel = Object.freeze({
    view3d: '3D',
    view3dHelp: 'Show the plot in 3D: adds a Z row',
    view3dOnHelp: 'The plot is in 3D; click to go back to 2D'
});

/**
 * What each aggregation means, wherever it is offered (aggregation-hover-082.md section 2): one entry per family and id,
 * `{short, formula, notes}`. `short` and `notes` may be functions of the context `{cells, t, clip}` (`cells`: "the group's
 * cells", "the table's cells" or "the bar's cells"; `t`: Expressed above; `clip`: a z-score's clip). `x` is a value of the
 * layer, "finite" means a number (NaN and infinity are missing values), and a value counts as expressed only when it is
 * strictly above `t`. utils/definitions.js reads this block and is the only reader.
 */
/** Whether a context speaks of a Cell Table's cells: its definitions say "the table" and never "the group". */
const ofTable = (c) => !!c && typeof c.cells === 'string' && c.cells.startsWith('the table');
const definitions = Object.freeze({
    group: Object.freeze({
        mean: Object.freeze({
            short: (c) => `Average value over ${c.cells}, zeros included.`,
            formula: 'sum(x) / n',
            notes: (c) => `n: ${c.cells} with a value. Unit: layer units. On a counts layer it follows sequencing depth.`
        }),
        zscore_mean: Object.freeze({
            short: (c) => `Average of the gene's z-scores over ${c.cells}: how far they sit from the average cell, in SDs.`,
            formula: (c) => `mean over ${ofTable(c) ? 'the table\'s cells' : 'the group'} of clip((x − μ) / σ, ±10)`,
            notes: (c) => `μ and σ: the gene's mean and SD over all cells of the dataset, zeros included, not only the cells ${ofTable(c) ? 'shown' : 'shown or grouped'} (σ: population SD). A gene with the same value in every cell has no z-score. Unit: SD. The same number as a one-gene signature's z-score mean.`
        }),
        mean_vs_rest: Object.freeze({
            short: (c) => `The mean over ${c.cells} minus the mean over all other ${ofTable(c) ? 'cells shown' : 'grouped cells'} (the rest).`,
            formula: (c) => (ofTable(c) ? 'sum_T(x) / n_T - sum_R(x) / n_R' : 'sum_G(x) / n_G - sum_R(x) / n_R'),
            notes: (c) => `R: every other cell ${ofTable(c) ? 'shown' : 'that is shown and in a group, whatever group'}. No value when either side has no cell with a value. Unit: layer units; on a log-transformed layer this is a log fold change in that layer's own log base. It answers "what marks ${ofTable(c) ? 'these cells' : 'this group'}", not a contrast between two named ${ofTable(c) ? 'sets' : 'groups'}.`
        }),
        fraction_of_cells: Object.freeze({
            short: (c) => `Share of ${c.cells} in which the gene is above Expressed above.`,
            formula: 'count(x > t) / n',
            notes: () => '0 to 1. Strictly above: with t = 0, any positive value. Not offered on a layer with negative values.'
        }),
        mean_expressing: Object.freeze({
            short: (c) => `Average over only those of ${c.cells} in which the gene is above Expressed above.`,
            formula: 'sum(x where x > t) / count(x > t)',
            notes: () => 'Drawn as 0, marked "no expressing cells", when no cell is above t. Unit: layer units.'
        }),
        sum: Object.freeze({
            short: (c) => `Total over ${c.cells} (pseudobulk).`,
            formula: 'sum(x)',
            notes: () => 'Grows with the number of cells. Unit: layer units; on a log layer it is a sum of log values, not a total of counts.'
        }),
        sd: Object.freeze({
            short: (c) => `Spread of the values over ${c.cells}.`,
            formula: '√(sum(x²) / n − mean²)',
            notes: (c) => `Population SD (divides by n, not n - 1). 0 for a ${ofTable(c) ? 'table' : 'group'} with one cell or one value. Unit: layer units.`
        }),
        count: Object.freeze({
            short: (c) => `Number of ${c.cells}.`,
            formula: 'n_cells',
            notes: (c) => `Reads no layer and no gene; every shown cell of the ${ofTable(c) ? 'table' : 'group'} counts, also one without a value.`
        })
    }),
    score: Object.freeze({
        zscore_mean: Object.freeze({
            short: () => 'Each gene scaled to mean 0 and SD 1 over all cells of the dataset, then averaged over the genes, so every gene counts equally.',
            formula: 'mean over genes of clip((x − μ_g) / σ_g, ±clip)',
            notes: (c) => `μ_g, σ_g: over all cells of the dataset, zeros included. Clip: the signature's (${c.clip === null || c.clip === undefined ? 10 : c.clip} by default). A gene with no spread is left out. Down genes enter with the opposite sign. Unit: SD.`
        }),
        mean: Object.freeze({
            short: () => 'Average of the genes\' values in the cell.',
            formula: 'sum over genes of x / n_genes',
            notes: () => 'Highly expressed genes dominate. With down genes: up minus down. Unit: layer units.'
        }),
        sum: Object.freeze({
            short: () => 'Total of the genes\' values in the cell.',
            formula: 'sum over genes of x',
            notes: () => 'Grows with the number of genes. Not offered with down genes. Unit: layer units.'
        }),
        control_adjusted: Object.freeze({
            short: () => 'Mean of the genes minus the mean of control genes that are expressed in a similar share of cells.',
            formula: 'mean(x of the set) - mean(x of the controls)',
            notes: () => 'Controls: genes outside the set, drawn at random (the signature\'s seed) from the same bins of genes ranked by the share of cells that express them: `controls` genes per bin, `bins` bins. As scanpy\'s score_genes (Tirosh et al. 2016). Unit: layer units.'
        }),
        fraction_of_genes: Object.freeze({
            short: () => 'Share of the set\'s genes that are above Expressed above in the cell.',
            formula: 'count over genes (x > t) / n_genes',
            notes: () => '0 to 1; strictly above. Not offered with down genes.'
        }),
        fraction_of_total: Object.freeze({
            short: () => 'The genes\' share of the cell\'s total over all genes, in percent.',
            formula: '100 × sum over the set of x / sum over all genes of x',
            notes: () => 'As percent mitochondrial is reported. Meant for counts or linear normalized values; on a log layer it is flagged. Reads the whole layer once. Unit: %.'
        })
    }),
    count: Object.freeze({
        none: Object.freeze({ short: () => 'One color for every bar.', formula: 'constant', notes: () => 'The bars carry no second quantity.' }),
        count: Object.freeze({
            short: () => 'Cells in the bar.',
            formula: 'n_cells',
            notes: () => 'The cells shown that fall in the bar (or rectangle, or region).'
        }),
        stat: Object.freeze({
            short: () => 'A statistic of the source below, over the cells of the bar.',
            formula: 'statistic(x over the bar\'s cells)',
            notes: () => 'Choose the statistic (mean, fraction of cells, sum and the others) in the menu under the source; each is defined there.'
        }),
        'share:all': Object.freeze({
            short: () => 'The bar\'s cells as a fraction of all cells counted in the plot.',
            formula: 'n_bar / n_counted',
            notes: () => '0 to 1. The denominator is the cells that fall in a bar of this plot: a cell with no value on one of its inputs is in none.'
        }),
        'share:x': Object.freeze({
            short: () => 'The bar\'s cells as a fraction of the cells at its X.',
            formula: 'n_bar / n_at_this_X',
            notes: () => 'The segments of one X sum to 1.'
        }),
        'share:split': Object.freeze({
            short: () => 'The bar\'s cells as a fraction of the cells of its color.',
            formula: 'n_bar / n_of_this_color',
            notes: () => 'One color\'s bars sum to 1 across X.'
        }),
        'share:row': Object.freeze({
            short: () => 'The rectangle\'s cells as a fraction of the cells of its row.',
            formula: 'n / n_row',
            notes: () => 'Heatmap. A row sums to 1.'
        }),
        'share:column': Object.freeze({
            short: () => 'The rectangle\'s cells as a fraction of the cells of its column.',
            formula: 'n / n_column',
            notes: () => 'Heatmap. A column sums to 1.'
        }),
        'share:total': Object.freeze({
            short: () => 'The rectangle\'s cells as a fraction of all cells counted in the plot.',
            formula: 'n / n_counted',
            notes: () => 'Heatmap. All rectangles sum to 1.'
        }),
        fraction_of_total: Object.freeze({
            short: () => 'The bar\'s share of the source\'s total over all cells this plot counts, in percent.',
            formula: '100 × sum_bar(x) / sum_counted(x)',
            notes: () => 'Unit: %. The total is over every cell the plot counts, also those in no bar (no value on a binned input), so the bars can sum to under 100. No value when that total is 0.'
        }),
        zscore: Object.freeze({
            short: () => 'The bar\'s mean, as a z-score against all cells this plot counts.',
            formula: '(mean_bar - mean_counted) / SD_counted',
            notes: () => 'Reference: the cells this plot counts, not the dataset. This is why it is not Z-score mean, which scales each cell before averaging and uses all cells of the dataset. 0 when the counted cells are constant. Population SD. Cells in no bar (no value on a binned input) are in the reference.'
        }),
        top_level: Object.freeze({
            short: () => 'The commonest level of the chosen column among the rectangle\'s cells.',
            formula: 'argmax over levels of n_level',
            notes: () => 'Ties: the first level in the order the plot lists them.'
        })
    }),
    scale: Object.freeze({
        none: Object.freeze({ short: () => 'The statistic as computed.', formula: 'v', notes: () => 'No scaling.' }),
        var: Object.freeze({
            short: () => 'Each gene stretched to run from 0 (its lowest group) to 1 (its highest).',
            formula: '(v - min_g) / (max_g - min_g), per gene over the groups drawn',
            notes: () => 'A gene with the same value in every group is 0. Compares groups within a gene; hides differences between genes.'
        }),
        group: Object.freeze({
            short: () => 'Each group stretched to run from 0 to 1 over the genes drawn.',
            formula: '(v - min) / (max - min), per group over the genes',
            notes: () => 'A group with the same value for every gene is 0. Compares genes within a group.'
        }),
        z_groups: Object.freeze({
            short: () => 'Each gene\'s values as z-scores across the groups drawn; every group counts once.',
            formula: '(v - mean over groups) / SD over groups',
            notes: () => 'Population SD of the group values. Changes when the groups drawn change. Not clipped. A gene with the same value in every group is 0.'
        }),
        z_pooled: Object.freeze({
            short: () => 'Each gene\'s values as z-scores against all grouped cells; a large group weighs more.',
            formula: '(v − μ_cells) / σ_cells',
            notes: () => 'μ, σ: the gene\'s mean and SD over every cell that is in a drawn group (population SD). Not clipped. 0 when that SD is 0.'
        })
    }),
    rowStep: Object.freeze({
        mean: Object.freeze({ short: () => 'The mean of the genes\' means.', formula: 'mean over genes of (sum(x) / n)', notes: () => 'One value per group: the set treated as one gene.' }),
        mean_vs_rest: Object.freeze({ short: () => 'The mean of the genes\' mean differences vs. the rest.', formula: 'mean over genes of (mean_G - mean_R)', notes: () => 'The same as the difference of the means.' }),
        zscore_mean: Object.freeze({ short: () => 'The z-score mean score of the set, averaged over the group\'s cells.', formula: 'mean over the group of the set\'s z-score mean', notes: () => 'Each cell is scored once, then averaged.' }),
        fraction_of_cells: Object.freeze({ short: () => 'The fraction of cells expressing at least one gene.', formula: 'count(any gene x > t) / n', notes: () => 'Cells in which at least one of the set\'s genes is above Expressed above.' }),
        mean_expressing: Object.freeze({ short: () => 'The mean of the genes\' means over their expressing cells.', formula: 'mean over genes of (sum(x where x > t) / count(x > t))', notes: () => 'Each gene over its own expressing cells.' }),
        sum: Object.freeze({ short: () => 'The sum of the genes\' sums.', formula: 'sum over genes of sum(x)', notes: () => 'Grows with the number of genes.' }),
        sd: Object.freeze({ short: () => 'The mean of the genes\' SDs.', formula: 'mean over genes of SD(x)', notes: () => 'Population SD of each gene over the group.' }),
        count: Object.freeze({ short: () => 'The group\'s size.', formula: 'n_cells', notes: () => 'No genes are read.' }),
        downMean: Object.freeze({ short: () => 'The signature\'s mean score (up minus down).', formula: 'mean over the up genes of x - mean over the down genes of x', notes: () => 'A set with down genes cannot be combined from its rows.' })
    }),
    sameAsColor: 'The bar\'s height is the number Color shows, scaling included.',
    binning: Object.freeze({
        equal_count: Object.freeze({
            short: () => 'Bins that each hold about the same number of cells.',
            formula: 'edges at the quantiles k / bins of the values',
            notes: () => 'Edges from chooses the cells the edges come from: all cells, or the cell subset, which moves them when the subset changes. Equal neighboring edges merge, so heavy ties give fewer bins than asked.'
        }),
        equal_width: Object.freeze({
            short: () => 'Bins that each span the same range of values.',
            formula: 'edges at min + k × (max − min) / bins',
            notes: () => 'Sparse where few cells have a value. Edges from chooses whose minimum and maximum are used; a stored range replaces either.'
        }),
        log: Object.freeze({
            short: () => 'Bins that each span the same ratio, for values over several orders of magnitude.',
            formula: 'edges at min * (max / min)^(k / bins)',
            notes: () => 'Only positive values are binned: zeros go to their own bin when Zero as its own bin is ticked, and zeros and negative values otherwise have no bin.'
        }),
        manual: Object.freeze({
            short: () => 'Bins between the thresholds you type.',
            formula: 'edges = your thresholds',
            notes: () => 'A bin includes its lower threshold. They do not move with the data or the subset.'
        }),
        categories: Object.freeze({
            short: () => 'One bin for each distinct value.',
            formula: 'one bin per value',
            notes: () => 'Only for a column that already holds a few distinct values.'
        })
    })
});

/**
 * The Values pop-over's words (0.8.2): the color-map strip, the level chips and the resolved map. `{map}`-style
 * strings are functions of what they name. US spelling.
 */
const values = Object.freeze({
    autoDiverging: 'Automatic for a diverging value.',
    levelColorsShown: (n, m) => `${n} of ${m} level colors shown.`,
    stripLabel: (map, reversed) => (reversed
        ? `${map}, reversed: low values left, high right.` : `${map}: low values left, high right.`),
    reverseNow: (direction) => `Reverse (now ${direction})`,
    colorRange: 'Color range'
});

/** The range slider's words (ui/range-slider.js, 0.8.2): thumb names, the automatic state, the redraw note. */
const rangeSlider = Object.freeze({
    colorMin: 'Color minimum',
    colorMax: 'Color maximum',
    sizeMin: 'Size minimum',
    sizeMax: 'Size maximum',
    heightMin: 'Height minimum',
    heightMax: 'Height maximum', colorCenter: 'Color center', referenceLine: 'Reference line', noLine: 'No line',
    automatic: 'automatic',
    automaticValue: (value) => `automatic, ${value}`,
    settle: 'Updates when you pause.',
    canceled: 'Change canceled.'
});

/** The map menu's words (ui/map-picker.js, 0.8.2). */
/**
 * The words of the categorical palettes (palette unification, design-next palette-unify-083 section 5): one block for every
 * menu and note. US spelling.
 */
const palette = Object.freeze({
    label: 'Palette',
    /** The palette picker's button: "Palette: Tol muted". */
    buttonName: (name) => `Palette: ${name}`,
    datasetColours: 'Dataset colors',
    groupingColours: 'Grouping colors',
    defaultColours: 'Default colors',
    /** The former default, under More palettes. */
    classic: 'Classic',
    binned: 'Default colors (Viridis)',
    safeHeading: 'Colorblind-safe',
    moreHeading: 'More palettes',
    /** The last group of a Cell or Gene Plot's menu: the color maps sampled into discrete colors (closed until opened). */
    mapsHeading: 'From a color map',
    /** The strip picker (design 10): the legend at the foot of the list, and the count column of a palette that has no length. */
    legend: 'Underlined colors are colorblind-checked.',
    any: 'any',
    /** The count column: "13 +" (the default goes on with generated colors), "20", "30" (+10 hidden: "+10"). */
    countText: (strip) => (strip.sampled ? 'any' : `${strip.count}${strip.plus ? ' +' : ''}`),
    moreText: (n) => `+${n}`,
    /** An option's accessible name: "Default colors, 13 colors, the first 10 colorblind-checked, then generated". */
    optionName: (name, strip) => {
        if (!strip || strip.unknown) return name;
        if (strip.sampled) return `${name}, any number of colors`;
        const parts = [name, `${strip.count} ${strip.count === 1 ? 'color' : 'colors'}`];
        if (strip.checked && strip.checked >= strip.count && !strip.plus) parts.push('colorblind-checked');
        else if (strip.checked) parts.push(`the first ${strip.checked} colorblind-checked`);
        if (strip.plus) parts.push('then generated');
        return parts.join(', ');
    },
    hue: 'Evenly spaced hues',
    names: Object.freeze({ 'tol-bright': 'Tol bright', 'tol-vibrant': 'Tol vibrant', 'tol-muted': 'Tol muted' }),
    stored: Object.freeze({
        few: (n, categories) => `The dataset stores ${n} colors for ${categories} categories, so the default colors are used.`,
        invalid: 'Some colors stored with the dataset are not valid, so the default colors are used.',
        tag: 'Default colors: see why',
        tooMany: 'Dataset colors are not used for more than 64 categories.'
    }),
    notes: Object.freeze({
        /** A palette with fewer colors than levels: the rest are generated. `things` is 'Groups' or 'Levels'. */
        generated: (name, k, things, n, safe) => {
            const one = n === k + 1;
            const who = one ? `${things.replace(/s$/, '')} ${n}` : `${things} ${k + 1} to ${n}`;
            const what = one ? 'takes a generated color' : 'take generated colors';
            const why = safe ? `, which ${one ? 'is' : 'are'} not colorblind-checked` : '';
            return `${name} has ${k} colors. ${who} ${what}${why}.`;
        },
        checked: (things, n) => (n === 11 ? `The first 10 colors are colorblind-checked. ${things.replace(/s$/, '')} 11 is not.` : `The first 10 colors are colorblind-checked. ${things} 11 to ${n} are not.`),
        past64: (things) => `More than 64 ${things}: colors repeat every 64.`,
        saved: (n) => `${n} ${n === 1 ? 'group keeps its saved color' : 'groups keep their saved colors'}.`,
        unknown: (id) => `Palette '${id}' is not in this version. The default colors are used.`
    })
});

const mapPicker = Object.freeze({
    label: 'Color map',
    sequential: 'Sequential',
    diverging: 'Diverging',
    other: 'Other',
    buttonName: (map, reversed) => (reversed ? `Color map: ${map}, reversed` : `Color map: ${map}`)
});

/**
 * The words of a group order (0.8.2, category-order-ux-082.md 6.1): the Order button of a Cell Grouping's group list, its
 * menu, the notes and the messages. US spelling. `state` is the button's `data-state`.
 */
const orderInList = Object.freeze({
    caret: '\u25BE',
    button: Object.freeze({
        default: 'Order', reverse: 'Order: reversed', size: 'Order: by cells', sizeReverse: 'Order: by cells, fewest first',
        name: 'Order: by name', nameReverse: 'Order: by name, Z to A',
        manual: (moved) => `Order: manual \u00B7 ${fmt(moved)} moved`
    }),
    buttonName: Object.freeze({
        default: 'Order of the groups: default', reverse: 'Order of the groups: default, reversed',
        size: 'Order of the groups: by cells, most first. Follows the cells shown.',
        sizeReverse: 'Order of the groups: by cells, fewest first. Follows the cells shown.',
        name: 'Order of the groups: by name', nameReverse: 'Order of the groups: by name, Z to A',
        manual: (moved, rule) => `Order of the groups: manual, ${fmt(moved)} ${moved === 1 ? 'group' : 'groups'} moved, the others ${rule}`
    }),
    menuTitle: 'Order of the groups',
    menu: Object.freeze({
        default: 'Default', defaultSub: 'by the factors', defaultSubReverse: 'by the factors, reversed',
        size: 'By cells', sizeSub: 'most first, follows the cells shown', sizeSubReverse: 'fewest first, follows the cells shown',
        name: 'By name', nameSub: 'A to Z, T2 before T10', nameSubReverse: 'Z to A',
        manual: 'Manual', manualSub: (moved, rule) => `${fmt(moved)} moved ${moved === 1 ? 'group' : 'groups'}, the others ${rule}`,
        manualKept: (n) => `${fmt(n)} moved ${n === 1 ? 'group' : 'groups'}, kept`,
        manualOff: 'Move or freeze a group to start a manual order.',
        manualHeld: (n) => (n === 1 ? '1 moved group is not in these groups' : `${fmt(n)} moved groups are not in these groups`),
        ruleWords: Object.freeze({ default: 'by the factors', reverse: 'by the factors, reversed', size: 'by cells', sizeReverse: 'by cells, fewest first',
            name: 'by name', nameReverse: 'by name, Z to A' }),
        reverse: 'Reverse', reverseTitle: 'Turn the order round',
        putBack: (n) => (n ? `Put moved groups back (${fmt(n)})` : 'Put moved groups back'),
        putBackTitle: 'Every moved group returns to its natural place. Names and colors stay.',
        putBackTitleRule: (n) => (n === 1 ? 'Remove the 1 saved place of the manual order.' : `Remove the ${fmt(n)} saved places of the manual order.`),
        putBackOff: 'No group is moved'
    }),
    note: Object.freeze({
        noReply: (all) => `A manual order of ${fmt(all)} ${all === 1 ? 'group' : 'groups'} is saved. It is not used here.`,
        noReplyList: (all) => `An order is saved for ${fmt(all)} ${all === 1 ? 'group' : 'groups'}. It is not used here.`,
        dropName: 'Drop the saved order', dropLabel: 'Drop'
    }),
    add: Object.freeze({
        button: 'Add group', buttonTitle: 'Add a group by its levels, also one that has no cells yet', title: 'Add group',
        levels: 'Levels', nameColor: 'Name and color', choose: 'Choose a level', other: 'Other value\u2026', typePlaceholder: 'Type a value',
        name: 'Name', color: 'Color', auto: 'Auto', autoTitle: 'The color the grouping would give it',
        removeSpace: 'Remove the space', showIt: 'Show it', cancel: 'Cancel',
        readText: (v) => `Read as the text "${v}".`,
        readSpace: (v, where) => `Read as the text "${v}", with a space at the ${where}.`,
        spaceWhere: Object.freeze({ start: 'start', end: 'end', both: 'start and at the end' }),
        readNumber: (n) => `Read as the number ${n}.`,
        notNumber: (factor) => `${factor} holds numbers. Enter a number.`,
        isLevel: (v, factor) => `"${v}" is a level of ${factor}.`,
        keptList: (factor) => `${factor} keeps a chosen list of levels, so a new value would fall into "${factor} other". Tick the level in the factor first.`,
        statusNone: 'Choose a level for each factor.',
        statusNew: 'New group, 0 cells. It shows as a zero bar until cells have these levels.',
        statusExists: (name, n) => `This group exists: ${name}, ${fmt(n)} cells.`,
        statusLimit: (n) => `A grouping holds up to ${fmt(n)} groups. Drop one first.`,
        undo: (name) => `add group ${name}`, said: (name) => `Added ${name}.`
    }),
    bulk: Object.freeze({
        button: 'All groups', buttonTitle: 'Actions on all groups',
        freezeAll: (n) => `Freeze all (${fmt(n)})`, freezeAllTitle: 'Save the name, color and position of every group, so the list stays as it is when the data changes',
        resetNames: (n) => `Reset group names (${fmt(n)})`, resetNamesTitle: 'Back to the generated names of the groups; their colors stay',
        resetColors: (n) => `Reset group colors (${fmt(n)})`, resetColorsTitle: 'Back to the default colors of the groups; palettes stay',
        turnOn: (n) => `Turn all groups on (${fmt(n)})`, turnOnTitle: 'Show every group that is off',
        resetOrder: 'Reset order', resetOrderSub: (f) => (f === 1 ? 'and 1 factor rule' : `and ${fmt(f)} factor rules`),
        resetOrderTitle: "Back to the data's order: clears the order of the groups and each factor's order rule",
        resetAll: 'Reset all',
        resetAllTitle: 'Every group follows the data again: clears saved names, colors, custom groups and order. Factors and their settings stay',
        dropEmpty: (n) => `Drop all empty groups (${fmt(n)})`, dropEmptyTitle: 'Remove every group with 0 cells that has something saved, and the settings that match no group',
        off: Object.freeze({ turnOn: 'No group is off', freeze: 'Every group is frozen already', freezeCap: (need, cap) => `Freeze all would save ${fmt(need)} places, and a grouping keeps ${fmt(cap)}. Drop the groups under Not in these groups first.`, names: 'No group has a saved name', colors: 'No group has a saved color',
            order: 'No order is saved', all: 'Nothing is saved for the groups', empty: 'No empty group has anything saved' }),
        askDrop: (n, m) => `Drop ${[n ? `${fmt(n)} empty ${n === 1 ? 'group' : 'groups'}` : '', m ? `${fmt(m)} ${m === 1 ? 'setting' : 'settings'} that match no group` : ''].filter(Boolean).join(' and ')}? Their names, colors and places go too.`,
        askDropStay: (u) => ` ${fmt(u)} ${u === 1 ? 'level' : 'levels'} of the data stay, with 0 cells.`,
        askReset: (n, e) => `Reset all ${fmt(n)} saved ${n === 1 ? 'group' : 'groups'} and the order? Every group follows the data again; ${fmt(e)} empty ${e === 1 ? 'group goes' : 'groups go'}.`,
        askFreeze: (n, kb) => `Freeze ${fmt(n)} groups with their names and colors? This adds about ${fmt(kb)} kB to a share link.`,
        askFreezeLimit: (n, max) => `${fmt(n)} groups can be frozen; a grouping holds up to ${fmt(max)} saved groups.`,
        goDrop: (n, m) => (n ? `Drop ${fmt(n)} ${n === 1 ? 'group' : 'groups'}` : `Drop ${fmt(m)} ${m === 1 ? 'setting' : 'settings'}`), goReset: 'Reset all', goFreeze: (n) => `Freeze ${fmt(n)} groups`, cancel: 'Cancel',
        said: Object.freeze({
            frozen: (n) => (n === 1 ? '1 group frozen.' : `${fmt(n)} groups frozen.`), names: (n) => `Names of ${fmt(n)} ${n === 1 ? 'group' : 'groups'} reset.`,
            colors: (n) => `Colors of ${fmt(n)} ${n === 1 ? 'group' : 'groups'} reset.`, order: 'Order reset.', all: 'All groups reset.',
            dropped: (n, m = 0) => (n ? (n === 1 ? '1 empty group dropped.' : `${fmt(n)} empty groups dropped.`) : (m === 1 ? '1 setting dropped.' : `${fmt(m)} settings dropped.`))
        }),
        undo: Object.freeze({ freezeAll: 'freeze all groups', names: 'reset group names', colors: 'reset group colors', order: 'reset order and factor rules',
            all: 'reset all groups', drop: 'drop empty groups' })
    }),
    off: Object.freeze({
        turnOff: 'Turn off', turnOn: 'Turn on',
        turnOffTitle: 'Leave this group out of every plot that uses the grouping. Its cells are not drawn or counted there and are not in the rest of other groups. Tables keep them, in no group.',
        turnOnTitle: 'Show this group in plots and lists again.',
        collectedTitle: 'The collected small group is controlled in Settings, Small groups.',
        offIn: (by) => `Off in ${by.map((t) => `'${t}'`).join(', ')}. Turn it on there.`,
        levelsHeading: (title) => `Turned off in '${title}'`, openGrouping: 'Open grouping',
        shownHeader: 'Shown', shownYes: 'yes', shownNo: 'no',
        hoverOff: (name) => `${name} (turned off)`,
        tag: 'Group off', groupOffText: (name, grouping) => `'${name}' is turned off in '${grouping}'.`,
        mark: 'off', foot: (n) => `${fmt(n)} off`,
        eye: Object.freeze({
            label: (name) => `Show ${name} in plots`,
            titleOn: (name) => `Turn off ${name}: leave it out of every plot that uses the grouping (E). Alt+click shows only this group.`,
            titleOff: (name) => `Turn on ${name} (E). Alt+click shows only this group.`
        }),
        // Show only this group (Alt+click on the eye, Shift+E, the row menu); on the one group that is on, the same actions show all groups
        only: Object.freeze({ item: 'Show only this group', itemAll: 'Show all groups',
            title: 'Turn every other group off, so the plots that use the grouping draw this one alone. A group that appears later starts off.',
            titleAll: 'Turn every group on again.' }),
        // the list stored for the switches changed its mode: where a group that appears later starts, said at the click and in the status
        newOff: 'new groups start off',
        rowTitle: (name, cells, at, n) => `${name}: off, ${fmt(cells)} ${cells === 1 ? 'cell' : 'cells'} left out of plots, counts and every rest; position ${fmt(at)} of ${fmt(n)}`,
        status: (n, cells) => `${n === 1 ? '1 group' : `${fmt(n)} groups`} off (${fmt(cells)} cells)`, allOff: 'Every group is off.',
        said: Object.freeze({
            off: (name, cells) => `Turned off ${name}. Its ${fmt(cells)} cells are left out of plots, counts and every rest.`, on: (name) => `Turned on ${name}.`,
            offEmpty: (name) => `Turned off ${name}. It has no cells now and stays off when it has cells again.`,
            onStill: (name, by) => `Turned on ${name} here. It is still off in ${by.map((t) => `'${t}'`).join(', ')}. Turn it on there.`,
            all: (n) => (n === 1 ? '1 group turned on.' : `${fmt(n)} groups turned on.`),
            only: (name, n) => `Showing only ${name}. ${n === 1 ? 'The other group is' : `The other ${fmt(n)} groups are`} off, and a new group starts off.`,
            onlyStill: (name, by) => `Showing only ${name} here. It is still off in ${by.map((t) => `'${t}'`).join(', ')}. Turn it on there.`,
            onlyCollected: ' The collected small group stays (Settings, Small groups).',
            flipOnly: ' More groups are off than on now, so a new group starts off.',
            flipExcept: ' More groups are on than off now, so a new group starts on.',
            factorsCleared: 'The groups were set to show only some. The factors changed, so every group is on again.',
            lost: (n) => (n === 1 ? ' 1 group that is not in the list now lost its switch.' : ` ${fmt(n)} groups that are not in the list now lost their switch.`)
        }),
        undo: Object.freeze({ off: (name) => `turn off group ${name}`, on: (name) => `turn on group ${name}`, all: 'turn all groups on', only: (name) => `show only group ${name}` })
    }),
    freeze: Object.freeze({
        item: 'Freeze', itemTitle: "Save this group's name, color and position, so it stays when the data changes", done: 'Its name, color and position are saved already.', reset: 'Reset', drop: 'Drop',
        said: (name) => `Frozen: ${name}. It keeps its name, color, position and status.`, undo: (name) => `freeze group ${name}`,
        resetSaid: (name) => `Reset ${name}.`, dropSaid: (name) => `Dropped ${name}.`
    }),
    say: Object.freeze({
        size: 'Order: by cells, most first.', name: 'Order: by name.', reversed: 'Order reversed.', default: 'Order: default.',
        moved: (name, at, n) => `${name} moved to position ${fmt(at)} of ${fmt(n)}.`,
        movedManual: (name, at, n, was) => `${name} moved to position ${fmt(at)} of ${fmt(n)}. The order is now manual (it was ${was}).`,
        was: Object.freeze({ default: 'the default order', reverse: 'reversed', size: 'by cells', name: 'by name' }),
        clearSearch: 'Clear the search to move one place.',
        listSize: (n, kb) => `A manual order of ${fmt(n)} groups adds about ${fmt(kb)} kB to a share link.`,
        kept: (n) => `The manual order of ${fmt(n)} ${n === 1 ? 'group is' : 'groups is'} kept; choose Manual to use it again.`,
        manualAgain: (n) => `Order is manual again: ${fmt(n)} moved ${n === 1 ? 'group' : 'groups'}.`,
        manualNow: (was) => `The order is manual now (it was ${was}).`,
        droppedPlaces: (n) => (n === 1 ? '1 place of the earlier manual order was dropped.' : `${fmt(n)} places of the earlier manual order were dropped.`),
        // a move at the places cap (the grouping keeps `limits.groups` places and all are in use): refused, with the way out
        moveCap: (name, cap, held) => `${name} was not moved: the grouping keeps ${fmt(cap)} places, and all are in use.${capWay(held)}`,
        freezeOneCap: (name, cap, held) => `${name} was not frozen: the grouping keeps ${fmt(cap)} places, and all are in use.${capWay(held)}`,
        pushCap: (cap, held) => `The order was not taken over: it needs more than the ${fmt(cap)} places a grouping keeps.${capWay(held)}`,
        putBack: (n) => (n === 1 ? '1 moved group put back.' : `${fmt(n)} moved groups put back.`),
        reset: 'Order reset.', dropped: 'Saved order dropped.'
    }),
    row: Object.freeze({
        grip: 'Drag to move', gripSearch: 'Clear the search to drag', small: 'Small groups are always last',
        more: (name) => `More for ${name}`,
        up: 'Move up', down: 'Move down', top: 'Move to top', bottom: 'Move to bottom', position: 'Move to position\u2026',
        rename: 'Rename', color: 'Set color',
        keys: Object.freeze({ up: 'Alt+\u2191', down: 'Alt+\u2193', top: 'Alt+Home', bottom: 'Alt+End', rename: 'F2', color: 'Enter', off: 'E', only: 'Shift+E' }),
        positionLabel: (name, n) => `Position of ${name}, 1 to ${fmt(n)}`,
        positionPrefix: 'Position', positionOf: (n) => `of ${fmt(n)}`, positionSave: 'Save the position', positionHint: 'Enter moves, Escape cancels.',
        titleCells: (name, cells, share, at, n) => `${name}: ${fmt(cells)} cells, ${share}; position ${fmt(at)} of ${fmt(n)}`,
        titleEmpty: (name, at, n) => `${name}: 0 cells; position ${fmt(at)} of ${fmt(n)}`,
        custom: (what) => ` Custom: ${what}.`,
        place: Object.freeze({ first: 'first', last: 'last', after: (name) => `after '${name}'`, missing: (name) => `after '${name}', which is not in this data` }),
        saved: Object.freeze({ name: 'name', colour: 'color', off: 'off', added: 'added', position: 'position', 'level-name': 'level name', 'level-colour': 'level color' }),
        markCustom: 'custom',
        missingTitle: 'Not in these groups',
        missingTip: 'Names, colors and places saved for groups that are not in this list now. They apply again when the group is back.',
        missingRegion: 'Saved for groups not in this list',
        dropSavedLabel: (name) => `Drop what is saved for ${name}`,
        moreMissing: (n) => `and ${fmt(n)} more`,
        dropAll: 'Drop all', dropAllTitle: 'Same as All groups, Drop all empty groups',
        dropAllLabel: (n) => `Drop all ${fmt(n)} ${n === 1 ? 'group' : 'groups'} not in these groups`,
        dropLabel: 'Drop', resetLabel: 'Reset', dropTitle: 'Remove this group and what is saved for it',
        resetTitle: 'Back to the generated name and the default color',
        footCustom: (n) => `${fmt(n)} custom`, footEmpty: (n) => `${fmt(n)} with 0 cells`,
        crossFoot: "The cross-table follows each factor's order."
    }),
    undo: Object.freeze({
        move: (name) => `move group ${name}`, size: 'order by cells', name: 'order by name', reverse: 'reverse order', default: 'default order', reset: 'reset order',
        drop: 'drop saved order', manual: 'use the manual order', putBack: 'put moved groups back'
    })
});

/**
 * A factor's order and the switch to a grouping of its own (UX 3, 6.2): the Order field of the factor editor, the card's
 * summary words, the one-factor and leftover-rule notes, Edit names and order…, Open grouping. US spelling.
 */
const factorOrder = Object.freeze({
    label: 'Order',
    options: Object.freeze({ default: 'Default', size: 'By cells', name: 'By name' }),
    reverse: 'Reverse',
    help: Object.freeze({
        default: 'The dataset\'s order.',
        defaultKept: 'The order of the kept levels.',
        defaultGrouping: (title) => `The order of the grouping ${title}.`,
        defaultReversed: 'The dataset\'s order, reversed.',
        size: 'Most cells first. Follows the cells shown.',
        sizeReversed: 'Fewest cells first. Follows the cells shown.',
        name: 'A to Z, T2 before T10.',
        nameReversed: 'Z to A, T10 before T2.'
    }),
    summary: Object.freeze({ size: 'by cells', name: 'by name', reverse: 'reversed', sizeReversed: 'by cells, reversed', nameReversed: 'by name, reversed' }),
    link: 'Edit names and order…',
    linkHelp: (factor) => `For an order of your own: makes ${factor} a grouping of its own, beside this one. Names and colors carry over.`,
    linkRefused: 'Groupings nest at most 4 deep, and this one is at the limit.',
    oneFactor: 'With one factor, the groups are its levels. Order them in the group list (Order ▾, or drag).',
    leftover: (rule) => `Order: ${rule}.`,
    leftoverReset: 'Reset',
    leftoverResetHelp: 'Back to the default order of this factor',
    openGrouping: 'Open grouping',
    openGroupingHelp: (title) => `Open ${title} and go to its groups`,
    switched: (factor, title) => `${factor} is now the grouping "${title}", beside this one. Its names, colors and order are edited there.`,
    undo: Object.freeze({
        size: 'order levels by cells',
        name: 'order levels by name',
        reverse: 'reverse level order',
        default: 'default level order',
        use: (title, factor) => `use grouping ${title} for ${factor}`
    })
});


/**
 * The order of the groups as the plots say it (category-order UX 4.2, 4.3, 6.3): the Names and order section of a Count Plot input
 * and the Order of the groups section of a Cell-Gene Plot, the strip tag, the titles of Sort by height. US spelling.
 */
const orderInPlots = Object.freeze({
    sectionCount: 'Names and order',
    sectionGene: 'Order of the groups',
    thisPlot: 'This plot',
    follows: (title) => `follows ${title}`,
    plotValue: Object.freeze({ height: 'sorted by height', heightReversed: 'sorted by height, reversed', reversed: 'reversed',
        clustered: 'clustered', clusteredWithin: (factor) => `clustered within ${factor}`, size: 'sorted by size' }),
    groupingValue: Object.freeze({ default: 'default order', reversed: 'reversed', size: 'by cells', sizeFewest: 'by cells, fewest first',
        name: 'by name', nameReversed: 'by name, Z to A', manual: (moved) => `manual order \u00B7 ${Number(moved).toLocaleString('en-US')} moved` }),
    plotWins: "This plot's sort wins here. Other panels show the grouping's order.",
    clusterWins: "This plot's clustering wins here. Other panels show the grouping's order.",
    edit: 'Edit names and order\u2026',
    openGrouping: (title) => `Opens the grouping "${title}".`,
    tableInput: 'To rename or reorder these, add the table as a factor of a Cell Grouping.',
    columnHelp: "A column's levels keep the dataset's names and order. To rename or reorder them, use a Cell Grouping.",
    makes: (title, row) => `Makes the grouping "${title}" beside this plot and uses it for ${row}. The plot looks the same.`,
    switched: (row, title) => `${row} now uses the grouping "${title}".`,
    switchStep: (title, row) => `use grouping ${title} for ${row}`,
    untickEmpty: 'Untick empty groups',
    untickEmptyTitle: 'Untick the groups with 0 cells',
    untickEmptyStep: 'untick empty groups',
    searchLevels: 'Search levels',
    showing: (shown, total) => `Showing ${Number(shown).toLocaleString('en-US')} of ${Number(total).toLocaleString('en-US')}. Search to find a level.`,
    /** The Cell-Gene Plot's tag (UX 4.3): what orders the groups there. */
    tagGene: Object.freeze({ clustered: 'Order: clustered', clusteredWithin: (factor) => `Order: clustered within ${factor}`, size: 'Order: by size',
        grouping: (title) => `Order: ${title}` }),
    /** "Use this order in the grouping" (step 2, UX 4.3, 6.3): the button, its two helps, and the three messages. */
    push: Object.freeze({
        button: 'Use this order in the grouping',
        help: (title, replaces) => `Saves the order shown now as the manual order of ${title}.${replaces ? ` It replaces "${replaces}" and does not follow later changes of this plot.` : ' It does not follow later changes of this plot.'}`,
        same: "This plot already shows the grouping's order.",
        strip: (title) => `${title} now uses this order.`,
        grouping: (plotTitle, moved) => (moved ? `Order of '${plotTitle}' used: ${Number(moved).toLocaleString('en-US')} ${moved === 1 ? 'group' : 'groups'} moved.`
            : `Order of '${plotTitle}' used: it is the default order of the groups.`),
        undo: (title) => `use the order of ${title}`
    }),
    tag: Object.freeze({ height: 'Order: by height', heightReversed: 'Order: by height, reversed', grouping: (title) => `Order: ${title}`,
        groupingReversed: (title) => `Order: ${title}, reversed` }),
    sortTitle: Object.freeze({
        off: (title) => `Sort the bars by height in this plot. Now they follow the order of ${title}.`,
        on: (title) => `Bars are sorted by height in this plot. The order of ${title} breaks ties.`
    })
});


const order = Object.freeze({ ...orderInList, ...orderInPlots });

/** What the status bar says of the legend entries a Cell Plot hides (utils/hidden-levels.js, plot-utilities/legend-levels.js). */
const legendHide = Object.freeze({
    notDrawn: (title) => `cells of hidden legend entries of Color${title ? ` ('${title}')` : ''} are not drawn`
});
export const VOCABULARY = Object.freeze({ legendHide, plotOptionsWhy, values, rangeSlider, palette, mapPicker, aggregation, definitions, plotPanel, range, view3d, word, plural, never, phrase, count, cellGene, countPlot, countSets, cellExport, progress, reasons, reference, gateRefusal, table, sourceType, valuesMenu, order, factorOrder, obspRow });
