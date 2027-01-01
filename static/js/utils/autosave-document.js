/**
 * The document the autosave stores for a window (session-manager.js saveToLocalStorage): the panels'
 * configurations, the focus, the view, and which page and window wrote it.
 */

let _beyond = () => null;
/** `fn` gives a short digest of the address that the view on screen goes beyond (a change it does not hold yet), else null: a reload of that address opens the autosave's view (app/view-history.js). */
export function setBeyond(fn) { _beyond = fn; }
/** Whether the view on screen holds a change that the address does not. */
export const goesBeyond = () => !!_beyond();

/**
 * @param {Object} p
 * @param {Array} p.panels - PanelManager's panels (getId, getType, getConfig, getTitle)
 * @param {Function} p.serialize - the config of a panel in its stored form (utils/deeplink.js serializableConfig)
 * @returns {Object}
 */
export function autosaveDocument({ panels, name, page, wid, dataset, datasetName, constants, view, serialize }) {
    const panelConfigs = {};
    panels.forEach((panel) => {
        const id = panel.getId();
        if (!id) { console.warn('Panel missing ID, skipping in autosave'); return; }
        const type = panel.getType();
        if (!type) { console.warn(`Panel ${id} missing type, skipping in autosave`); return; }
        try {
            const title = panel.getTitle() || `${type.charAt(0).toUpperCase() + type.slice(1)}`;
            panelConfigs[id] = { id, type, title, config: serialize(panel.getConfig() || {}), isSelectionTile: false };
        } catch (err) {
            console.error(`Error in autosave for panel ${id}:`, err);
        }
    });
    // the page that wrote it (the next page lists it as a last session) and its window (a slot swept while its tab was discarded is found again)
    return { name, timestamp: new Date().toISOString(), isAutosave: true, page, wid, dataset, datasetName, constants, panelConfigs, view, beyond: _beyond() };
}
