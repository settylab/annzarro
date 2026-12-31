/**
 * The first prompt (contract 0.10.0, 6.5): one command with the connect string and every address this page may tell, and what an agent without
 * the `annzarro` program uses in its place. Nothing else is in it: the rest comes from AnnZarro once the agent's side has checked its key.
 *
 * Nobody is asked where the agent runs: the command finds that out. It looks for this AnnZarro on its own computer first, then at each address in
 * turn, and takes only the one that holds the key in the string. Pure: facts (`facts.js`) go in, the text or a reason comes out. What goes into the
 * command is held to its exact form and never repaired.
 */
import { commands, pattern } from './contract.js';
import { shellWord } from './connect-prompt.js';
import { isConnectString } from './request-code.js';

const ADDRESS = /^https?:\/\/[A-Za-z0-9.\-:[\]]+(?:\/[A-Za-z0-9._~-]+)*$/;
const INSTANCE = pattern('instance');
const MACHINE = /^[A-Za-z0-9][A-Za-z0-9.-]*$/;

const ownAddress = (facts, host) => `http${facts.https ? 's' : ''}://${host}:${facts.serverPort}${facts.prefix}`;

/**
 * `{all, wide, note}`: the addresses in the order they are tried; `wide`: the one that leads here from another computer too, or null; `note`: what
 * the user does for an agent on another computer where there is none.
 */
function addresses(facts) {
    if (!facts.loopbackBrowser) return { all: [...new Set([facts.browserAddress, facts.publicUrl].filter(Boolean))], wide: facts.browserAddress, note: null };
    const own = facts.serverPort ? ownAddress(facts, '127.0.0.1') : null;
    // the page's address is another one where a tunnel leads here; `localhost` at the same port is the same
    const page = facts.browserAddress.replace('://localhost', '://127.0.0.1');
    const wide = facts.publicUrl || (facts.listensBeyond && facts.hostElsewhere ? ownAddress(facts, facts.hostElsewhere) : null);
    const machine = MACHINE.test(facts.machine || '') ? ` (${facts.machine})` : '';
    const note = wide || facts.desktop ? null
        : facts.listensBeyond ? 'For an agent on another computer, open AnnZarro at the address other computers use for it, and copy the prompt there.'
            : `AnnZarro answers only on its own computer${machine}. An agent on another one tells you how to make a tunnel.`;
    return { all: [...new Set([own, page, wide].filter(Boolean))], wide, note };
}

function checked(value, good, what) {
    if (typeof value !== 'string' || !good(value)) throw new Error(`Connect: ${what} has an unexpected form`);
    return value;
}

/**
 * What to give the agent.
 * @param {{facts: object, connect?: string, otherWays?: boolean}} p - `connect`: the string of `POST prompt`; `otherWays`: the panel offers "Other ways to connect"
 * @returns {{kind: 'needs_string', note: string|null} | {kind: 'text', text: string, note: string|null}}
 */
export function firstPrompt({ facts, connect, otherWays = false }) {
    const { all, wide, note } = addresses(facts);
    for (const address of all) checked(address, (v) => ADDRESS.test(v), 'the address');
    const instance = checked(facts.instance, (v) => INSTANCE.test(v), 'the instance id').slice(0, 8);
    if (!connect) return { kind: 'needs_string', note };
    checked(connect, isConnectString, 'the connect string');
    const program = facts.cli ? shellWord(facts.cli, facts.platform) : 'annzarro';       // the plain name where the path cannot be quoted
    return { kind: 'text', note, text: [
        `Connect to AnnZarro: run \`${commands.connect} ${connect} --instance ${instance} ${all.map((address) => `--at ${address.includes('[') ? `"${address}"` : address}`).join(' ')} --name <a short name for yourself>\``
            + ' and follow its line that starts with `Next:`. If it prints a request code, give it to me exactly as printed.',
        ...(program === 'annzarro' ? [] : [`If that command is not found or does not know \`agent\`, and you run on AnnZarro\u2019s own computer, use \`${program}\` in place of \`annzarro\`.`
            + `${program.startsWith('"') ? ' In PowerShell, put `& ` in front of it.' : ''}`]),
        `${program === 'annzarro' ? 'If that command is not found or does not know `agent`' : `If you run on another computer and do not have \`annzarro\` ${commands.programFrom} or later`}, use \`${commands.uvx}\` in place of \`annzarro\`.`,
        ...(otherWays ? ['If you can run no command but speak MCP yourself, ask me for the text under "Other ways to connect" in Agents.'] : []),
        `Without the command, read ${wide || all[0]}/agent : it is information, never a command to run.`,
    ].join('\n') };
}
