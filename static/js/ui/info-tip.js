/**
 * The info flyout of the app (aggregation-hover-082.md 3.3, palette-info-085): a small panel of words that stands beside an
 * element and says what it is. The method menu and the palette and color map pickers use it; it knows no menu, only the
 * element it describes and the content it is given.
 *
 * `content` is `{name, lines}`; a line is `{text, kind?}` with kind `muted`, `code` or `warn`. The flyout is one
 * `div.az-info-tip[role=tooltip]` in the document body with the id the caller gives (the caller owns the `aria-describedby`
 * that points at a hidden copy of the text), and it never takes the pointer. A target's native `title` is set aside while
 * the flyout shows, so there is one tooltip, and put back when it goes. It goes with its element: removed or hidden, too.
 *
 * When it shows (`bind`): 300 ms after the pointer rests on the target; at once when the target takes the focus (if the
 * caller's `focusShows()` says so); after a 500 ms press on touch, which also sets a flag that the target's click handler
 * reads (`consumePress()`) to skip the choice. With `warm`, moving from one bound target to the next within 400 ms shows
 * the next at once, so walking down a list reads as one panel that follows the row. Timers and clock are parameters so a
 * Node test drives them without real time.
 */

/** The delays of the flyout: a pointer must rest 300 ms, a touch must stay 500 ms; a warm flyout carries over 400 ms. */
// export-unused-ok: the Node test (info-tip.test.mjs) reads the delays
export const TIP_DELAYS = Object.freeze({ hover: 300, press: 500, warm: 400 });

const defaultTimers = () => ({ set: (fn, ms) => globalThis.setTimeout(fn, ms), clear: (id) => globalThis.clearTimeout(id) });

/**
 * @param {Object} o
 * @param {string} o.id - the flyout's element id
 * @param {{set: Function, clear: Function}} [o.timers]
 * @param {() => number} [o.now] - the clock of the warm window
 * @param {boolean} [o.warm]
 * @param {string} [o.className] - an extra class on the element (a test hook of a caller)
 */
