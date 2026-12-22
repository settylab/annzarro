/**
 * The editor of a list of strings in the Settings tab (admin/policy-widgets.js): hosts and paths.
 */
import { h } from './dom.js';

/**
 * Editor for a list of strings (hosts, paths).
 * @param {string[]} values
 * @param {function(string[]): void} commit
 * @param {Object} opts - {disabled, placeholder, mono}
 */
export function listEditor(values, commit, { disabled, placeholder }) {
    const current = Array.isArray(values) ? values.slice() : [];
    const list = h('ul', { class: 'list-unstyled mb-1 policy-list' }, current.map((v, i) => h('li', { class: 'd-flex align-items-center gap-2' },
        h('code', { text: v }),
        disabled ? null : h('button', {
            type: 'button', class: 'btn btn-sm btn-link text-danger p-0', 'aria-label': `Remove ${v}`, title: 'Remove',
            onclick: () => commit(current.filter((_, j) => j !== i)),
        }, h('i', { class: 'fas fa-times', 'aria-hidden': 'true' })))));
    if (disabled) return h('div', null, current.length ? list : h('span', { class: 'text-muted', text: 'none' }));
    const input = h('input', { type: 'text', class: 'form-control form-control-sm', placeholder, 'aria-label': 'Add an entry', oninput: () => input.toggleAttribute('data-unsaved', input.value.trim() !== '') });
    const add = () => {
        const v = input.value.trim();
        if (v && !current.includes(v)) commit([...current, v]);
    };
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); input.blur(); add(); }
    });
    return h('div', null, list, h('div', { class: 'input-group input-group-sm' }, input,
        h('button', { type: 'button', class: 'btn btn-outline-secondary', text: 'Add', onclick: add })));
}
