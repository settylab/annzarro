/**
 * A dialog of the Agents interface on Bootstrap's modal (focus trap, Escape, focus back on close), built from parts, never from markup.
 */
import { h } from './dom.js';

let seq = 0;

/**
 * @param {{title: string, body: Node[], footer: Node[], onHidden?: () => void}} spec
 * @returns {{el: HTMLElement, show: () => void, hide: () => void, setError: (text: string) => void}}
 */
export function openDialog({ title, body, footer, onHidden = () => {} }) {
    const id = `agents-dialog-${++seq}`;
    const error = h('div', { class: 'small text-danger mt-2', attrs: { role: 'alert' } });
    const el = h('div', { class: 'modal fade agents-dialog', attrs: { tabindex: '-1', 'aria-labelledby': `${id}-title`, 'aria-hidden': 'true' }, data: { agentsDialog: '1' } },
        h('div', { class: 'modal-dialog' },
            h('div', { class: 'modal-content' },
                h('div', { class: 'modal-header' },
                    h('h2', { class: 'modal-title fs-5', text: title, attrs: { id: `${id}-title` } }),
                    h('button', { class: 'btn-close', attrs: { type: 'button', 'data-bs-dismiss': 'modal', 'aria-label': 'Close' } })),
                h('div', { class: 'modal-body' }, ...body, error),
                h('div', { class: 'modal-footer' }, ...footer))));
    document.body.appendChild(el);
    const modal = new globalThis.bootstrap.Modal(el);
    el.addEventListener('hidden.bs.modal', () => { modal.dispose(); el.remove(); onHidden(); });
    return { el, show: () => modal.show(), hide: () => modal.hide(), setError: (text) => { error.textContent = text; } };
}
