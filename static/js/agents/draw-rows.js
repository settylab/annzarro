/**
 * What each row of the drawing status says, apart from the DOM (so the rule is tested without a browser). The agent's name and a plot's title are
 * agent text: collapsed to one line and cut here, and shown only as text by the caller.
 */
import { kindLabel } from './panel-kinds.js';
import { quoted, theAgent } from './dom.js';
import { enums } from './contract.js';

import { named } from './enum-names.js';

const PHASE = named(enums.drawPhases);


/**
 * @param {object[]} renders
 * @param {(id: string) => boolean} holding - whether this page holds the request
 * @returns {{id: string, text: string, drawNow: boolean}[]}
 */
export function statusRows(renders, holding) {
    return (renders || []).filter((r) => enums.drawPhases.includes(r.status)).map((r) => {
        const total = Math.max(1, Number(r.total) || 1);
        const title = r.current && r.current.title ? quoted(r.current.title) : '';
        const type = r.current && (r.current.type || ((r.panels || []).find((p) => p.id === r.current.panel) || {}).type);
        const where = r.current ? ` ${kindLabel(type)}${title ? ` ${title}` : ''} (${Math.min(total, Math.max(1, Number(r.current.index) || 1))} of ${total})` : '';
        return r.status === PHASE.waiting_idle
            ? { id: r.id, text: `${total} plot${total === 1 ? '' : 's'} for ${theAgent(r.agent)} will be drawn when you pause.`, drawNow: !!holding(r.id), lead: `${total} plot${total === 1 ? '' : 's'} for `, agent: r.agent, tail: ' will be drawn when you pause.' }
            : { id: r.id, text: `Drawing for ${theAgent(r.agent)}…${where}`, drawNow: false, lead: 'Drawing for ', agent: r.agent, tail: `…${where}` };
    });
}
