/**
 * The "more" button of a narrow panel header: below about 220 px the buttons that split the panel and fold its controls
 * give way to this one, so the title and the grip keep their room (static/css/panel-move.css). It opens a menu that does
 * what the hidden buttons do, by clicking them, so there is one place that knows how to split or fold.
 *
 * One delegated listener: every panel, however it was built, has the button.
 */
import { createPopover } from './popover.js';

const ENTRIES = [
    ['.tile-split-h', () => 'Split side by side'],
    ['.tile-split-v', () => 'Split top and bottom'],
    ['.tile-toggle-controls', (button) => button.title || 'Toggle Controls']
];

/** Listen for clicks on any panel's "more" button. Once. */
export function installTileMoreMenu() {
    document.addEventListener('click', (event) => {
        const anchor = event.target instanceof Element ? event.target.closest('.tile-more') : null;
        if (!anchor || anchor.dataset.open === 'true') return;
        const tile = anchor.closest('.tile');
        if (!tile) return;
        let chosen = null;
        const pop = createPopover({
            anchor, name: 'tile-more-menu', title: 'Panel', menu: true, trigger: 'manual',
            render: (body) => {
                chosen = null;
                for (const [selector, label] of ENTRIES) {
                    const button = tile.querySelector(selector);
                    if (!button) continue;
                    const item = document.createElement('button');
                    item.type = 'button';
                    item.setAttribute('role', 'menuitem');
                    item.className = 'tile-more-menu__item';
                    item.textContent = label(button);
                    item.addEventListener('click', () => { chosen = button; });
                    body.append(item);
                }
            },
            onClose: (reason) => {
                anchor.dataset.open = 'false';
                const button = chosen;
                chosen = null;
                pop.destroy();
                if (button && reason === 'select') button.click();
            }
        });
        anchor.dataset.open = 'true';
        pop.open();
    });
}
