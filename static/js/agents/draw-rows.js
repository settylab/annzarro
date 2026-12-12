/**
 * What each row of the drawing status says, apart from the DOM (so the rule is tested without a browser). The agent's name and a plot's title are
 * agent text: collapsed to one line and cut here, and shown only as text by the caller.
 */
import { kindLabel } from './panel-kinds.js';

const clip = (text, max) => { const t = String(text == null ? '' : text).replace(/\s+/g, ' ').trim(); return t.length > max ? `${t.slice(0, max - 1)}…` : t; };

/**
 * @param {object[]} renders
 * @param {(id: string) => boolean} holding - whether this page holds the request
 * @returns {{id: string, text: string, drawNow: boolean}[]}
 */
export function statusRows(renders, holding) {
    return (renders || []).filter((r) => r.status === 'drawing' || r.status === 'waiting_idle').map((r) => {
        const total = Math.max(1, Number(r.total) || 1);
        const title = r.current ? clip(r.current.title, 60) : '';
        const type = r.current && (r.current.type || ((r.panels || []).find((p) => p.id === r.current.panel) || {}).type);
        const where = r.current ? ` ${kindLabel(type)}${title ? ` “${title}”` : ''} (${Math.min(total, Math.max(1, Number(r.current.index) || 1))} of ${total})` : '';
        return r.status === 'waiting_idle'
            ? { id: r.id, text: 'Waiting until you pause', drawNow: !!holding(r.id) }
            : { id: r.id, text: `Drawing for ${clip(r.agent, 40)}…${where}`, drawNow: false };
    });
}
