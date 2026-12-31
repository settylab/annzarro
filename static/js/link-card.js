/**
 * The card the Open link dialog shows of a link (moved out of main.js unchanged apart from its four dependencies, passed in).
 */
import { Config } from './config.js';
import { loadAllTries } from './utils/growth-guard.js';
import { sizeText } from './utils/link-confirm.js';
import { linkPanels } from './utils/portable-link.js';
import { createDatasetBadge, createStyleBadge } from './panelset-load-ui.js';
import { panelIconStrip } from './ui/panel-entry.js';
import { armSetPanels, disarmSetPanels } from './ui/set-panels.js';
import { riskLines } from './utils/try-anyway.js';

/**
 * The card of a link, the one a panel set shows in the Load dialog, drawn from the link's view: the dataset and whether it is here
 * (the same status and badges as a panel set's), the panels as the loader's icon strip (a click lists them) and where it came from;
 * the dialog's footer Open is the one action. A link has no name, date or owner: those lines are left out. The four functions come from main.js, which owns the dataset lookups: panelSetStatus, locateForCard, linkAssess, and extras (the description and "What will change", app/card-extras.js).
 */
export async function fillLinkCard(host, { datasetPath, view, host: from, name, stored = null }, { panelSetStatus, locateForCard, linkAssess, extras }) {
    const panels = linkPanels(view);
    const status = await panelSetStatus({ dataset: datasetPath, datasetName: name, view }).catch(() => null);
    host.replaceChildren();
    const header = document.createElement('div');
    header.className = 'session-card-header';
    const title = document.createElement('h5');
    title.className = 'session-card-title';
    title.textContent = name || 'Link';
    header.appendChild(title);
    const dataset = document.createElement('div');
    dataset.className = 'session-card-dataset';
    const label = document.createElement('span');
    label.className = 'session-card-subtitle';
    // the name once when the path is only the name (a.zarr, a.zarr)
    label.textContent = datasetPath === name ? '' : datasetPath;
    label.hidden = datasetPath === name;
    const badge = createDatasetBadge();
    const styleBadge = createStyleBadge();
    dataset.append(label, badge.el, styleBadge.el);
    header.appendChild(dataset);
    host.appendChild(header);
    const strip = document.createElement('button');
    strip.type = 'button';
    strip.className = 'session-card-preview';
    host.appendChild(strip);
    const shown = panels.filter(p => !p.config._closed);
    if (panels.length) {
        strip.replaceChildren(panelIconStrip(panels, { max: 7 }));
        armSetPanels(strip, { panels, label: 'this link', dataset: datasetPath });
    } else {
        strip.innerHTML = '<div class="panel-preview-empty">No panels</div>';
        disarmSetPanels(strip);
    }
    const meta = document.createElement('div');
    meta.className = 'session-card-date small text-muted';
    meta.textContent = [`${shown.length} open, ${panels.length - shown.length} closed`,
        view && view.annzarro ? `saved with AnnZarro ${view.annzarro}` : null,
        stored ? `stored in ${stored}` : null, from ? `from ${from}` : null].filter(Boolean).join(' \u00b7 ');
    host.appendChild(meta);
    // how many cells it would show, before anything is loaded: from the link, else from the store when it is here
    const located = await locateForCard({ datasetPath, view }).catch(() => null);
    const assessed = linkAssess(view, located && located.probe && located.probe.fingerprint && !(status && status.differs) ? located.probe.fingerprint : null);
    const size = document.createElement('div');
    size.className = 'open-link-size small';
    size.textContent = sizeText(assessed.size);
    host.appendChild(size);
    host.append(extras(view && view.description, datasetPath, view));
    if (assessed.heavy) {
        const why = document.createElement('div');
        why.className = 'open-link-heavy small text-warning-emphasis mt-1';
        why.textContent = `Asked because this link shows ${assessed.size.shown.toLocaleString('en-US')} cells. ${assessed.lines.join(' ')}`
            + (loadAllTries(assessed.memory) ? ` ${riskLines(Config.AUTOSAVE.ENABLED !== false).join(' ')}` : '');
        host.appendChild(why);
    }
    badge.update(status);
    styleBadge.update(status);
    return assessed.heavy ? { subsample: assessed.subsample, openBlocked: loadAllTries(assessed.memory), cells: assessed.size.shown } : null;
}
