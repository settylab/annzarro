/**
 * The saved view a figure's recipe carries (main.js _figureRecipe): the view as a panel set, made the same from every window.
 *   - the automatic point size and opacity are what a figure is DRAWN with, not what a tile resolved for its window: the exported
 *     panel carries the values of this export (`shown`, from its settings the export derived), the other panels stay "automatic"
 *     with no resolved number;
 *   - the panes' pixel sizes are the window's; their percentages are the view.
 * The view is changed (captureView makes a new one for each call).
 */

/**
 * @param {{layout?: {panelConfigs?: Object, hierarchy?: Array}}} view
 * @param {?string} mine - the exported panel's id
 * @param {?{pointSize?: number, pointOpacity?: number}} shown - what the export's figure was drawn with
 * @returns {Object} the same view
 */
export function recipeView(view, mine, shown) {
    const layout = view && view.layout;
    if (!layout) return view;
    for (const [id, cfg] of Object.entries(layout.panelConfigs || {})) {
        if (!cfg || typeof cfg !== 'object') continue;
        const own = id === mine ? shown : null;
        if (cfg.autoPointSize) { if (own && own.pointSize !== undefined) cfg.pointSize = own.pointSize; else delete cfg.pointSize; }
        if (cfg.autoPointOpacity) { if (own && own.pointOpacity !== undefined) cfg.pointOpacity = own.pointOpacity; else delete cfg.pointOpacity; }
    }
    const unsized = (nodes) => {
        for (const node of nodes || []) {
            if (node && typeof node === 'object') { delete node.width; delete node.height; unsized(node.children); }
        }
    };
    unsized(layout.hierarchy);
    return view;
}
