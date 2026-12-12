/**
 * "Drawn for you" (amendment 3): the last results as thumbnails with the agent, the time and the description (agent text, framed), and for
 * each plot Download, Copy Python and Add to view. This is how a plot the user asked for reaches them without opening in the view.
 *
 * The pictures are fetched with the page's own headers (the owner header with login off) and shown from a Blob, never from an address the
 * browser would load by itself. "Add to view" puts the plot in Current panels closed, as an `add`, under a fresh id; the view is not
 * otherwise touched.
 */
import { h, button, clock } from './dom.js';
import { agentText, agentName } from './frame.js';
import { oneLine } from './connect-prompt.js';
import { copyText } from '../utils/clipboard.js';
import { PanelManager } from '../panel-manager.js';

/** The closed-panel entry for one plot of a drawn set: a new id of the same type, the panel's saved configuration. */
export function closedEntry(document, panel, { fresh = () => Math.random().toString(36).slice(2, 8) } = {}) {
    const layout = document && document.view && document.view.layout;
    const config = layout && layout.panelConfigs && layout.panelConfigs[panel.id];
    if (!config || typeof config !== 'object') return null;
    const id = `${panel.type}-ag${fresh()}`;
    return { id, type: panel.type, config: { ...JSON.parse(JSON.stringify(config)), id } };
}

function thumb(api, url, alt) {
    const img = h('img', { class: 'agents-thumb', attrs: { alt: oneLine(alt, 80), width: 120, height: 80, loading: 'lazy' } });
    api.image(url).then((blob) => { img.src = URL.createObjectURL(blob); img.addEventListener('load', () => URL.revokeObjectURL(img.src), { once: true }); }).catch(() => { img.alt = 'The picture is no longer kept.'; });
    return img;
}

function plotRow(api, drawn, panel, note) {
    const first = Object.keys(panel.urls)[0];
    const save = async () => {
        try {
            const blob = await api.image(`${panel.urls[first]}?download=1`);
            const a = h('a', { attrs: { href: URL.createObjectURL(blob), download: `${panel.id}.${first === 'jpeg' ? 'jpg' : first}` } });
            document.body.append(a);
            a.click();
            a.remove();
            setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        } catch { note('That picture is no longer kept.'); }
    };
    const copy = () => copyText(panel.python).then(() => note('Python copied.'), () => note('Could not copy.'));
    const add = async () => {
        try {
            const detail = await api.get(drawn.id);
            const entry = closedEntry(detail.panels_detail.find((p) => p.panel === panel.id).panel_set.document, panel);
            if (!entry || !PanelManager.restoreClosedPanels([entry]).length) throw new Error('add');
            note('Added to Current panels, closed.');
        } catch { note('That plot could not be added.'); }
    };
    return h('div', { class: 'agents-drawn-plot d-flex gap-2 align-items-center mb-1' }, thumb(api, panel.urls[first], panel.title || panel.id),
        h('div', { class: 'small flex-grow-1' }, oneLine(panel.type, 30), panel.title ? ` “${oneLine(panel.title, 60)}”` : ''),
        h('div', { class: 'd-flex gap-1 flex-wrap' }, button('Download', save), button('Copy Python', copy), button('Add to view', add)));
}

/** The `drawn` hook of the panel (agents/hooks.js). */
export function fillDrawn(mount, { drawn, api }) {
    const live = h('div', { class: 'small text-muted', attrs: { role: 'status' } });
    const note = (text) => { live.textContent = text; };
    mount.replaceChildren(...drawn.map((d) => h('div', { class: 'agents-card', data: { drawn: d.id } },
        h('div', { class: 'small text-muted' }, agentName(d.agent), ` · ${oneLine(d.dataset, 60)} · ${clock(d.at)}`),
        d.description ? agentText(d.agent, d.description) : null,
        ...d.panels.map((p) => plotRow(api, d, p, note)))), live);
}
