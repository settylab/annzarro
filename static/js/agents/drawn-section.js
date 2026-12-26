/**
 * "Drawn for you" (amendment 3): the last results as thumbnails with the agent, the time and the description (agent text, framed), and for
 * each plot Download, Copy Python and Add to view. A drawn plot opens in the view only when the user presses Add to view.
 *
 * The pictures are fetched with the page's own headers (the owner header with login off) and shown from a Blob, never from an address the
 * browser would load by itself. "Add to view" opens the plot where a new panel would, under a fresh id, as one step Undo takes back; the
 * other panels, the filter and the focus are not touched.
 */
import { h, button, clock, quoted } from './dom.js';
import { agentText, agentName } from './frame.js';
import { datasetElement } from './dataset-name.js';
import { copyPython } from '../utils/python-script.js';
import { addPlot, notNow } from './drawn-add.js';
import { kindLabel } from './panel-kinds.js';

function thumb(api, url, alt) {
    const img = h('img', { class: 'agents-thumb', attrs: { alt: quoted(alt, 80), width: 120, height: 80, loading: 'lazy' } });
    api.image(url).then((blob) => { img.src = URL.createObjectURL(blob); img.addEventListener('load', () => URL.revokeObjectURL(img.src), { once: true }); }).catch(() => { img.alt = 'The picture is no longer kept.'; });
    return img;
}

let adding = false;       // one press at a time, also where the section is painted again meanwhile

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
    // the state holds no file: this plot's is asked for at the press
    const file = async () => {
        let detail;
        try { detail = await api.get(drawn.id, panel.id); } catch { throw new Error('That drawing is no longer kept.'); }
        const made = (detail.panels_detail || []).find((p) => p.panel === panel.id);
        if (!made || !made.python) throw new Error('This plot\'s view cannot be read any more.');
        return made.python;
    };
    const copy = async () => note(await copyPython(`drawn ${drawn.id} ${panel.id}`, file, 'Could not copy: use Add to view, then Save Python in the plot\'s options.'));
    const add = async (event) => {
        if (adding || (event && event.detail > 1)) return;       // a double click is one press
        const why = notNow(drawn.dataset);
        if (why) { note(why); return; }
        adding = true;
        try {
            const detail = await api.get(drawn.id);
            const late = notNow(drawn.dataset);                  // the view may have changed while the answer was on its way
            if (late) { note(late); return; }
            addPlot(detail.panels_detail.find((p) => p.panel === panel.id).panel_set.document, panel);
            note('Added to your view.');
        } catch { note('That plot could not be added.'); } finally { adding = false; }
    };
    return h('div', { class: 'agents-drawn-plot d-flex gap-2 align-items-start mb-2' }, thumb(api, panel.urls[first], panel.title || panel.id),
        h('div', { class: 'small flex-grow-1' }, h('div', {}, kindLabel(panel.type), panel.title ? ` ${quoted(panel.title)}` : ''),
            h('div', { class: 'd-flex gap-1 flex-wrap mt-1' }, button('Add to view', add, { kind: 'primary' }), button('Download', save),
                button('Copy Python', copy, { attrs: { title: 'Copy the Python code that draws this plot' } }))));
}

/** The `drawn` hook of the panel (agents/hooks.js). */
export function fillDrawn(mount, { drawn, api, names }) {
    const live = h('div', { class: 'small text-muted', attrs: { role: 'status' } });
    const note = (text) => { live.textContent = text; };
    mount.replaceChildren(...drawn.map((d) => h('div', { class: 'agents-card', data: { drawn: d.id } },
        h('div', { class: 'small text-muted' }, agentName(d.agent), ' · ', datasetElement(d.dataset, names), ` · ${clock(d.at)}`),
        d.description ? agentText(d.agent, d.description) : null,
        ...(d.panels || []).map((p) => plotRow(api, d, p, note)))), live);
}
