/**
 * The lane's small decisions, pure (tested in Node): which request a page takes, in what rank, and the closed-panel entry "Add to view" makes.
 */
import { enums } from './contract.js';
import { named } from './enum-names.js';

const CLAIMABLE = enums.renderClaimable;
const KIND = named(enums.claimKinds);

/**
 * The next request this page may claim: the oldest that needs no consent. In the desktop app only the lane host (`lane`, the hidden
 * window) claims; the main window's page shows the status and draws nothing (M3-CONTRACT 10.3).
 */
export function claimable(state, { hold = () => false, lane = false } = {}) {
    if (!lane && state && state.policy && state.policy.reach && state.policy.reach.desktop) return null;
    const paused = (state && state.paused) ? null : new Set(((state && state.grants) || []).filter((g) => g.paused).map((g) => g.id));
    if (!paused) return null;              // Pause all: nothing is claimed
    return ((state && state.renders) || []).find((r) => CLAIMABLE.includes(r.status) && !r.consent_needed && !paused.has(r.grant) && !hold(r.id)) || null;
}

/** How this page ranks for a request: a visible tab on the same dataset first, any visible tab, then a hidden one. */
export function claimKind(render, { visible, dataset }) {
    if (!visible) return KIND.hidden;
    const here = String(dataset || '');
    const wanted = String(render.dataset || '');
    return here && wanted && (here === wanted || here.endsWith(`/${wanted}`) || wanted.endsWith(`/${here}`)) ? KIND.same : KIND.visible;
}

/** The closed-panel entry for one plot of a drawn set: a new id of the same type, the panel's saved configuration. */
export function closedEntry(document, panel, { fresh = () => Math.random().toString(36).slice(2, 8) } = {}) {
    const layout = document && document.view && document.view.layout;
    const config = layout && layout.panelConfigs && layout.panelConfigs[panel.id];
    if (!config || typeof config !== 'object') return null;
    const id = `${panel.type}-ag${fresh()}`;
    return { id, type: panel.type, config: { ...JSON.parse(JSON.stringify(config)), id } };
}

