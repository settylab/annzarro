/**
 * A dialog of the Agents interface on Bootstrap's modal (focus trap, Escape, focus back on close), built from parts, never from markup.
 */
import { afterAwake } from './awake.js';
import { h } from './dom.js';
import { STILL_MS } from './press-guard.js';

let seq = 0;
const open = new Set();        // how to close each dialog that is shown

/** The page was locked: what is being asked cannot be answered any more. The unlock dialog stays (`stays`). */
export function closeQuestions() {
    for (const close of [...open]) close();
}

/**
 * @param {{title: string, body: Node[], footer: Node[], onHidden?: () => void, stays?: boolean, atOnce?: boolean}} spec `atOnce`: it gives no agent anything, and
 * answers as soon as it is there
 * @returns {{el: HTMLElement, show: () => void, hide: () => void, setError: (text: string) => void}}
 */
export function openDialog({ title, body, footer, onHidden = () => {}, stays = false, atOnce = false }) {
    const id = `agents-dialog-${++seq}`;
    // In a low window the question goes on below its edge: said there until its last row of buttons is in sight (`end`), for the eye alone (the keyboard and a screen reader get there by themselves).
    // It takes a press itself, so that none falls through it onto what it hides
    const more = h('div', { class: 'agents-more', attrs: { hidden: true, 'aria-hidden': 'true' } }, h('span', { text: 'More below' }));
    const end = h('div', { class: 'agents-end' });
    const inSight = globalThis.IntersectionObserver ? new IntersectionObserver((seen) => { more.hidden = seen.at(-1).isIntersecting; }) : null;
    const error = h('div', { class: 'small text-danger mt-2', attrs: { role: 'alert' } });
    const el = h('div', { class: 'modal fade agents-dialog', attrs: { tabindex: '-1', 'aria-labelledby': `${id}-title`, 'aria-hidden': 'true' }, data: { agentsDialog: '1' } },
        h('div', { class: 'modal-dialog' },
            h('div', { class: 'modal-content' },
                h('div', { class: 'modal-header' },
                    h('h2', { class: 'modal-title fs-5', text: title, attrs: { id: `${id}-title` } }),
                    h('button', { class: 'btn-close', attrs: { type: 'button', 'data-bs-dismiss': 'modal', 'aria-label': 'Close' } })),
                h('div', { class: 'modal-body' }, ...body, error),
                h('div', { class: 'modal-footer' }, ...footer), end)), more);
    const modal = new globalThis.bootstrap.Modal(el);
    document.body.appendChild(el);
    let opener = null;
    // An answer counts only while the dialog is fully open: the first one closes it, and no button or key answers while it fades in or out, nor before it
    // has stood its time: the hand that opened it may press once more at the same place, and where nothing fades it is there at once
    let answers = false, faded = false, stood = atOnce, begun = false;
    const ready = () => { answers = faded && stood; el.toggleAttribute?.('data-answers', answers); };
    let over = false;          // closed by a lock; Bootstrap refuses to hide a dialog that is still fading in, so that one goes once it is there
    const close = () => { over = true; modal.hide(); };
    el.addEventListener('shown.bs.modal', () => { if (over) modal.hide(); else { faded = true; ready(); inSight?.observe(end); } });
    el.addEventListener('hide.bs.modal', (event) => {
        faded = false;
        ready();
        Promise.resolve().then(() => { if (event.defaultPrevented) { faded = true; ready(); } });      // a close that was refused: still open
    });
    el.addEventListener('pointerdown', () => { begun = answers; }, true);
    for (const type of ['click', 'keydown']) {
        el.addEventListener(type, (event) => {
            const typed = type === 'keydown' && faded && event.target?.tagName === 'INPUT' && event.target.type === 'text';      // no hand falls into a field by chance
            if (typed || (answers && (type !== 'click' || !event.detail || begun)) || (type === 'keydown' && event.key !== 'Enter' && event.key !== ' ')) return;
            event.preventDefault();
            event.stopImmediatePropagation();
        }, true);
    }
    el.addEventListener('hidden.bs.modal', () => {
        open.delete(close);
        inSight?.disconnect();
        modal.dispose();
        el.remove();
        // back to the control that opened the dialog, or to the one a repaint put in its place
        const key = opener && opener.dataset && opener.dataset.focusKey;
        const again = opener && document.body.contains(opener) ? opener : key && document.querySelector(`[data-focus-key="${key}"]`);
        const button = over && document.getElementById('btn-agents');        // the panel with the opener is closed too
        if (button) button.focus({ preventScroll: true });
        else if (again && again.focus) again.focus({ preventScroll: true });
        onHidden();
    });
    return { el, show: () => { opener = document.activeElement; if (!stays) open.add(close); afterAwake(STILL_MS, () => { stood = true; ready(); }); modal.show(); }, hide: () => modal.hide(), setError: (text) => { error.textContent = text; } };
}
