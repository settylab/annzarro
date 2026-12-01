/**
 * The page's "panels changed" notice (`annzarro:panels-changed`), sent by a source that knows the menus and plot titles must be
 * built again (a grouping's names arrived or changed, a layer's kind is known).
 *
 * A listener of the notice may itself cause one: it checks the sources, which tell their consumers, one of which sends the notice
 * again. With nothing changed the second notice ends the chain, but a source whose answer is a new object at every ask makes it
 * endless, and the page hangs inside one call (a stack overflow, then nothing). So a notice sent while one is going out is not sent
 * at once: it is remembered, and goes out when the first is done, at most a few rounds. A chain that settles gives the same result as
 * before, in the same order; one that never settles ends after the rounds.
 */

/** The rounds a chain of notices may go on for: a real change settles in one or two. */
// export-unused-ok: the Node test holds the number
export const MAX_ROUNDS = 4;

let _sending = false;
let _again = false;

/** Tell the page its panels changed. */
export function announcePanelsChanged() {
    if (typeof document === 'undefined') return;
    if (_sending) { _again = true; return; }
    _sending = true;
    try {
        for (let round = 0; round < MAX_ROUNDS; round++) {
            _again = false;
            document.dispatchEvent(new CustomEvent('annzarro:panels-changed'));
            if (!_again) break;
        }
    } finally {
        _sending = false;
        _again = false;
    }
}