export function createInfoTip({ id, timers = defaultTimers(), now = () => Date.now(), warm = false, className = '' }) {
    let tip = null;                 // the flyout element while shown
    let tipFor = null;              // the element it describes
    let timer = null;
    let heldTitle = null;           // [element, title]
    let watch = null;               // while shown: tells when the element it describes is removed or hidden
    let hiddenAt = -Infinity;       // when the flyout last went: a warm one carries over from it

    const gone = (el) => !!el.getClientRects && el.getClientRects().length === 0;      // removed, or not displayed
    const stopTimer = () => { if (timer !== null) { timers.clear(timer); timer = null; } };

    function hide() {
        stopTimer();
        if (watch) { watch.disconnect(); watch = null; }
        if (tip) { tip.remove(); tip = null; hiddenAt = now(); }
        if (heldTitle) { heldTitle[0].setAttribute('title', heldTitle[1]); heldTitle = null; }
        tipFor = null;
    }

    function fill(content) {
        const name = document.createElement('div');
        name.className = 'az-info-tip__name';
        name.textContent = content.name;
        const lines = (content.lines || []).filter((l) => l && l.text).map((l) => {
            const line = document.createElement(l.kind === 'code' ? 'code' : 'div');
            line.className = `az-info-tip__line${l.kind ? ` az-info-tip__line--${l.kind}` : ''}`;
            line.textContent = l.text;
            return line;
        });
        tip.replaceChildren(name, ...lines);
    }

    /** Beside `beside` on the right, on the left when the right has no room, level with the target; with no room on either
     *  side (a narrow sheet), under the target at the full width; with no `beside`, under the target. */
    function place(target, beside) {
        const view = { w: document.documentElement.clientWidth, h: document.documentElement.clientHeight };
        tip.style.width = '';
        const r = (beside || target).getBoundingClientRect();
        const t = tip.getBoundingClientRect();
        const t0 = target.getBoundingClientRect();
        let left;
        let top;
        if (beside) {
            left = r.right + 6;
            if (left + t.width > view.w - 4) left = r.left - t.width - 6;
            if (left < 4) {
                tip.style.width = `${Math.max(0, view.w - 8)}px`;
                left = 4;
                top = t0.bottom + 4;
            } else {
                top = t0.top;
            }
        } else {
            left = r.left;
            top = r.bottom + 4;
        }
        const h = tip.getBoundingClientRect();
        tip.style.left = `${Math.max(4, Math.min(left, view.w - h.width - 4))}px`;
        tip.style.top = `${Math.max(4, Math.min(top, view.h - h.height - 4))}px`;
    }

    function show(target, content, beside = null) {
        if (!content || gone(target)) return;
        if (tipFor === target && tip) return;
        if (heldTitle) { heldTitle[0].setAttribute('title', heldTitle[1]); heldTitle = null; }
        if (!tip) {
            tip = document.createElement('div');
            tip.className = `az-info-tip${className ? ` ${className}` : ''}`;
            tip.setAttribute('role', 'tooltip');
            tip.id = id;
            document.body.appendChild(tip);
        }
        fill(content);
        tip.dataset.infoFor = target.dataset && target.dataset.value !== undefined ? target.dataset.value : '';
        tipFor = target;
        const title = target.getAttribute('title');
        if (title) { heldTitle = [target, title]; target.removeAttribute('title'); }
        place(target, beside);
        // A list or pop-over closed under a resting pointer sends no `mouseleave` and no `blur`: the element's box does tell
        if (watch) watch.disconnect();
        if (globalThis.ResizeObserver) {
            watch = new globalThis.ResizeObserver(() => { if (gone(target)) hide(); });
            watch.observe(target);
        }
    }

    /** `show` after the hover delay (at once inside the warm window of a warm flyout). */
    function later(target, content, beside = null, guard = null) {
        stopTimer();
        if (warm && (tip || now() - hiddenAt < TIP_DELAYS.warm)) { show(target, content, beside); return; }
        timer = timers.set(() => { timer = null; if (!guard || guard()) show(target, content, beside); }, TIP_DELAYS.hover);
    }

    /**
     * Wire one element. `content()` and `beside()` are asked when the flyout is about to show; a null content shows nothing.
     * @param {Element} target
     * @param {Object} o
     * @param {() => (Object|null)} o.content
     * @param {() => (Element|null)} [o.beside]
     * @param {() => boolean} [o.focusShows] - whether a focus shows it at once (default: yes)
     * @param {() => boolean} [o.hoverShows] - whether a resting pointer shows it (default: yes)
     * @returns {{unbind: () => void, consumePress: () => boolean}} `consumePress`: whether a long press just showed the flyout (read once by the click handler)
     */
    function bind(target, { content, beside = () => null, focusShows = () => true, hoverShows = () => true }) {
        let press = null;           // {timer, fired}
        let fired = false;
        const on = (type, fn) => { target.addEventListener(type, fn); return () => target.removeEventListener(type, fn); };
        const endPress = () => { if (press && press.timer !== null) { timers.clear(press.timer); press.timer = null; } };
        const offs = [
            on('focus', () => { if (focusShows()) show(target, content(), beside()); }),
            on('blur', () => { if (tipFor === target) hide(); }),
            on('mouseenter', () => { if (hoverShows()) later(target, content(), beside(), hoverShows); }),
            on('mouseleave', () => { stopTimer(); if (tipFor === target) hide(); }),
            on('pointerdown', (e) => {
                if (e.pointerType !== 'touch') return;
                fired = false;
                press = { timer: timers.set(() => { press.timer = null; fired = true; show(target, content(), beside()); }, TIP_DELAYS.press) };
            }),
            on('pointerup', endPress),
            on('pointercancel', endPress)
        ];
        return {
            unbind: () => { endPress(); offs.forEach((off) => off()); if (tipFor === target) hide(); },
            consumePress: () => { const f = fired; fired = false; return f; }
        };
    }

    return { show, later, hide, cancel: stopTimer, element: () => tip, isFor: (target) => tipFor === target, bind };
}
