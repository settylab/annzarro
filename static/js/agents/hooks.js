/**
 * The places the drawing lane fills in (amendment 3): the "Drawn for you" thumbnails, a richer drawing status, and
 * the stage frame that claims and draws. The Agents interface calls a hook when one is registered and draws a plain fallback otherwise.
 *
 * A hook is a function; the panel passes what it knows and never what an agent wrote unframed.
 *   drawn(mount, {drawn, state, api, names, fresh, openName})      fills the "Drawn for you" section's body
 *   names(mount, {drawing, plots, buttons})  the names the plots give to groups, sets and columns; the buttons are shut until they are known
 *   pictures(mount, id)                    fills a line of Activity with the pictures of the drawing `id`
 *   drawing(mount, {renders, api})         fills the drawing status at the top of the panel
 *   stage({state, api, owner})             started once the interface is ready; returns a stop function
 *   proposalArrived(proposal, waited)      a pending proposal this page sees for the first time (the levels above Ask); waited: it was there before the page
 */
const hooks = { drawn: null, names: null, pictures: null, drawing: null, stage: null, proposalArrived: null };

// export-unused-ok: the drawing lane registers its hooks here
export function setAgentHook(name, fn) {
    if (!(name in hooks)) throw new Error(`no agent hook named ${name}`);
    hooks[name] = typeof fn === 'function' ? fn : null;
}

export const agentHook = (name) => hooks[name];
