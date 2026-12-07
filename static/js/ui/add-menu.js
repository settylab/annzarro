/**
 * The "Add …" button with the menu that lists what can be added, each entry with where it reads from after its label: a Cell
 * Grouping's Add factor and a Venn's or UpSet's Add set are this one component, so the two look and behave alike.
 *
 * The button opens the menu, a pop-over menu (ui/popover.js) in the body-level layer, so a panel's scroll area or a later sibling can
 * neither clip nor cover it, and it flips above the button when there is no room below. Escape closes it and returns the focus to the
 * button, Up and Down move between the entries, Tab leaves it, a click anywhere outside the button and the menu closes it (the focus
 * stays where the click put it), and a choice closes it and calls `onPick(value)`. Nothing is created until the user chooses, and an
 * entry with no choice to make is not drawn. The surface carries the class `cgrp-add-menu` and `data-popover="add-menu"`.
 */

import { createPopover } from './popover.js';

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
    let content = null;      // the surface's body while the menu is open

    const button = el('button', { type: 'button', class: `btn btn-sm btn-outline-primary cgrp-add${className ? ` ${className}` : ''}`,
        aria: { haspopup: 'menu', expanded: 'false' }, on: { click: () => pop.toggle() } }, label);
    const element = el('div', { class: 'cgrp-add-wrap' }, button);

    function fill() {
        D.clear(content);
        for (const { value, label: text, source } of entries()) {
            content.appendChild(el('button', { type: 'button', role: 'menuitem', class: 'cgrp-add-item', data: { entry: value },
                on: { click: () => { pop.close('select'); onPick(value); } } }, text, source ? el('span', { class: 'cgrp-add-item__src', text: source }) : null));
        }
    }

    const pop = createPopover({ anchor: button, name: 'add-menu', title: String(label).replace(/\s*▾\s*$/, ''), menu: true, trigger: 'manual',
        render: (surface) => {
            content = surface;
            surface.classList.add('cgrp-add-menu');
            surface.addEventListener('keydown', (e) => { if (e.key === 'Tab') pop.close('other'); });
            fill();
        },
        onClose: () => { content = null; } });

    return {
        element, button,
        get menu() { return pop.surface; },
        close: () => pop.close('api'),
        paint: () => { if (content) fill(); },
        isOpen: () => pop.isOpen(),
        destroy: () => pop.destroy(),
        setDisabled(disabled, title = '') { button.disabled = !!disabled; button.title = disabled ? title : ''; }
    };
}
