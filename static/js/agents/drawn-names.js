/**
 * The names an agent's plot gives by itself to groups, sets and columns ("“Control” is called “Treated” here"), beside the button that draws it or adds it
 * to the view: the picture carries them, and nobody sees by it what the data calls them. The sentences are those of a proposal's card (utils/names-given.js).
 *
 * The button they stand before is shut until they are known, or until it is said that they are not. A drawing's plots never change, and no two drawings have
 * one id: it is asked for once, however often its card is drawn meanwhile, and what is kept is the finished lines.
 */
import { h, quoted } from './dom.js';
import { plotEntries } from './draw-pick.js';
import { namesInSet } from '../app/kept-filter.js';

/** The lines shown at once; the rest is one press away (chosen). */
const NAMED = 4;
/** So long a button waits for the names (chosen); a later answer still shows them. */
const WAIT_MS = 5000;
/** A drawing that could not be read is asked for again after this, as its card is drawn, with the button open (chosen). */
const AGAIN_MS = 30000;      // contract-value-ok: this page's own time between two questions, not the renewal of a level
/** Drawings kept, the oldest goes first: far more than a page shows at once, for one that goes while it stands there is asked for at every painting (chosen). */
const KEPT = 200;
const NOT_READ = 'The names this plot gives could not be read. It may call a group by another name than the data.';

/** A drawing's id -> {lines: Map of a plot's id to its lines, null where they cannot be told; told: they, or that they are not read, are said; at; asking; shown: what waits}. */
const known = new Map();

/** The lines of one plot of `document`, those of the panels it reads with their title: `[line, whether its group is called what another one is]`.
 * Null where the plot, or the table that filters it, is not in it. */
// export-unused-ok: unit-tested on its own
export function namesOfPlot(document, panel) {
    const entries = plotEntries(document, panel), titled = new Map(entries.map((p) => [p.id, p.id === entries[0].id ? '' : `${quoted(p.config.title || p.id)}: `]));
    return entries.length ? [...namesInSet(entries, {})].flatMap(([id, { names, traded = 0 }]) => names.map((line, i) => [titled.get(id) + line, i < traded])) : null;
}

const opened = new Set();      // the lists the user opened: a card is built anew at every change

function listed(all, key) {
    // two groups that trade names are never folded away behind the names of another plot
    const lines = [...all.filter(([, traded]) => traded), ...all.filter(([, traded]) => !traded)].map(([line]) => line), shown = Math.max(NAMED, all.filter(([, traded]) => traded).length);
    const row = (text) => h('li', { text });
    const rest = lines.length > shown && h('details', {}, h('summary', { text: `and ${lines.length - shown} more`, data: { focusKey: key } }), h('ul', {}, ...lines.slice(shown).map(row)));
    if (rest) {
        rest.open = opened.has(key);
        rest.addEventListener('toggle', () => { if (rest.open) opened.add(key); else opened.delete(key); });
    }
    return h('ul', { class: 'agents-proposal-names small mb-1', attrs: { 'aria-label': 'Names it gives' } }, ...lines.slice(0, shown).map(row), ...(rest ? [h('li', {}, rest)] : []));
}

function ask(entry, drawing, read) {
    const tell = () => { entry.told = true; for (const show of entry.shown) show(); };
    const late = setTimeout(tell, WAIT_MS);
    Object.assign(entry, { asking: true, at: Date.now() });
    read(drawing.id).then((document) => { entry.lines = new Map((drawing.panels || []).map((panel) => [panel.id, namesOfPlot(document, panel)])); })
        .catch((error) => { console.warn('The names of a drawing were not read:', error); })
        .finally(() => { clearTimeout(late); entry.asking = false; tell(); entry.shown.clear(); });
}

/** Fills `mount` with the names the `plots` of `drawing` give, and opens `buttons` then. `read(id)`: the drawing's document. */
export function fillNames(mount, { drawing, plots, buttons, read }) {
    let entry = known.get(drawing.id);
    if (!entry) {
        known.set(drawing.id, entry = { lines: null, told: false, at: 0, asking: false, shown: new Set() });
        if (known.size > KEPT) known.delete(known.keys().next().value);
    }
    if (!entry.lines && !entry.asking && (!entry.told || Date.now() - entry.at >= AGAIN_MS)) ask(entry, drawing, read);
    const shut = entry.told ? [] : buttons.filter((b) => !b.disabled);       // one that is off for another reason stays so
    for (const b of shut) b.disabled = true;
    mount.hidden = true;
    const show = () => {
        const of = plots.map((plot) => [plot, entry.lines && entry.lines.get(plot.id)]);
        const lines = of.flatMap(([plot, own]) => (own || []).map(([line, traded]) => [plots.length > 1 ? `${quoted(plot.title || plot.id)}: ${line}` : line, traded]));
        mount.replaceChildren(...(lines.length ? [listed(lines, `names-${drawing.id}-${plots.map((p) => p.id).join()}`)] : []),
            ...(of.length && of.every(([, own]) => own) ? [] : [h('p', { class: 'small text-danger mb-1', attrs: { role: 'status' }, text: NOT_READ })]));
        for (const b of shut.splice(0)) b.disabled = false;
        mount.hidden = false;       // the guard sees this, so the time of a button that has just opened begins now
    };
    if (entry.told) show();
    if (entry.asking) entry.shown.add(show);
}
