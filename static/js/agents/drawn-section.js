/**
 * "Drawn for you" (amendment 3): the last results as thumbnails with the agent, the time and the description (agent text, framed), and for
 * each plot Add to view and Download. A drawn plot opens in the view only when the user presses Add to view.
 *
 * The pictures are fetched with the page's own headers (the owner header with login off) and shown from a Blob, never from an address the
 * browser would load by itself. "Add to view" opens the plot where a new panel would, under a fresh id, as one step Undo takes back; the
 * other panels, the filter and the focus are not touched. A plot of another dataset than the one on screen has two buttons instead (two-ways.js).
 *
 * What an agent drew to check its own work stands in Activity (panel-activity.js), with the same pictures to look at.
 */
import { h, button, clock, quoted, conditionLines } from './dom.js';
import { agentText, agentName } from './frame.js';
import { datasetElement, datasetWords } from './dataset-name.js';
import { addPlot, notNow, ofThisDataset } from './drawn-add.js';
import { forAnother, anotherWords } from './other-dataset.js';
import { twoWays } from './two-ways.js';
import { proposalHost } from '../app/proposal-host.js';
import { kindLabel } from './panel-kinds.js';
import { agentHook } from './hooks.js';

/** The picture at `url` in `img`, by the page's own request. */
function show(api, url, img) {
    api.image(url).then((blob) => { img.src = URL.createObjectURL(blob); img.addEventListener('load', () => URL.revokeObjectURL(img.src), { once: true }); }).catch(() => { img.alt = 'The picture is no longer kept.'; });
    return img;
}

const thumb = (api, url, alt) => show(api, url, h('img', { class: 'agents-thumb', attrs: { alt: quoted(alt, 80), width: 120, height: 80, loading: 'lazy' } }));

const OTHER = 'The open dataset changed, so nothing was added. Choose again.';
let adding = false;       // one press at a time, also where the section is painted again meanwhile

function plotRow(api, drawn, panel, note, { names, fresh, openName }) {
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
    const documentOf = async () => (await api.get(drawn.id)).panels_detail.find((p) => p.panel === panel.id).panel_set.document;
    /** One press: `step` adds the plot. What goes wrong is said by `tell`. */
    const once = (step, tell = note) => async (event) => {
        if (adding || (event && event.detail > 1)) return;       // a double click is one press
        const why = notNow();
        if (why) { tell(why); return; }
        adding = true;
        try { await step(tell); } catch (error) { console.warn('A drawn plot was not added:', error); tell('That plot could not be added.'); } finally { adding = false; }
    };
    const add = once(async (tell) => {
        const document = await documentOf();
        const late = notNow() || (ofThisDataset(drawn) ? null : OTHER);                  // the view may have changed while the answer was on its way
        if (late) { tell(late); return; }
        addPlot(document, panel, drawn.id);
        tell('Added to your view.');
    });
    // a switch of dataset draws this section again, so what these two say is a notice
    const say = (text) => proposalHost().notify('Drawn for you', text, 'info');
    const name = datasetWords(drawn.dataset, names);
    const open = once(async (tell) => {
        const opened = await proposalHost().openDataset(drawn.dataset);
        if (!opened) { tell(`${name} was not opened, so nothing was added.`); return; }
        const document = await documentOf();
        const now = await fresh(drawn.id);
        const joined = now && ofThisDataset(now) && await proposalHost().join(opened.into);
        if (!now || !ofThisDataset(now) || notNow()) { tell(now ? OTHER : 'This drawing is no longer kept, so only the dataset was opened.'); return; }
        addPlot(document, panel, drawn.id);
        tell(`Added to ${name}. ${joined ? 'Undo returns to the view you had.' : 'Undo takes the plot back, a second Undo the dataset.'}`);
    }, say);
    const here = once(async (tell) => {
        const on = proposalHost().dataset();
        const another = forAnother(await documentOf(), { made: drawn.dataset, open: on });
        if (notNow() || proposalHost().dataset() !== on) { tell(notNow() || OTHER); return; }
        addPlot(another.document, panel, drawn.id);
        tell(['Added to your view.', ...anotherWords(another, { made: name, open: openName() })].join(' '));
    }, say);
    const buttons = ofThisDataset(drawn) ? [button('Add to view', add, { kind: 'primary', focusKey: `add-${drawn.id}-${panel.id}` })] : twoWays(name, { open, here, add: true, key: `${drawn.id}-${panel.id}` });
    const named = h('div');
    agentHook('names')?.(named, { drawing: drawn, plots: [panel], buttons });
    return h('div', { class: 'agents-drawn-plot d-flex gap-2 align-items-start mb-2' }, thumb(api, panel.urls[first], panel.title || panel.id),
        h('div', { class: 'small flex-grow-1' }, h('div', {}, kindLabel(panel.type), panel.title ? ` ${quoted(panel.title)}` : ''), named,
            h('div', { class: 'd-flex gap-1 flex-wrap mt-1' }, ...buttons, button('Download', save, { focusKey: `download-${drawn.id}-${panel.id}` }))));
}

/** The `drawn` hook of the panel (agents/hooks.js). */
export function fillDrawn(mount, { drawn, api, names, fresh, openName }) {
    const live = h('div', { class: 'small text-muted', attrs: { role: 'status' } });
    const note = (text) => { live.textContent = text; };
    mount.replaceChildren(...drawn.map((d) => h('div', { class: 'agents-card', data: { drawn: d.id } },
        h('div', { class: 'small text-muted' }, agentName(d.agent), ' · ', datasetElement(d.dataset, names), ` · ${clock(d.at)}`),
        d.description ? agentText(d.agent, d.description) : null,
        ...conditionLines(d),
        ...(d.panels || []).map((p) => plotRow(api, d, p, note, { names, fresh, openName })))), live);
}

/** The `pictures` hook: every picture a drawing sent, under its line of Activity. */
export async function fillPictures(mount, { id, api }) {
    try {
        const { images } = await api.get(id);
        mount.replaceChildren(...images.map((image) => {
            const name = image.panel === 'layout' ? 'All plots, as laid out' : `${kindLabel(image.type)}${image.title ? ` ${quoted(image.title)}` : ''}`;
            const img = h('img', { class: 'agents-proposal-image', attrs: { alt: name } });
            show(api, image.url, img);
            return h('figure', { class: 'mb-2' }, h('figcaption', { class: 'small', text: name }), img);
        }));
    } catch { mount.replaceChildren('These pictures cannot be shown: they are no longer kept, or their dataset is closed to you.'); }
}
