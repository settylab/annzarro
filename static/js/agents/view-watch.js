/**
 * @module agents/view-watch
 * Whether the view on screen is still the one a proposal came to. Only what the page knows counts: the same entry of the history, the same view but
 * for the values the page fills in itself (utils/url-history.js `withoutFilledIn`), and nothing on its way at either look (a link, a panel set, a
 * dataset or other cells being opened, an Undo). Whatever else is found, the view may be another one, and the proposal waits for the user.
 */

const ACTS = ['pointerdown', 'touchstart', 'keydown', 'wheel', 'input', 'drop', 'popstate'];

/**
 * @param {object} env
 * @param {EventTarget} env.target - where the user's acts are heard (the page's window)
 * @param {() => ({view: string, position: number, still: boolean})} env.view - the view on screen as one text, its history entry, and whether nothing is
 *   on its way (app/proposal-host.js `seen`); an empty text: not known, as before the panels stand
 */
export function createViewWatch({ target, view }) {
    let acts = 0;
    let held = null;
    let changes = 0;
    for (const name of ACTS) target.addEventListener(name, () => { acts += 1; }, { capture: true, passive: true });
    const look = () => ({ ...view(), acts });
    const same = (from, to = look()) => from.still && to.still && from.position === to.position && from.view === to.view;
    return {
        /** The view now, for the questions below. */
        look,
        /** Whether the page knows that the view is the one of the look `from`. */
        same,
        /** The same, and the user did nothing since: what they typed last may not have reached the view yet. */
        untouched(from) { const now = look(); return same(from, now) && from.acts === now.acts; },
        /** Whether the user did nothing and the view is the same, asked while the page itself is opening one: where it stands in the history says nothing then. */
        undisturbed(from) { const now = look(); return from.view === now.view && from.acts === now.acts; },
        /** The look after an agent's own change that began at `stood`. What the user did meanwhile is not the agent's: the view is then not known. */
        applied(stood) { const now = look(); return { ...now, still: stood.acts === now.acts }; },
        /** Whether another view is on screen than at the look `from`: what a card says. A look before the panels stood takes the first view that is known. */
        differs(from) { const now = view().view; if (!from.view) from.view = now; return now !== from.view; },
        /** A number that grows when the view changes: what is drawn from a comparison with the view holds as long as it stays. */
        count() {
            const now = view().view;
            if (held !== null && held !== now) changes += 1;
            held = now;
            return changes;
        },
    };
}
