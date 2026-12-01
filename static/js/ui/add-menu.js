/**
 * The "Add …" button with the menu that lists what can be added, each entry with where it reads from after its label: a Cell
 * Grouping's Add factor and a Venn's or UpSet's Add set are this one component, so the two look and behave alike.
 *
 * The button opens the menu; Escape closes it and returns the focus to the button, Up and Down move between the entries, Tab
 * leaves it, a click anywhere outside the button and the menu closes it (the focus stays where the click put it), and a choice
 * closes it and calls `onPick(value)`. The listener on the document exists only while the menu is open, and `destroy` takes it off. Nothing is created until the user chooses, and an entry with no
 * choice to make is not drawn.
 */

/**
 * @param {Object} opts
 * @param {Object} opts.D - the DOM builder (`el`, `clear`)
 * @param {string} opts.id - unique element ids of the menu
 * @param {string} opts.label - the button's words ("Add factor ▾")
 * @param {string} [opts.className] - more classes for the button (a test or a style finds it by them)
 * @param {() => Array<{value: string, label: string, source?: string}>} opts.entries - the entries, read each time the menu opens
 * @param {(value: string) => void} opts.onPick - the entry chosen
 * @returns {{element: HTMLElement, button: HTMLButtonElement, menu: HTMLElement, close: () => void, paint: () => void,
 *   isOpen: () => boolean, destroy: () => void, setDisabled: (disabled: boolean, title?: string) => void}}
 */
export function createAddMenu({ D, id, label, className = '', entries, onPick }) {
    const { el } = D;
    let open = false;
    /** A press outside the menu's wrap closes it; the focus is left to the click. */
    const outside = (e) => { if (!element.contains(e.target)) close(); };

    const button = el('button', { type: 'button', class: `btn btn-sm btn-outline-primary cgrp-add${className ? ` ${className}` : ''}`,
        aria: { haspopup: 'menu', expanded: 'false', controls: `cgrp-add-menu-${id}` }, on: { click: toggle } }, label);
    const menu = el('div', { class: 'cgrp-add-menu', id: `cgrp-add-menu-${id}`, role: 'menu', hidden: true, on: { keydown: onKey } });
    const element = el('div', { class: 'cgrp-add-wrap' }, button, menu);

    function toggle() {
        open = !open;
        paint();
        if (open) { const first = menu.querySelector('button:not(:disabled)'); if (first) first.focus(); }
    }

    function close() {
        if (!open) return;
        open = false;
        paint();
    }

    function onKey(e) {
        const items = [...menu.querySelectorAll('button:not(:disabled)')];
        const i = items.indexOf(document.activeElement);
        if (e.key === 'Escape') { close(); button.focus(); e.preventDefault(); e.stopPropagation(); }
        else if (e.key === 'ArrowDown') { (items[(i + 1) % items.length] || button).focus(); e.preventDefault(); }
        else if (e.key === 'ArrowUp') { (items[(i - 1 + items.length) % items.length] || button).focus(); e.preventDefault(); }
        else if (e.key === 'Tab') close();
    }

    function paint() {
        D.clear(menu);
        if (open) {
            for (const { value, label: text, source } of entries()) {
                menu.appendChild(el('button', { type: 'button', role: 'menuitem', class: 'cgrp-add-item', data: { entry: value },
                    on: { click: () => { close(); onPick(value); } } }, text, source ? el('span', { class: 'cgrp-add-item__src', text: source }) : null));
            }
        }
        menu.hidden = !open;
        document.removeEventListener('pointerdown', outside, true);
        if (open) document.addEventListener('pointerdown', outside, true);
        button.setAttribute('aria-expanded', open ? 'true' : 'false');
    }

    return {
        element, button, menu, close, paint,
        isOpen: () => open,
        destroy() { open = false; document.removeEventListener('pointerdown', outside, true); },
        setDisabled(disabled, title = '') { button.disabled = !!disabled; button.title = disabled ? title : ''; }
    };
}
