/**
 * Entry of the Agents button where agent connections are switched on and the server could not start them (templates/index.html loads
 * this instead of boot.js). No polling and no token: the button says so, and its dialog gives the server's reason and command.
 */
import { appUrl } from '../utils/app-url.js';
import { mountAgentsButton } from './button.js';
import { openDialog } from './modal.js';
import { CANNOT_START, cannotStartParts } from './cannot-start.js';

async function showCannotStart(doc = document) {
    if (doc.querySelector('meta[name="annzarro-stage"]')) return;
    const anchor = doc.getElementById('btn-open-link');
    if (!anchor) return;
    const response = await fetch(appUrl('/api/v1/agent/cannot-start'), { credentials: 'same-origin', cache: 'no-store' });
    if (!response.ok) return;
    const answer = await response.json();
    let showing = false;
    const open = () => {
        if (showing) return;
        showing = true;
        openDialog({ title: CANNOT_START, body: cannotStartParts(answer), footer: [], onHidden: () => { showing = false; } }).show();
    };
    const button = mountAgentsButton(anchor);
    button.onOpen(open);
    button.cannotStart();
    // File > Agents… of the desktop app's menu (desktop/electron/dataset-open.js)
    doc.addEventListener('annzarro:open-agents', (event) => { event.preventDefault(); open(); });
}

showCannotStart().catch((error) => console.warn('The Agents button could not be shown:', error));
