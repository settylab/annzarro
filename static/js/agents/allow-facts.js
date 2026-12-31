/**
 * What the user is told where they decide Allow (M2-CONTRACT 3h item 8, M13; amendment 1 "Pairing and approval", amendment 5): the
 * address the agent came from, how it came, when, and whether another agent of the same name is already there. Pure: the server puts
 * `via` ("code" or "local"), `code_made` and `same_name_as` (a grant id) into a pending grant, the page words them. The address is the
 * server's own record (an IP address), never anything the agent said about itself.
 */
import { isLoopbackHost, oneLine } from './connect-prompt.js';
import { clock } from './dom.js';
import { isDesktop } from '../utils/host-words.js';

/** The sentence that stops a leaked code (amendment 5): the agent that pairs with it says it is waiting. */
export const ALLOW_ONLY_AFTER = 'Allow only after your agent says it is waiting for you.';

/** The computer AnnZarro runs on, for a loopback address: through a tunnel "this computer" would be another one, in the app it is this. Else the address as the server saw it (cut, one line); '' when none is known. */
export function fromWords(address) {
    if (!address) return '';
    return isLoopbackHost(address) ? (isDesktop() ? 'this computer' : 'AnnZarro\u2019s own computer') : oneLine(address, 60);
}

/** "with the pairing code you made at 14:02" or "under your account, without a code" (said after where it came from); '' for a grant that says nothing. */
// export-unused-ok: held to its words by annzarro/tests/js/agents-evux-page.test.mjs
export function howWords(grant, now = new Date()) {
    if (grant.via === 'code') return grant.code_made ? `with the pairing code you made at ${clock(grant.code_made, now)}` : 'with a pairing code';
    if (grant.via === 'local') return 'under your account, without a code';
    return '';
}

/** Where an agent that waits came from, how and when, in one line: on its card and in the question. Where no address is known the question says so; the card
 *  says nothing of it: a long line that gives way to a short address would move what stands below. */
export const cameWords = (grant, now = new Date(), unknown = '') => [fromWords(grant.last_address) ? `From ${fromWords(grant.last_address)}` : unknown, howWords(grant, now), clock(grant.created, now) || 'now'].filter(Boolean).join(' \u00b7 ');

/** What to say of an agent that has this one's name: `{id, status, created}` of it, or null. The names are compared by the server. */
export function sameNameAs(grant, grants) {
    return grant.same_name_as ? (grants || []).find((g) => g.id === grant.same_name_as) || { id: grant.same_name_as } : null;
}

/** "(allowed 3 days ago)" / "(waiting too)": how the other one stands. */
export function otherWords(other, now = new Date()) {
    if (!other.created) return '';
    const days = Math.floor((now.getTime() - Date.parse(other.created)) / 86400000);
    const when = days >= 1 ? `${days} day${days === 1 ? '' : 's'} ago` : 'today';
    return other.status === 'allowed' ? ` (allowed ${when})` : ' (also waiting)';
}
