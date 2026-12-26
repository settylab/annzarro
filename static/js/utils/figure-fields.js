/**
 * The settings an exported figure's recipe may hold, key by key, by panel type (utils/recipe-view.js). A setting that
 * is added to a panel is left out of figures until it is put on its list; `annzarro export --from` then draws with
 * its default.
 */

const words = (text) => Object.freeze(text.trim().split(/\s+/));

/** A plot's look, as Plot options set it. */
const LOOK = `fontFamily fontSize textColor bgColor showBackdrop backdropColor showGrid gridColor gridLineWidth
    showAxisLines axisColor axisLineWidth showZeroLines zeroLineColor zeroLineWidth showAxisTitles showAxisLabels
    showTickMarks tickCount showSpikes flipY flipX flipZ showScaleBar scaleBarSize scaleBarUnit scaleBarCorner drawMode
    notInTableScale notInTableOpacity notInTableColor focusedScale focusedOpacity focusedEdgeWidth focusedColor
    focusedNoFill focusedEdgeColor showLegend legendPosition showLegendTitle legendTitleSize legendTitleAlign
    legendTitleGap legendDotSize legendColumns legendColumnGap legendMax colorbarPosition colorbarLength colorbarTicks
    margins marginsUnlinked exportWidth exportHeight scaleExport exportTransparent`;

const PLOT = `id title x y z color xaxisTitle yaxisTitle zaxisTitle pointSize pointOpacity autoPointSize autoPointOpacity
    colorScale categoryPalette colorMin colorMax colorRangeUnits colorReversed lockColorRange colorLockedLimits
    centeringActive hideNaN hideOutliers sortByColor tableFilter removeNonTableEntries
    hideNonSubset equalAspect styleDefault tickDensity bare viewport2D viewport3D ${LOOK}`;

const TABLE = 'id title columns searchBuilderEnabled searchBuilderConfig searchText searchRegex searchSmart searchCaseInsensitive methods scoreOptions tableFilter';

// two stored names, spelled as they are stored
const STORED = ['signedColourDefault', 'colourModel'];
const plot = (more) => Object.freeze([...words(`${PLOT} ${more}`), ...STORED]);

// export-unused-ok: the Node test holds every look setting against it
export const PLOT_KEYS = plot('subsettedCells subsettedGenes highlightFocusedCell highlightFocusedGene');

export const PANEL_KEYS = Object.freeze({
    'cell-plot': plot('subsettedCells highlightFocusedCell'),
    'gene-plot': plot('subsettedGenes highlightFocusedGene'),
    'cell-table': words(TABLE),
    'gene-table': words(TABLE),
    'gene-set': words('id title tableFilter idColumn idType sections sectionOrder links autoUpdate'),
    'gene-signature': words('id title genes down directions down_weight method methods input clip seed bins controls detect_above version'),
    'cell-grouping': words('id title version partitionings separator small detect_above clip colors groupOverrides visible order'),
    'cell-gene': words(`id title version mode cellAxis sections color size scale swap colorScale reverse limits center
        printValues printMedians valueScale valueRef valueRefOff dotMin dotMax dotSizes sortGroups cluster boxes cells view
        height heightLimits look titles box legend outline dotOpacity dotScale dotSmallest gap sectionTitles labels labels3d
        view3d totals colorStrips legendDotMin camera styleDefault fontModel viewport2D`),
    'cell-count': words(`id title version mode x y split arrangement sets value measure height view color binSpacing labels
        reverse sort sortReverse setOrder horizontal log ring rings names fade adjust scale layers style vennLabels vennNames
        vennArea top minSize look titles pointSize pointOpacity pointFade hole sliceMin slicesMax labels3d view3d camera
        viewport2D`)
});

/** Kept in links and sets, never in a figure: hovering and pointer use, and what a panel remembers of other choices. */
// export-unused-ok: the Node test holds every look setting against it
export const LEFT_OUT = words('hoverInfo hoverOff showHoverInfo enableZoom enablePan colorsPast');

/** A plot's x, y, z and color name their data with these and no other (`history`, the earlier choices, is not one). */
export const SOURCE_KEYS = words('type key column locked log logFloor layer stat groupWas follow label labelFull');
