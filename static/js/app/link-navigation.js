/**
 * A link opened in this tab, a pasted or typed address: the page reloads to show it (Back and Forward are the popstate
 * listener's, app/view-history.js).
 */
import { isOwnNavigation } from '../utils/own-navigation.js';
import { parseDeepLinkLocation } from '../utils/deeplink.js';
import { noteReloadForLink } from '../utils/session-marker.js';

/**
 * @param {{behind: () => boolean, stop: () => void}} host - behind(): the screen holds a view the address does not name;
 *   stop(): write nothing more to the address; leave(): this page goes on purpose, so a draw still running is not taken for a tab
 *   that ended while it drew (session-manager.js leaveOnPurpose)
 */
export function watchLinkNavigation({ behind, stop, leave }) {
    // Opening another share link for the same dataset in this tab changes only the fragment (or
    // nothing at all, when the address still holds that link while this page's own write of a
    // newer view is pending). The browser treats it as in-page navigation: no reload, so the new
    // view would silently not apply. Reload instead.
    // Told apart by who wrote the address, not by what history.state holds: a navigation to the
    // very address already shown fires no hashchange and may keep the old state.
    // (A tick later: the address has taken the new link by then, and the reload loads it.)
    const reloadForLink = (url) => {
        const parts = parseDeepLinkLocation(url);
        if (!(parts && parts.payload)) return;
        stop(); setTimeout(() => { leave(); noteReloadForLink(); window.location.reload(); }, 0);   // the address is the link's now: no write of the view on screen (pending, in flight, or flushed as the page goes) may cover it
    };
    let told = null;      // the address of the last navigation the Navigation API told of, whoever made it
    if (window.navigation && typeof window.navigation.addEventListener === 'function') {
        window.navigation.addEventListener('navigate', (event) => {
            told = event.destination.url;
            // Back and Forward between our own entries are applied in place; our own writes are no link
            if (event.navigationType === 'traverse' || isOwnNavigation()) return;
            if (!event.destination.sameDocument) return;
            // The very address shown (the browser says hashChange false), while the screen holds the view that address
            // names: nothing to apply. (With a change not yet written to the address, the link is a different view.)
            // To another address, a link changes the fragment: history.pushState or replaceState never is one.
            const same = event.destination.url === window.location.href;
            if (same ? !behind() : !event.hashChange) return;
            reloadForLink(new URL(event.destination.url));
        });
    }
    // Without the Navigation API, and where it is not told of an address opened from outside the page (WebKit). Back and Forward land on
    // entries that carry the state this page wrote; a typed or pasted fragment has none. (A time window after the step is not safe: a
    // busy page can deliver this event much later.)
    window.addEventListener('hashchange', () => {
        const known = told === window.location.href;
        told = window.location.href;      // never older than the address: a step back is not told of everywhere either
        if (known || (history.state && history.state.azPage)) return;
        reloadForLink(window.location);
    });
}
