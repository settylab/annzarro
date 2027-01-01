/**
 * Showing the view a history entry holds (Back, Forward, Undo, Redo): the part of the view history that touches
 * the screen. Another dataset or other cells open the entry as a link does; another arrangement rebuilds the layout;
 * the same arrangement rebuilds just the panels whose settings changed (utils/url-history.js diffViews).
 * The state (which entry, which step is under way) stays in app/view-history.js; what lives in main.js reaches this
 * module through `host`.
 */
import { PanelManager } from '../panel-manager.js';
import { DataManager } from '../data-manager.js';
import { SessionManager } from '../session-manager.js';
import { DatasetState } from '../utils/dataset-state.js';
import * as LayoutMotion from '../utils/layout-motion.js';
import { sameSubset } from '../utils/subset.js';
import { collectTileIds } from '../utils/deeplink.js';
import { diffViews, layoutStep, viewMismatch, viewDiffers, viewJson, changedOver } from '../utils/url-history.js';

/**
 * @param {{parseLink: Function, applyLink: Function, adoptStyle: Function, reconcileClosed: Function,
 *   applyConstants: Function, labelOf: Function, openPath: Function, noDataView: Function,
 *   isLoadingDataset: Function, endDatasetLoad: Function, again: Function}} host - what the main.js closure holds; again(): another step came meanwhile
 */
