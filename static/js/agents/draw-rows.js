/**
 * What each row of the drawing status says, apart from the DOM (so the rule is tested without a browser). The agent's name and a plot's title are
 * agent text: collapsed to one line and cut here, and shown only as text by the caller.
 */
import { kindLabel } from './panel-kinds.js';
import { quoted, theAgent } from './dom.js';
import { enums } from './contract.js';

/**
 * One line whether the plots wait for a quiet moment or are being drawn: nothing is asked of the user, who can only cancel.
 * @param {object[]} renders
 * @returns {{id: string, text: string, lead: string, agent: string, tail: string}[]}
 */
export function statusRows(renders) {
    return (renders || []).filter((r) => enums.drawPhases.includes(r.status)).map((r) => {
        const total = Math.max(1, Number(r.total) || 1);
        const title = r.current && r.current.title ? quoted(r.current.title) : '';
        const type = r.current && (r.current.type || ((r.panels || []).find((p) => p.id === r.current.panel) || {}).type);
        const where = r.current ? ` ${kindLabel(type)}${title ? ` ${title}` : ''} (${Math.min(total, Math.max(1, Number(r.current.index) || 1))} of ${total})` : '';
        const lead = `Drawing ${total} plot${total === 1 ? '' : 's'} for `;
        return { id: r.id, text: `${lead}${theAgent(r.agent)}\u2026${where}`, lead, agent: r.agent, tail: `\u2026${where}` };
    });
}
