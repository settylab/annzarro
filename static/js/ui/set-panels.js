/**
 * The panels of a saved set, one click away (panels-groups-083.md 1). The strip of icons on a set's card is a button: a click on an
 * icon opens a pop-over that lists every panel of the set, that icon's row open; Enter or Space on the strip opens it with no row
 * open and the focus on the first row. Everything is read from the set's saved settings: no data is loaded and nothing is asked of
 * the server. The click goes no further: the autosave is not restored, a card is not selected by looking at its panels.
 */
import { createPopover } from './popover.js';
import { setPanelsText, savedSetPanels, SAVED_NOTE } from './panel-entry.js';
import { savedSummaries } from '../utils/panel-summary.js';
import { referencesWithin } from '../utils/panel-references.js';

const ARMED = Symbol('set-panels');

/**
 * Make `button` (the strip of a saved set) open the list of the set's panels.
 * @param {HTMLButtonElement} button
 * @param {{panels: Array<Object>, label: string, dataset?: string, extras?: function(): Node}} set - `label` as the title names the set: `"House style"`;
 *   `extras` draws what goes above the panels: the set's words and "What will change" (ui/change-card.js), asked each time the list opens
 */
export function armSetPanels(button, { panels, label, dataset = '', extras = null }) {
    const text = setPanelsText({ label, count: panels.length, dataset });
    button.disabled = false;
    button.setAttribute('aria-label', text.aria);
    button.title = text.hint;
    button.dataset.setPanels = String(panels.length);
    if (button[ARMED]) { button[ARMED].set({ panels, text, extras }); return; }
    let current = { panels, text, extras };
    let row = -1;
    const pop = createPopover({
        anchor: button, name: 'set-panels', title: text.title, wide: true, trigger: 'manual',
        // in the Load dialog the surface goes inside the modal: above it and inside its focus trap
        within: () => button.closest('.modal'),
        render: (body) => {
            const summaries = savedSummaries(current.panels, referencesWithin(current.panels));
            const sub = document.createElement('p');
            sub.className = 'pe-saved-subtitle';
            sub.textContent = current.text.subtitle;
            const list = savedSetPanels(summaries, { open: row });
            const note = document.createElement('p');
            note.className = 'pe-info__note';
            note.textContent = SAVED_NOTE;
            body.append(sub, current.extras ? current.extras() : '', list, note);
            const first = list.querySelector('[data-open-first]');
            if (first) requestAnimationFrame(() => first.scrollIntoView({ block: 'nearest' }));
        },
    });
    button.addEventListener('click', (event) => {
        event.stopPropagation();
        event.preventDefault();
        const icon = event.target && event.target.closest ? event.target.closest('[data-panel-index]') : null;
        row = icon && event.detail !== 0 ? Number(icon.dataset.panelIndex) : -1;
        if (pop.isOpen()) pop.close(); else pop.open();
    });
    button[ARMED] = { set: (next) => { current = next; } };
}

/** The strip says why it cannot be opened (still loading, no panels, an error): it is not a button then. */
export function disarmSetPanels(button) {
    button.disabled = true;
    button.removeAttribute('aria-label');
    button.removeAttribute('title');
    delete button.dataset.setPanels;
}
