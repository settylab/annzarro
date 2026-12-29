/**
 * The rows of "Connected agents" while the user's hand is at them: no Pause, Resume or Revoke changes its place by a press on another one, or by news of the
 * server. What a row says above its buttons keeps the height it had, and longer text is cut until the hand goes or clicks in it; a row that goes leaves its place empty, a new one comes last.
 */
import { h } from './dom.js';
import { HAND_MS, handAt } from './hand.js';
import { ROOM } from './press-guard.js';

/** With its parts of a pixel: held at less, the end cuts the scrolling back by them, and each row takes the next ones up. */
const high = (el) => el.getBoundingClientRect().height;

/**
 * `box`, the panel's content, never gets shorter than the place the user has scrolled to needs, not even for the moment of a drawing: the browser would cut
 * that place back, and all rows would slide. What is empty at the end by it goes as they scroll up.
 */
export function createKeptEnd(root, box) {
    const laidOut = () => typeof ResizeObserver !== 'undefined' && root.clientHeight > 0;      // Node tests have no layout
    const fit = () => {
        // what lies below the user's place, less the pixel by which the browser rounds
        if (laidOut()) box.style.minHeight = root.scrollTop > 0 ? `${high(box) - Math.max(0, root.scrollHeight - root.clientHeight - root.scrollTop - 1)}px` : '';
    };
    root.addEventListener('scroll', () => { fit(); root.dispatchEvent(new Event(ROOM)); }, { passive: true });
    return {
        fit,
        /** Before a drawing: as high as it is. */
        hold() { if (laidOut()) box.style.minHeight = `${high(box)}px`; },
        /** Another part is shown, with an end of its own. */
        forget() { box.style.minHeight = ''; },
    };
}

/**
 * @param {HTMLElement} host - the section that `keep` draws anew, a heading first
 * @param {HTMLElement[]} beside - where the stops for all agents are: a press there changes every row, and is the same hand
 * @param {HTMLElement} root - what scrolls them
 */
export function createRowPlaces(host, beside, root) {
    let timer = null;
    const near = handAt(host, beside);
    const idOf = (el) => el.dataset.grant || el.dataset.gone;       // a place that is empty is no row: neither the focus nor a sentence goes there
    const rows = () => [...host.children].filter(idOf);
    const textOf = (row) => row.querySelector('.agents-row-text');
    const hold = (text, height) => { text.style.height = height; text.toggleAttribute('data-cut', text.scrollHeight > text.clientHeight + 1); };
    /** A text that was built anew stands at its first line: no key falls on a control below its edge, where nobody sees it. */
    const showFocus = (text) => { const over = text.contains(document.activeElement) ? document.activeElement.getBoundingClientRect().bottom + 4 - text.getBoundingClientRect().bottom : 0; if (over > 0) text.scrollTop += over; };
    /** The row is as high as what it says. */
    const letGo = (row) => { row.style.minHeight = ''; hold(textOf(row), ''); };

    function settle() {
        clearTimeout(timer);
        if (near()) timer = setTimeout(settle, HAND_MS / 8);
        else {
            root.style.overflowAnchor = '';
            for (const row of rows()) if (row.dataset.gone) row.remove(); else letGo(row);
        }
    }
    // what the user opens or chooses in the text of a row has the room it needs, at once
    host.addEventListener('click', (event) => { const row = rows().find((el) => el.contains(event.target)); if (row?.dataset.grant && !event.target.closest('[data-focus-key^="pause-"]')) letGo(row); }, true);

    return {
        /** Let `paint` draw the rows. */
        keep(paint) {
            if (typeof ResizeObserver === 'undefined') { paint(); return; }       // Node tests have no layout
            const were = near() ? rows().map((el) => ({ el, height: `${high(el)}px`, text: textOf(el) && high(textOf(el)) })) : [];
            // the rows are gone for a moment, and one drawn anew is shorter: some browsers scroll the list after that, and not back
            root.style.overflowAnchor = 'none';
            paint();
            if (!were.length || were[0].el.parentNode === host) { settle(); return; }      // nothing to hold, or no row was drawn: the browser still has to get its anchor back
            let above = host.firstElementChild;
            for (const { el, height, text } of were) {
                let row = rows().find((now) => idOf(now) === idOf(el));
                if (!row) {
                    row = h('div', { class: 'agents-row-gone', data: { gone: idOf(el) } });
                    row.style.height = height;
                    above.after(row);
                } else if (text) {
                    row.style.minHeight = height;
                    hold(textOf(row), `${text}px`);
                    showFocus(textOf(row));
                }
                while (above.nextElementSibling !== row) host.append(above.nextElementSibling);      // a new one; the row itself is not moved, for it may have the focus
                above = row;
            }
            settle();
        },
    };
}
