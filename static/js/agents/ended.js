/**
 * What waited for the user and ended by another press of theirs: a drawing by Pause, Revoke or images turned off, a proposal by Revoke. "For
 * you" says it in one line, which is not counted and stays until the user dismisses it (told.js), whatever the server still knows by then.
 * A pause keeps a proposal, and Lock ends neither.
 */
import { enums } from './contract.js';
import { named } from './enum-names.js';

const RENDER = named(enums.renderActive);

/** The server's sentence for the end of a drawing (renders.py `may_draw`) -> why, for the user. An end that is not here was the user's answer, the clock's or the agent's. */
const BECAUSE = {
    'The user paused all agents.': 'you paused all agents',
    'The agent was paused.': 'the agent was paused',
    'The agent was revoked.': 'the agent was revoked',
    'Images were turned off for this dataset.': 'images were turned off for its dataset',
};
const line = (row, what, because) => ({ id: row.id, agent: row.agent, text: `${what} ended before you answered, because ${because}.` });
const lineName = (id) => `${id} ended`;

export function createEnded(told) {
    let lines = [];
    return {
        /** Compare the state the page had with the one it was just given. */
        note(before, after) {
            if (!before) return;
            const waited = new Set((before.renders || []).filter((r) => r.status === RENDER.waiting_for_user).map((r) => r.id));
            const drawings = (after.renders || []).filter((r) => waited.has(r.id) && r.status !== RENDER.waiting_for_user && BECAUSE[r.status_why]);
            const left = new Set((after.proposals || []).map((p) => p.id));
            const over = new Set((after.grants || []).filter((g) => g.status === 'revoked' && g.ended !== 'session').map((g) => g.id));
            const proposals = (before.proposals || []).filter((p) => !left.has(p.id) && over.has(p.grant));
            lines = [...lines, ...drawings.map((r) => line(r, '’s drawing', BECAUSE[r.status_why])), ...proposals.map((p) => line(p, '’s proposal', 'the agent’s access ended'))];
        },
        shown: () => lines.filter((l) => !told.has(lineName(l.id))),
        dismiss: (id) => told.add(lineName(id)),
        clear() { lines = []; },
    };
}
