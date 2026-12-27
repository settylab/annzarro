/**
 * What the page and the server know about how this AnnZarro is reached, as the facts the prompts are made of (amendment 2, "What can
 * be known"). The page contributes the browser's own address; the server's `state.policy.reach` the rest. A pure function of its inputs.
 */
import { isLoopbackHost } from './connect-prompt.js';

export const DOCS_URL = 'https://annzarro.readthedocs.io/en/latest/agents.html';   // the address `annzarro --help` gives too (annzarro/cli.py AGENTS_PAGE)
export const GUIDE_URL = 'https://annzarro.readthedocs.io/en/latest/user-guide/agents.html';     // for the person at the page

/** Whether the panel has "Other ways to connect": a hosted https site, and no visitor. The panel and the prompt both ask here. */
export function offersOtherWays(state) {
    return !!state && !state.visitor && !!(state.policy && state.policy.reach && state.policy.reach.hosted);
}

/**
 * @param {{origin: string, hostname: string, protocol: string, port: string}} loc - window.location
 * @param {string} root - the mount point (`appRoot()`)
 * @param {object} policy - state.policy
 * @param {string} instance - the instance id
 * @param {boolean} desktopFlag - the page is the desktop app's
 * @param {{cli?: string|null, platform?: string|null}} [program] - the program the desktop app ships, and its platform; elsewhere the server tells its own, to whom it may
 */
export function reachFacts(loc, root, policy, instance, desktopFlag, program = {}) {
    const reach = (policy && policy.reach) || {};
    const loopbackBrowser = isLoopbackHost(loc.hostname);
    const desktop = !!(desktopFlag || reach.desktop);
    const own = (desktop ? { path: program.cli, platform: program.platform } : reach.program) || {};
    const publicUrl = (policy && policy.public_url) || null;
    return {
        desktop,
        cli: own.path || null,
        platform: own.platform || null,
        loopbackBrowser,
        plainHttpBeyondLoopback: loc.protocol === 'http:' && !loopbackBrowser,
        browserAddress: `${loc.origin}${root}`,
        browserHostname: loc.hostname,
        serverPort: Number.isInteger(reach.server_port) ? reach.server_port : null,
        prefix: typeof reach.prefix === 'string' ? reach.prefix : '',
        instance,
        https: reach.https === true,
        machine: reach.machine || null,
        hosted: reach.hosted === true,                // the site's own https: the only place for a program without `annzarro`
        publicUrl,
        // the name of this page's request would be refused on agent routes, and no address for agents is set (contract 3c)
        hostUnknown: !desktop && !loopbackBrowser && !publicUrl && reach.host_known === false,
        reachNote: (policy && policy.reach_note) || null,
        localConnect: !!reach.local_connect,
        listensBeyond: reach.listen_loopback === false,
        hostElsewhere: reach.elsewhere || null,       // the name another computer can use, where AnnZarro listens beyond loopback
    };
}
