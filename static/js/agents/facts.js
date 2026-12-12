/**
 * What the page and the server know about how this AnnZarro is reached, as the facts `composePrompt` takes (amendment 2, "What can
 * be known"). The page contributes the browser's own address; the server's `state.policy.reach` the rest. A pure function of its inputs.
 */
import { isLoopbackHost } from './connect-prompt.js';

export const DOCS_URL = 'https://annzarro.readthedocs.io/agents';

/**
 * @param {{origin: string, hostname: string, protocol: string, port: string}} loc - window.location
 * @param {string} root - the mount point (`appRoot()`)
 * @param {object} policy - state.policy
 * @param {string} instance - the instance id
 * @param {boolean} desktopFlag - the page is the desktop app's
 */
export function reachFacts(loc, root, policy, instance, desktopFlag) {
    const reach = (policy && policy.reach) || {};
    const hints = Array.isArray(reach.hints) ? reach.hints : [];
    const loopbackBrowser = isLoopbackHost(loc.hostname);
    return {
        desktop: !!(desktopFlag || reach.desktop),
        loopbackBrowser,
        plainHttpBeyondLoopback: loc.protocol === 'http:' && !loopbackBrowser,
        browserAddress: `${loc.origin}${root}`,
        browserHostname: loc.hostname,
        browserPort: loc.port,
        serverPort: Number.isInteger(reach.server_port) ? reach.server_port : null,
        prefix: typeof reach.prefix === 'string' ? reach.prefix : '',
        instance,
        certSha256: reach.cert_sha256 || null,
        machine: reach.machine || null,
        inJob: hints.includes('job') || hints.includes('ssh'),
        publicUrl: (policy && policy.public_url) || null,
        reachNote: (policy && policy.reach_note) || null,
        localConnect: !!reach.local_connect,
    };
}