export function createHistoryApplier(host) {
    let _entry = null;       // {datasetPath, view} the address held at the last step: a copy, for the plots built from the entry write the user's changes into its objects
    /**
     * Whether the cells last shown are some of a dataset that opens on every cell (it has no more cells than the subset threshold).
     * Asked of those cells themselves, not of the open dataset: another dataset may have been on its way when the step came.
     */
    function _opensOnEveryCell(shown) {
        return !!(shown.defaults && shown.n_total <= shown.defaults.threshold);
    }

    /**
     * Make the view the address holds the view on screen, redrawing only what
     * differs (utils/url-history.js diffViews): another dataset or other cells
     * open it as a link does; another arrangement rebuilds the layout; the
     * same arrangement rebuilds just the panels whose settings changed.
     * `anew`: the step cut off a view still being built: none of its panels is kept, for they have not drawn.
     * @private
     */
    async function _applyHistoryEntry(anew) {
        let link = await host.parseLink();
        _entry = structuredClone(link);
        if (!link) return null;      // no dataset in the address: not a view of ours
        // From here the entry decides which cells are shown. What still loads is the view left: were it to go on, its cells would come in place
        // while the entry's store is looked for, and an entry that names no cells would keep them
        host.endDatasetLoad();
        let target = link.view;
        const open = !anew && DatasetState.get().status === 'open' && !host.noDataView() && !host.isLoadingDataset();
        const current = open ? host.openPath() : null;
        const samePath = !!current && link.datasetPath === host.labelOf(current);
        let subset = target && 'subset' in target ? target.subset : undefined;
        const shown = DataManager.getSubset();
        // An entry written before the first filter has no `subset` key: the dataset showed every cell (a small one opens on all of
        // them). Stepping back to it must clear the filter, not read the missing key as "the same cells" and keep it.
        // Cells of another dataset than the entry's are never kept, and say nothing about how that one opens.
        if (subset === undefined && target && shown && link.datasetPath === host.labelOf(shown.datasetPath) && _opensOnEveryCell(shown)) {
            subset = null;
            target = { ...target, subset: null };
            link = { ...link, view: target };
            _entry = structuredClone(link);
        }
        const sameCells = subset === undefined || sameSubset(shown ? shown.subset : null, subset);
        // a view whose question was left or not answered with "Open anyway" (view-history.js asks) opens as a link does, which asks again
        const live = open && !(history.state && history.state.azAsks) ? SessionManager.captureView() : null;
        const diff = target && live ? diffViews(live, target, { samePath, sameSubset: sameCells })
            : { kind: 'reload' };

        if (diff.kind === 'reload') {
            const applied = await host.applyLink(link, () => SessionManager.makeRoom());
            if (applied && applied.failed) return applied;      // the screen is still the view before the step
            PanelManager.updateSourcePanelSelection();
            PanelManager.ensureWelcomeFallback();
            return applied && applied.status === 'cancelled' ? link : null;
        }
        SessionManager.beginRestore('history');
        try {
            host.adoptStyle(target);
            await _applyFocusSteps(live.constants || {}, target.constants || {}, link.datasetPath);
            // the closed panels the entry lists are on the page before any panel is built or rebuilt
            host.reconcileClosed(target);
            const layout = target.layout;
            // animated only when it is the one step: not while another is queued or a motion still runs
            const step = diff.kind === 'layout' && !host.again() && !LayoutMotion.moving() ? layoutStep(live, target) : null;
            if (step && await PanelManager.applyLayoutStep(step, layout)) {
                // One move, shown as the app makes it. Panels that stay but whose settings changed are rebuilt in place.
                const kept = new Set(diff.keep);
                const stay = new Set(collectTileIds(live.layout.hierarchy || []));
                const ids = collectTileIds(layout.hierarchy || []).filter(id => stay.has(id));
                ids.filter(id => kept.has(id) && layout.controlState && layout.controlState[id] !== undefined
                    && layout.controlState[id] !== (live.layout.controlState || {})[id])
                    .forEach(id => PanelManager.showControls(id, layout.controlState[id]));
                await Promise.all(ids.filter(id => !kept.has(id)).map(id => {
                    const config = { ...(layout.panelConfigs || {})[id] };
                    if (layout.controlState && layout.controlState[id] !== undefined) {
                        config.controlsVisible = layout.controlState[id];
                    }
                    return PanelManager.replacePanel(id, config);
                }));
                PanelManager.ensureWelcomeFallback();
            } else if (diff.kind === 'layout') {
                // Several changes at once: the layout is rebuilt. Closed panels are cleaned up as ever; the panels whose settings did not change keep what they drew
                const kept = new Set(diff.keep);
                PanelManager.getActivePanels().map(p => p.getId()).filter(id => !kept.has(id))
                    .forEach(id => PanelManager.closePanel(id));
                await PanelManager.restoreLayout(target.layout, { keep: diff.keep });
                PanelManager.ensureWelcomeFallback();
            } else {
                diff.controls.forEach(id => PanelManager.showControls(id, layout.controlState[id]));
                // a zoom or a turned camera: one relayout of the graph; a graph that cannot take it is rebuilt
                const rebuild = [...diff.panels];
                await Promise.all(diff.views.map(async id => {
                    try {
                        if (!await PanelManager.applyViewport(id, (layout.panelConfigs || {})[id])) rebuild.push(id);
                    } catch (error) {
                        console.warn('Moving the view failed; the panel is rebuilt:', error);
                        rebuild.push(id);
                    }
                }));
                await Promise.all(rebuild.map(id => {
                    const config = { ...(layout.panelConfigs || {})[id] };
                    if (layout.controlState && layout.controlState[id] !== undefined) {
                        config.controlsVisible = layout.controlState[id];
                    }
                    return PanelManager.replacePanel(id, config);
                }));
            }
            // panels kept as they were drawn keep their zoom too: put it where the entry has it
            if (diff.kind === 'layout') {
                await Promise.all(diff.keep.filter(id => viewDiffers((live.layout.panelConfigs || {})[id], (layout.panelConfigs || {})[id]))
                    .map(id => PanelManager.applyViewport(id, (layout.panelConfigs || {})[id]).catch(() => false)));
            }
            // again, now that the layout stands: a panel that was open in the view left and is closed in the entry was passed over above, and
            // would keep the settings it was closed with
            host.reconcileClosed(target);
            // Whatever the way here (an animation cut short, a panel that did not come back), the
            // screen must be the entry's view: if it is not, that view is built at once
            const mismatch = viewMismatch(SessionManager.captureView(), target);
            if (mismatch) {
                console.warn(`The history step did not land on the entry's view (${mismatch}); building it at once`);
                PanelManager.getActivePanels().map(p => p.getId()).forEach(id => PanelManager.closePanel(id));
                await PanelManager.restoreLayout(target.layout);
                PanelManager.ensureWelcomeFallback();
            }
        } finally {
            SessionManager.endRestore();
        }
        return null;
    }

    /** The focused gene, cell and species of a view, set where they differ from `from`. @private */
    async function _applyFocusSteps(from, to, datasetPath) {
        if ((from.focusedGene || '') !== (to.focusedGene || '')) {
            DataManager.setFocusedGene(to.focusedGene || null, true);
        }
        if ((from.focusedCell || '') !== (to.focusedCell || '')) {
            if (to.focusedCell) await host.applyConstants({ focusedCell: to.focusedCell, cellRows: to.cellRows }, datasetPath);
            else DataManager.setFocusedCell(null, true);
        }
        if (to.taxonomyId && to.taxonomyId !== from.taxonomyId) {
            DataManager.setTaxonomyId(to.taxonomyId, { source: to.taxonomySource === 'inferred' ? 'inferred' : 'explicit' });
        }
    }

    /** The restore marker is the step's from the moment the address is the entry's: a reload at any point of it opens that entry.
     *  Resolves to the entry's link when the user opened something else before its view stood, to `{failed: true}` when
     *  its dataset did not open, else to null. */
    async function apply(anew = false) {
        SessionManager.beginRestore('history', { known: true });
        try { return await _applyHistoryEntry(anew); } finally { SessionManager.endRestore(); }
    }

    /** The key of the last step's entry, as the address holds it, where the user changed something in its view while it loaded; null where not.
     *  `cells`: they chose other cells, which an entry that names none cannot tell from its own. */
    function changed(cells = false) {
        if (!_entry || !_entry.view || host.noDataView() || host.labelOf(host.openPath()) !== _entry.datasetPath) return null;
        return cells || changedOver(SessionManager.captureView(), _entry.view, (id) => PanelManager.getPanel(id)?.openedWith) ? `${_entry.datasetPath}\n${viewJson(_entry.view)}` : null;
    }
    return { apply, changed };
}
