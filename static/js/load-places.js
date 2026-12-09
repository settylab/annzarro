/**
 * The Load Panel Set dialog's places: In this dataset, On this server (or computer), In this browser only
 * (design-091-panel-set-places.md section 3). Each place is a `<section>` with a heading, an audience line, a count and an
 * empty state; one search filters the cards of all of them.
 *
 * The sections do not know how their cards are drawn: the callers fill `#dataset-sets-section`, `#session-grid` and
 * `#last-session-grid` as before, and a MutationObserver on each keeps the count, the empty line and the search result
 * right when a card is added or removed (a delete, a copy, a redraw). The words come from utils/set-places.js.
 */
import { countText, emptyText, noMatchText } from './utils/set-places.js';

const PLACES = ['dataset', 'server', 'browser'];

/** The text of a card the search looks in: its name and its dataset. */
function searchText(card) {
    const name = card.classList.contains('last-session')
        ? (card.querySelector('.last-session__title') || {}).textContent
        : card.dataset.sessionName;
    const subtitle = card.querySelector('.session-card-subtitle, .last-session__summary');
    return `${name || ''} ${(subtitle && subtitle.textContent) || ''}`.toLowerCase();
}

/**
 * @param {{root: HTMLElement, texts: function(): Object, state: function(): {datasetOpen: boolean, autosave: boolean},
 *          none: HTMLElement, bar?: HTMLElement}} env
 *   texts: `placeTexts` for the facts now; state: what is open; none: the line under the search box; bar: the search row, which
 *   gets the class `is-scrolled` (a divider under it) while the list is scrolled
 * @returns {{refresh: function, search: function(string), term: function(): string, destroy: function}}
 */
export function createPlaces({ root, texts, state, none, bar = null }) {
    let term = '';
    const sections = Object.fromEntries(PLACES.map(place => [place, root.querySelector(`[data-place="${place}"]`)]));
    const bodies = {
        dataset: sections.dataset.querySelector('#dataset-sets-section'),
        server: sections.server.querySelector('#session-grid'),
        browser: sections.browser.querySelector('#last-session-grid')
    };

    function cardsOf(place) {
        return [...bodies[place].querySelectorAll('.session-card')];
    }

    function update(place) {
        const section = sections[place];
        const t = texts();
        const here = state();
        const info = t[place];
        section.querySelector('.place-name').textContent = info.heading;
        section.querySelector('.place-audience').textContent = info.audience;
        section.querySelector('.place-title i').className = `fas ${info.icon}`;
        const label = section.querySelector('.place-label');
        if (label) label.textContent = here.datasetOpen ? t.datasetLabel : '';
        if (place === 'browser') section.hidden = !here.autosave;
        const cards = cardsOf(place);
        let shown = 0;
        for (const card of cards) {
            const hit = !term || searchText(card).includes(term);
            card.style.display = hit ? '' : 'none';
            if (hit) shown++;
        }
        const loading = !!bodies[place].querySelector('.no-sessions-message');
        const count = section.querySelector('.place-count');
        count.textContent = loading || (place === 'dataset' && !here.datasetOpen) ? '' : countText(cards.length, shown, !!term);
        const empty = section.querySelector('.place-empty');
        let line = '';
        if (!loading) {
            if (!cards.length) {
                line = emptyText(place, { datasetOpen: here.datasetOpen, canSaveHere: bodies.dataset.dataset.canWrite === 'true' });
            } else if (term && !shown) {
                line = emptyText(place, { searching: true });
            }
        }
        empty.textContent = line;
        empty.hidden = !line;
        return { total: cards.length, shown };
    }

    function refresh() {
        const file = root.querySelector('[data-place="file"]');
        if (file) {      // the fourth place has no cards: its words only
            file.querySelector('.place-name').textContent = texts().file.heading;
            file.querySelector('.place-audience').textContent = texts().file.audience;
        }
        let total = 0, shown = 0;
        for (const place of PLACES) {
            if (sections[place].hidden && place !== 'browser') continue;
            const r = update(place);
            if (!(place === 'browser' && sections.browser.hidden)) { total += r.total; shown += r.shown; }
        }
        const line = term && total > 0 && shown === 0 ? noMatchText(term) : '';
        none.textContent = line;
        none.hidden = !line;
    }

    const observers = PLACES.map((place) => {
        const observer = new MutationObserver(() => refresh());
        observer.observe(bodies[place], { childList: true, subtree: true });
        return observer;
    });

    const scrolled = () => { if (bar) bar.classList.toggle('is-scrolled', root.scrollTop > 0); };
    root.addEventListener('scroll', scrolled, { passive: true });

    return {
        refresh,
        /** Back to the top, as the dialog opens. */
        resetScroll() { root.scrollTop = 0; scrolled(); },
        search(value) {
            term = String(value || '').toLowerCase().trim();
            refresh();
        },
        term: () => term,
        destroy() { observers.forEach(o => o.disconnect()); }
    };
}
