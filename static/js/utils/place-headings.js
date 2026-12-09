import { currentPlaceTexts } from './place-facts.js';

/**
 * The welcome list's places: a small heading before the last sessions ("In this browser only") and before the saved sets
 * ("On this server" or "On this computer"), each with its audience as the tooltip. Run on a list of `.session-item` cards
 * after it is drawn; a group with no card gets no heading.
 */
export function addPlaceHeadings(list) {
    const words = currentPlaceTexts();
    let group = null;
    for (const item of [...list.querySelectorAll('.session-item')]) {
        const place = item.classList.contains('last-session') ? 'browser' : 'server';
        if (place === group) continue;
        group = place;
        const heading = document.createElement('h6');
        heading.className = 'welcome-place-heading';
        heading.textContent = words[place].heading;
        heading.title = `${words[place].audience}.`;
        item.before(heading);
    }
}
