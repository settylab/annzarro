/**
 * A visitor's proof (contract 0.10.0, 3.2): where `agent.visitors` is on, whoever is not the owner may go on as a visitor. The server then gives
 * this browser a secret, which is kept where the owner token is kept and sent with every request, unless there is an owner token: that one wins.
 */
import { headers } from './contract.js';
import { createOwnerStore } from './owner.js';

const PREFIX = 'annzarro-agent-visitor:';

/** The visitor's secret of one AnnZarro: kept, forgotten and looked up as the owner token is, under a name of its own. */
export const createVisitorStore = (storage, instance, root = '') => createOwnerStore(storage, instance, root, PREFIX);

/** The one header that says whose page this is; none with sign-in and on a locked page. */
export function proofHeaders(owner, visitor = null) {
    return owner ? { [headers.owner]: owner } : visitor ? { [headers.visitor]: visitor } : {};
}
