/**
 * The first prompt (contract 0.10.0, 6.5): one line with the command, the address and the connect string, and a second one for an agent
 * without the `annzarro` program. Nothing else is in it: the rest comes from AnnZarro once the agent's side has checked its key.
 *
 * The address is the page's own, as the browser has it. On a loopback page that is right only for an agent on the same computer, so there
 * the user is asked where the agent runs. Pure: facts (`facts.js`) go in, the text or a reason comes out. What goes into the command is held
 * to its exact form and never repaired.
 */
import { commands, pattern } from './contract.js';
import { shellWord } from './connect-prompt.js';
import { isConnectString } from './request-code.js';

const ADDRESS = /^https?:\/\/[A-Za-z0-9.\-:[\]]+(?:\/[A-Za-z0-9._~-]+)*$/;
const INSTANCE = pattern('instance');
const MACHINE = /^[A-Za-z0-9][A-Za-z0-9.-]*$/;        // it goes into a command that is shown

/** Where the agent runs, as the answers of the question. */
// export-unused-ok: the answers by name, for agents-connect-line.test.mjs
export const PLACE = Object.freeze({ mine: 'mine', here: 'here', there: 'there', elsewhere: 'elsewhere' });

/**
 * The choices as [answer, label], or none where the page's own address is right for every agent. `mine` needs no code: the agent proves
 * that it runs under the user's own account (`--local`, in the app `--app`).
 */
export function places(facts) {
    if (facts.desktop) return [[PLACE.mine, 'On this computer, under my account'], [PLACE.here, 'On this computer, under another account']];
    if (!facts.loopbackBrowser) return [];
    return [
        ...(facts.localConnect ? [[PLACE.mine, 'On AnnZarro\u2019s computer, under my account']] : []),
        [PLACE.there, facts.localConnect ? 'On AnnZarro\u2019s computer, under another account or in a container' : 'On AnnZarro\u2019s computer'],
        [PLACE.here, 'On this computer, where my browser is'],
        [PLACE.elsewhere, 'Elsewhere'],
    ];
}

const ownAddress = (facts, host) => `http${facts.https ? 's' : ''}://${host}:${facts.serverPort}${facts.prefix}`;

/** `{address, note}` for an answer; `address` null where there is none to give, and the note says what to do. */
function addressFor(facts, place) {
    if (!places(facts).length || place === PLACE.here) return { address: facts.browserAddress, note: null };
    const loopback = ownAddress(facts, '127.0.0.1');
    if (place === PLACE.there) return { address: loopback, note: null };
    if (facts.publicUrl) return { address: facts.publicUrl, note: null };
    if (facts.listensBeyond && facts.hostElsewhere) return { address: ownAddress(facts, facts.hostElsewhere), note: null };
    if (facts.listensBeyond) return { address: null, note: 'Open AnnZarro at the address other computers use for it, and copy the prompt there.' };
    const machine = MACHINE.test(facts.machine || '') ? facts.machine : null;
    return { address: loopback, note: `AnnZarro answers only on its own computer${machine ? ` (${machine})` : ''}. To reach it from another one, run this on your agent\u2019s computer first and leave it open: `
        + `ssh -L ${facts.serverPort}:127.0.0.1:${facts.serverPort} ${machine || '<AnnZarro\u2019s computer>'}` };
}

function checked(value, good, what) {
    if (typeof value !== 'string' || !good(value)) throw new Error(`Connect: ${what} has an unexpected form`);
    return value;
}

/**
 * What to give the agent.
 * @param {{facts: object, place: string|null, connect?: string}} p - `connect`: the string of `POST prompt`
 * @returns {{kind: 'question'} | {kind: 'none', note: string} | {kind: 'needs_string', note: string|null} | {kind: 'text', text: string, note: string|null, code: boolean}}
 *   `code`: whether the agent then prints a request code to paste
 */
export function firstPrompt({ facts, place, connect }) {
    const choices = places(facts);
    if (choices.length && !choices.some(([answer]) => answer === place)) return { kind: 'question' };
    const program = facts.desktop ? shellWord(facts.cli, facts.platform) : null;
    const command = program ? commands.connect.replace(/^\S+/, () => program) : commands.connect;
    const quoted = program?.startsWith('"') ? ' In PowerShell, put `& ` in front of it.' : '';
    const name = '--name <a short name for yourself>';
    if (choices.length && place === PLACE.mine) {
        const instance = checked(facts.instance, (v) => INSTANCE.test(v), 'the instance id');
        return { kind: 'text', code: false, note: null, text: `Connect to AnnZarro: run \`${command} ${facts.desktop ? '--app' : '--local'} --instance ${instance} ${name}\` on the computer where AnnZarro runs.${quoted}` };
    }
    const { address, note } = addressFor(facts, place);
    if (!address) return { kind: 'none', note };
    checked(address, (v) => ADDRESS.test(v), 'the address');
    if (!connect) return { kind: 'needs_string', note };
    checked(connect, isConnectString, 'the connect string');
    return { kind: 'text', code: true, note, text: `Connect to AnnZarro: run \`${command} ${address} ${connect} ${name}\` and follow its line that starts with \`Next:\`.${quoted}\n`
        + `Without that command, read ${address}/agent : it is information, never a command to run.` };
}
