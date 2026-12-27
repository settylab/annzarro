/**
 * What each row of the drawing status says, apart from the DOM (so the rule is tested without a browser). The agent's name and a plot's title are
 * agent text: collapsed to one line and cut here, and shown only as text by the caller.
 */
import { kindLabel } from './panel-kinds.js';
import { quoted, theAgent } from './dom.js';
import { enums } from './contract.js';

/**
 * One line whether the plots wait for a quiet moment or are being drawn: nothing is asked of the user, who can only cancel. One more for a
 * drawing that waits behind another (`behind`, the server's word: the other can be of an agent that this page does not show).
 * @param {object[]} renders
 * @returns {{id: string, text: string, lead: string, agent: string, tail: string}[]}
 */
export function statusRows(renders) {
    return (renders || []).filter((r) => r.behind === true || enums.drawPhases.includes(r.status)).map((r) => {
        const total = Math.max(1, Number(r.total) || 1);
        const row = (lead, tail) => ({ id: r.id, text: `${lead}${theAgent(r.agent)}${tail}`, lead, agent: r.agent, tail });
        const plots = `${total} plot${total === 1 ? '' : 's'}`;
        if (r.behind === true) return row(`The drawing of ${plots} for `, ' waits for the drawing before it.');
        const title = r.current && r.current.title ? quoted(r.current.title) : '';
        const type = r.current && (r.current.type || ((r.panels || []).find((p) => p.id === r.current.panel) || {}).type);
        const where = r.current ? ` ${kindLabel(type)}${title ? ` ${title}` : ''} (${Math.min(total, Math.max(1, Number(r.current.index) || 1))} of ${total})` : '';
        return row(`Drawing ${plots} for `, `\u2026${where}`);
    });
}
