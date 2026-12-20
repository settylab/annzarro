/**
 * What the page and the server know about how this AnnZarro is reached, as the facts `composePrompt` takes (amendment 2, "What can
 * be known"). The page contributes the browser's own address; the server's `state.policy.reach` the rest. A pure function of its inputs.
 */
import { isLoopbackHost } from './connect-prompt.js';

export const DOCS_URL = 'https://annzarro.readthedocs.io/en/latest/agents.html';   // the address `annzarro --help` gives too (annzarro/cli.py AGENTS_PAGE)
export const GUIDE_URL = 'https://annzarro.readthedocs.io/en/latest/user-guide/agents.html';     // for the person at the page

/**
 * @param {{origin: string, hostname: string, protocol: string, port: string}} loc - window.location
 * @param {string} root - the mount point (`appRoot()`)
 * @param {object} policy - state.policy
 * @param {string} instance - the instance id
 * @param {boolean} desktopFlag - the page is the desktop app's
 * @param {{cli?: string|null, platform?: string|null}} [program] - the program the desktop app ships, and its platform
 */
export function reachFacts(loc, root, policy, instance, desktopFlag, program = {}) {
    const reach = (policy && policy.reach) || {};
    const hints = Array.isArray(reach.hints) ? reach.hints : [];
    const loopbackBrowser = isLoopbackHost(loc.hostname);
    const desktop = !!(desktopFlag || reach.desktop);
    const publicUrl = (policy && policy.public_url) || null;
    return {
        desktop,
        cli: desktop ? program.cli || null : null,
        platform: program.platform || null,
        loopbackBrowser,
        plainHttpBeyondLoopback: loc.protocol === 'http:' && !loopbackBrowser,
        browserAddress: `${loc.origin}${root}`,
        browserHostname: loc.hostname,
        browserPort: loc.port,
        serverPort: Number.isInteger(reach.server_port) ? reach.server_port : null,
        prefix: typeof reach.prefix === 'string' ? reach.prefix : '',
        instance,
        https: reach.https === true,
        certSha256: reach.cert_sha256 || null,
        machine: reach.machine || null,
        inJob: hints.includes('job') || hints.includes('ssh'),
        publicUrl,
        // the name of this page's request would be refused on agent routes, and no address for agents is set (contract 3c)
        hostUnknown: !desktop && !loopbackBrowser && !publicUrl && reach.host_known === false,
        reachNote: (policy && policy.reach_note) || null,
        localConnect: !!reach.local_connect,
        listensBeyond: reach.listen_loopback === false,
        hostElsewhere: reach.elsewhere || null,       // the name another computer can use, where AnnZarro listens beyond loopback
    };
}
