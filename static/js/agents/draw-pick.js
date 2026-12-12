/**
 * The lane's small decisions, pure (tested in Node): which request a page takes, in what rank, and the closed-panel entry "Add to view" makes.
 */
const CLAIMABLE = ['queued', 'waiting_for_browser'];

/** The next request this page may claim: the oldest that needs no consent. */
export function claimable(state) {
    return ((state && state.renders) || []).find((r) => CLAIMABLE.includes(r.status) && !r.consent_needed) || null;
}

/** How this page ranks for a request: a visible tab on the same dataset first, any visible tab, then a hidden one. */
export function claimKind(render, { visible, dataset }) {
    if (!visible) return 'hidden';
    const here = String(dataset || '');
    const wanted = String(render.dataset || '');
    return here && wanted && (here === wanted || here.endsWith(`/${wanted}`) || wanted.endsWith(`/${here}`)) ? 'same' : 'visible';
}

/** The closed-panel entry for one plot of a drawn set: a new id of the same type, the panel's saved configuration. */
export function closedEntry(document, panel, { fresh = () => Math.random().toString(36).slice(2, 8) } = {}) {
    const layout = document && document.view && document.view.layout;
    const config = layout && layout.panelConfigs && layout.panelConfigs[panel.id];
    if (!config || typeof config !== 'object') return null;
    const id = `${panel.type}-ag${fresh()}`;
    return { id, type: panel.type, config: { ...JSON.parse(JSON.stringify(config)), id } };
}

