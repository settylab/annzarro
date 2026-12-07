/**
 * What a panel move shows: ONE rounded rectangle that morphs between drop zones (its position by transform,
 * its size by width and height, 120 to 160 ms, see .az-drop-preview in styles.css), a small chip with the
 * panel's title that follows the pointer,. `announce` says in words what the rectangle shows.
 *
 * The rectangle is one element for the whole move, never made again per zone: a new element has no earlier
 * position to ease from. It is a child of the body, not of any panel (panels clip, and a child of a plot's
 * container would wake its observers). It never takes the pointer.
 */

const HIDE_DELAY_MS = 100;   // the rectangle stays this long after the pointer leaves every zone: no flicker between zones

let _live = null;

/**
 * Say something to a screen reader: one polite live region, made once and kept (a region made together with its
 * first words is not always read).
 * @param {string} text
 */
export function announce(text) {
    if (!_live || !document.body.contains(_live)) {
        _live = document.createElement('div');
        _live.className = 'visually-hidden az-move-status';
        _live.setAttribute('role', 'status');
        _live.setAttribute('aria-live', 'polite');
        document.body.append(_live);
    }
    _live.textContent = text;
}

/**
 * @param {Document} [doc]
 * @returns {{show: Function, hide: Function, chip: Function, destroy: Function, element: HTMLElement}}
 */
export function createDropPreview(doc = document) {
    const el = doc.createElement('div');
    el.className = 'az-drop-preview az-no-anim';
    el.setAttribute('aria-hidden', 'true');
    el.dataset.state = 'hidden';
    const chipEl = doc.createElement('div');
    chipEl.className = 'az-move-chip';
    chipEl.setAttribute('aria-hidden', 'true');
    chipEl.hidden = true;
    doc.body.append(el, chipEl);

    let timer = null;
    let shown = false;

    function place(rect, bar) {
        el.style.transform = `translate(${Math.round(rect.left)}px, ${Math.round(rect.top)}px)`;
        el.style.width = `${Math.round(rect.width)}px`;
        el.style.height = `${Math.round(rect.height)}px`;
        el.classList.toggle('is-bar', !!bar);
    }

    return {
        element: el,
        /**
         * Show the rectangle over a rectangle of the viewport. From hidden it appears there, from another
         * zone it morphs.
         * @param {{left: number, top: number, width: number, height: number}} rect
         * @param {{bar?: boolean, key?: string}} [options] - bar: a new row (thin, fully rounded)
         */
        show(rect, { bar = false, key = '' } = {}) {
            clearTimeout(timer);
            timer = null;
            if (!shown) {
                el.classList.add('az-no-anim');
                place(rect, bar);
                void el.offsetWidth;   // settle at the first place; the next change eases
                el.classList.remove('az-no-anim');
                el.classList.add('is-shown');
                shown = true;
            } else {
                place(rect, bar);
            }
            el.dataset.state = 'shown';
            el.dataset.zone = key;
        },
        /** Hide it, after the short delay (at once with `now`). */
        hide({ now = false } = {}) {
            if (!shown) return;
            clearTimeout(timer);
            const done = () => {
                timer = null;
                shown = false;
                el.classList.remove('is-shown');
                el.classList.add('az-no-anim');
                el.dataset.state = 'hidden';
                delete el.dataset.zone;
            };
            if (now) done();
            else timer = setTimeout(done, HIDE_DELAY_MS);
        },
        /** The chip with the panel's title: shown at a point of the viewport, hidden with null. */
        chip(title, at) {
            if (!at) { chipEl.hidden = true; return; }
            chipEl.textContent = title;
            chipEl.hidden = false;
            chipEl.style.transform = `translate(${Math.round(at.x + 14)}px, ${Math.round(at.y + 14)}px)`;
        },
        destroy() {
            clearTimeout(timer);
            el.remove();
            chipEl.remove();
        }
    };
}
