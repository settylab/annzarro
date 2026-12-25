/**
 * The lane's small decisions, pure (tested in Node): which request a page takes, in what rank, and the panels "Add to view" brings.
 */
import { enums } from './contract.js';
import { named } from './enum-names.js';
import { panelTypeFromTileId } from '../utils/deeplink.js';
import { referencesWithin, remapReferences } from '../utils/panel-references.js';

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

/**
 * One plot of a drawn set as entries for the closed list, the plot first and then the panels of the set it reads, directly or through
 * another one (the table that filters it, a grouping): without them it would show other cells than were drawn. Every one gets an id of its
 * own, and the references follow. Empty where the set lacks the plot or the table that filters it.
 */
export function plotEntries(document, panel, { fresh = () => Math.random().toString(36).slice(2, 8) } = {}) {
    const layout = document && document.view && document.view.layout;
    const panels = Object.entries((layout && layout.panelConfigs) || {}).filter(([, config]) => config && typeof config === 'object')
        .map(([id, config]) => ({ id, type: id === panel.id ? panel.type : panelTypeFromTileId(id), config: { ...JSON.parse(JSON.stringify(config)), id } }));
    const plot = panels.find((p) => p.id === panel.id);
    if (!plot) return [];
    const { usedBy } = referencesWithin(panels);
    const wanted = new Set([plot.id]);
    for (const id of wanted) for (const p of panels) if (usedBy.get(p.id).includes(id)) wanted.add(p.id);      // the set grows while it is walked
    const entries = [plot, ...panels.filter((p) => p !== plot && wanted.has(p.id))];
    const filter = plot.config.tableFilter;
    if (filter && filter !== 'none' && !wanted.has(filter)) return [];
    const ids = new Map(entries.map((p) => [p.id, `${p.type}-ag${fresh()}`]));
    remapReferences(entries.map((p) => p.config), ids);
    return entries.map((p) => ({ id: ids.get(p.id), type: p.type, config: { ...p.config, id: ids.get(p.id) } }));
}

