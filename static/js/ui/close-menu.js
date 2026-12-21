/**
 * The menu behind the X of a panel: Close, and Close and delete (panels-groups-083.md 2.2). A click on the X closes as it always did;
 * holding it for 600 ms, a right-click, Shift+F10 or Shift+W open this menu. A panel other panels use asks first.
 */
import { createPopover } from './popover.js';
import { attachHoldMenu, endHold } from './hold-menu.js';
import { usersOf } from '../utils/panel-references.js';
import { deleteInUseText, usedByCountText } from '../utils/panel-users.js';
import { noticeDeleted } from '../utils/panel-delete-notice.js';

function item(text, sub, extra = '') {
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('role', 'menuitem');
    b.className = `tile-close-menu__item ${extra}`.trim();
    const t = document.createElement('span');
    t.textContent = text;
    const s = document.createElement('span');
    s.className = 'az-menu-sub';
    s.textContent = sub;
    b.append(t, s);
    return b;
}

/**
 * @param {HTMLElement} button - the X
 * @param {string} id - the panel's id
 * @param {{close: () => void}} hooks - close the panel and keep it
 * @returns {() => void} detach
 */
export function attachCloseMenu(button, id, { close }) {
    let chosen = null;
    let pop = null;
    const panel = () => window.PanelManager.getPanel(id);
    const title = () => { const p = panel(); return p ? p.getTitle() : id; };
    pop = createPopover({
        anchor: button, name: 'tile-close-menu', title: 'Close', menu: true, trigger: 'manual',
        render: (body) => {
            chosen = null;
            const users = usersOf(id);
            const keep = item('Close', 'kept under Current panels');
            const del = item('Close and delete', users.length ? usedByCountText(users) : 'removed for good', 'tile-close-menu__danger');
            keep.addEventListener('click', () => { chosen = close; });
            del.addEventListener('click', (e) => {
                if (users.length) {
                    // in use: the question replaces the body; Delete and Cancel are plain buttons, so the menu does not close
                    e.stopPropagation();
                    body.replaceChildren();
                    const q = document.createElement('div');
                    q.className = 'tile-close-menu__question';
                    q.setAttribute('role', 'status');
                    q.textContent = deleteInUseText(title(), users);
                    const row = document.createElement('div');
                    row.className = 'tile-close-menu__buttons';
                    const yes = document.createElement('button');
                    yes.type = 'button'; yes.className = 'btn btn-sm btn-danger tile-close-menu__delete'; yes.textContent = 'Delete';
                    const no = document.createElement('button');
                    no.type = 'button'; no.className = 'btn btn-sm btn-outline-secondary tile-close-menu__cancel'; no.textContent = 'Cancel';
                    yes.addEventListener('click', () => { chosen = remove; pop.close(); });
                    no.addEventListener('click', () => pop.close());
                    row.append(yes, no);
                    body.append(q, row);
                    pop.update();
                    no.focus();
                    return;
                }
                chosen = remove;
            });
            body.append(keep, del);
        },
        onClose: (reason) => {
            endHold(button);
            const act = chosen; chosen = null;
            if (act && (reason === 'select' || reason === 'api')) act();
        }
    });
    function remove() {
        const gone = window.PanelManager.deletePanel(id);
        if (gone) noticeDeleted([gone], 'closed');
    }
    const detach = attachHoldMenu(button, { open: () => pop.open(), isOpen: () => pop.isOpen() });
    return () => { detach(); pop.destroy(); };
}
