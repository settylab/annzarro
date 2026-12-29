/** The only place where the page scrolls the Agents panel by itself (tests/static/test_agents_stops_marked.py), so one look tells what moves the list under the user's hand. */
export function bring(el) {
    if (!el || !el.scrollIntoView) return;       // Node tests have no layout
    el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

const ROOM_PX = 8;       // chosen: the frame a browser draws round the focus is seen whole

/** What the browser scrolls to, a key's focus too, stands wholly below what stays above the list: `header` and the names of the parts, as high as they are now. */
export function keepRoomAbove(root, header, tablist) {
    if (typeof ResizeObserver === 'undefined') return;       // Node tests have no layout
    const fit = () => {
        if (root.hidden) return;
        const inset = parseFloat(getComputedStyle(root).paddingTop), top = header.offsetHeight - inset, end = top + tablist.offsetHeight;      // what sticks is placed from within the panel's own padding
        for (const [name, px] of [['--agents-head', top], ['--agents-tabs-end', end], ['--agents-above', end + inset + ROOM_PX]]) root.style.setProperty(name, `${px}px`);
    };
    const sized = new ResizeObserver(fit);
    sized.observe(header);
    sized.observe(tablist);
}

const GRACE_PX = 8;      // chosen: a mouse that lies there trembles

/** What the user does in the panel: once they have scrolled, moved or pressed there since a press, its answer scrolls nothing. They have gone on. */
export function createSight(root) {
    let acts = 0, pressed = 0, now = [0, 0], from = now;       // `now`, `from`: where the pointer is, and was at the last press
    const act = () => { acts += 1; };
    for (const type of ['wheel', 'touchmove', 'pointerdown', 'keydown']) root.addEventListener(type, act, { capture: true, passive: true });
    root.addEventListener('pointermove', (event) => {
        now = [event.clientX, event.clientY];
        if (Math.hypot(now[0] - from[0], now[1] - from[1]) > GRACE_PX) act();
    }, { capture: true, passive: true });
    root.addEventListener('click', (event) => {
        pressed = acts;
        from = event.detail ? [event.clientX, event.clientY] : now;      // a key's click has no place of its own
    }, true);
    return {
        now: () => acts,
        /** As it was at the user's last press here. */
        atPress: () => pressed,
        /** Bring `el` into sight, unless the user has done something here since `mark` (none: always). Returns whether it did. */
        bringSince(el, mark) {
            if (mark !== undefined && mark !== acts) return false;
            bring(el);
            return true;
        },
    };
}
