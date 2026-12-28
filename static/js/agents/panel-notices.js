/**
 * Where the page's notices stand while the Agents panel is open: never over it, for Lock, Pause all and Revoke all are in it, and a notice stays as
 * long as the pointer is on it. Beside the panel where the window has the room; else at the lower edge, and the panel ends above them: its head stays where
 * it is. In both they end above a preview's bar, whose Discard is a stop too. In a low window (panel.js setTop) the panel itself ends above that bar.
 */
const BESIDE = '(min-width: 43rem)';      // chosen: the panel's 26 and 17 for a notice; agents.css has the same
const LEAST_PX = 80;                      // chosen: so much of the notices shows in the lowest window; they scroll

export function createNoticesAside(root) {
    const notices = document.getElementById('notification-container');
    if (typeof ResizeObserver === 'undefined' || !notices) return () => {};      // Node tests have no layout
    /** `px` false: nothing to set, the style's own value holds. */
    const set = (name, px) => (px === false ? document.body.style.removeProperty(name) : document.body.style.setProperty(name, `${Math.round(px)}px`));
    const watched = new Set();

    /** What stands at the lower edge already: a preview's bar, the notice of an agent. */
    const below = () => ['agents-preview-bar', 'agents-notices'].map((id) => document.getElementById(id)).filter(Boolean);

    /** As much of the panel as shows its stops: down to the row with Revoke all, whatever stands above that, and the lines at its lower end. */
    function stops() {
        const row = root.querySelector('.agents-foot').getBoundingClientRect();
        return row.bottom - root.getBoundingClientRect().top + root.scrollTop + root.querySelector('.agents-below').offsetHeight + 8;
    }

    function fit() {
        for (const el of [...root.children, ...below()]) if (!watched.has(el)) { watched.add(el); sizes.observe(el); }
        const shown = !root.hidden && notices.childElementCount > 0, under = shown && !globalThis.matchMedia(BESIDE).matches;
        const from = below().map((el) => el.getBoundingClientRect()).filter((box) => box.height).reduce((most, box) => Math.max(most, innerHeight - box.top), 0);
        set('--agents-notices-from', shown && from);
        set('--agents-notices-most', under && Math.max(LEAST_PX, innerHeight - from - root.getBoundingClientRect().top - stops()));
        const overBar = !root.hidden && root.dataset.low !== undefined && !!document.getElementById('agents-preview-bar');
        set('--agents-ends', under ? innerHeight - notices.getBoundingClientRect().top : overBar && from);
    }
    const sizes = new ResizeObserver(fit);
    const comes = new MutationObserver(fit);      // the bar and the agents' notices are made when they are needed

    /** The panel opens or closes. */
    return (open) => {
        sizes.disconnect();
        comes.disconnect();
        watched.clear();
        removeEventListener('resize', fit);
        if (open) {
            sizes.observe(notices);
            comes.observe(document.body, { childList: true });
            comes.observe(notices, { childList: true });
            addEventListener('resize', fit);
        }
        fit();
    };
}
