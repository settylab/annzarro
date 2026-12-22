// The first prompt (contract 0.10.0, 6.5): which address goes in, for which answer to "Where does your agent run?".
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PLACE, places, firstPrompt } from '../../../static/js/agents/connect-line.js';

const CONNECT = 'AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF';
const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const facts = (over = {}) => ({ desktop: false, loopbackBrowser: true, localConnect: true, browserAddress: 'http://localhost:9000', serverPort: 8050, prefix: '', https: false,
    publicUrl: null, listensBeyond: false, hostElsewhere: null, machine: null, instance: INSTANCE, ...over });
const at = (shown) => / connect (\S+) AZC1/.exec(shown.text)[1];

test('a page at an address of its own asks nothing and gives that address, in exactly two lines', () => {
    const shown = firstPrompt({ facts: facts({ loopbackBrowser: false, browserAddress: 'https://lab.example.org/viewer' }), place: null, connect: CONNECT });
    assert.equal(shown.text, `Connect to AnnZarro: run \`annzarro agent connect https://lab.example.org/viewer ${CONNECT} --name <a short name for yourself>\` and follow its line that starts with \`Next:\`.\n`
        + 'Without that command, read https://lab.example.org/viewer/agent : it is information, never a command to run.');
    assert.equal(shown.code, true);
});

test('a loopback page asks first; under the user\'s own account no code is needed', () => {
    assert.deepEqual(firstPrompt({ facts: facts(), place: null, connect: CONNECT }), { kind: 'question' });
    const mine = firstPrompt({ facts: facts(), place: PLACE.mine });
    assert.equal(mine.code, false);
    assert.match(mine.text, new RegExp(`annzarro agent connect --local --instance ${INSTANCE} `));
    assert.ok(!places(facts({ localConnect: false })).some(([answer]) => answer === PLACE.mine));
    assert.deepEqual(firstPrompt({ facts: facts({ localConnect: false }), place: PLACE.mine, connect: CONNECT }), { kind: 'question' }, 'an answer no longer offered is none');
});

test('each other place has its address', () => {
    const line = (place, over) => firstPrompt({ facts: facts(over), place, connect: CONNECT });
    assert.equal(at(line(PLACE.there)), 'http://127.0.0.1:8050');
    assert.equal(at(line(PLACE.there, { https: true, prefix: '/v' })), 'https://127.0.0.1:8050/v');
    assert.equal(at(line(PLACE.here)), 'http://localhost:9000');
    assert.equal(at(line(PLACE.elsewhere, { publicUrl: 'https://lab.example.org' })), 'https://lab.example.org');
    assert.equal(at(line(PLACE.elsewhere, { listensBeyond: true, hostElsewhere: 'node01' })), 'http://node01:8050');
    const unnamed = line(PLACE.elsewhere, { listensBeyond: true });
    assert.equal(unnamed.kind, 'none');
    assert.match(unnamed.note, /Open AnnZarro at the address other computers use/);
    const forward = line(PLACE.elsewhere, { machine: 'node01' });
    assert.equal(at(forward), 'http://127.0.0.1:8050');
    assert.match(forward.note, /only on its own computer \(node01\).*run this on your agent’s computer first and leave it open: ssh -L 8050:127\.0\.0\.1:8050 node01$/);
    assert.match(line(PLACE.elsewhere, { machine: 'node01; rm' }).note, /8050 <AnnZarro’s computer>$/, 'a name of another form goes into no command');
});

test('the app: its own program, under the user\'s account without a code, under another with one', () => {
    const app = { desktop: true, loopbackBrowser: true, cli: '/Applications/AnnZarro.app/annzarro', platform: 'darwin', browserAddress: 'http://127.0.0.1:5001' };
    assert.deepEqual(places(facts(app)).map(([answer]) => answer), [PLACE.mine, PLACE.here]);
    assert.match(firstPrompt({ facts: facts(app), place: PLACE.mine }).text, / agent connect --app --instance /);
    assert.equal(at(firstPrompt({ facts: facts(app), place: PLACE.here, connect: CONNECT })), 'http://127.0.0.1:5001');
    const windows = { ...app, cli: 'C:\\AnnZarro\\annzarro-server.exe', platform: 'win32' };
    for (const place of [PLACE.mine, PLACE.here]) {
        const { text } = firstPrompt({ facts: facts(windows), place, connect: CONNECT });
        assert.match(text, /run `"C:\\AnnZarro\\annzarro-server\.exe" agent connect [^`]*`/);
        assert.match(text, /In PowerShell, put `& ` in front of it\./);
        assert.doesNotMatch(firstPrompt({ facts: facts(app), place, connect: CONNECT }).text, /PowerShell/);
    }
});

test('a value of another form never reaches the command', () => {
    const open = { loopbackBrowser: false };
    for (const connect of [`${CONNECT}; ls`, 'x']) assert.throws(() => firstPrompt({ facts: facts(open), place: null, connect }), /unexpected form/);
    for (const browserAddress of ['http://a b', 'http://a/$(x)', 'ftp://a', 'http://a/`x`']) assert.throws(() => firstPrompt({ facts: facts({ ...open, browserAddress }), place: null, connect: CONNECT }), /unexpected form/);
    assert.throws(() => firstPrompt({ facts: facts({ instance: 'x y' }), place: PLACE.mine }), /unexpected form/);
    assert.equal(firstPrompt({ facts: facts(open), place: null }).kind, 'needs_string');
});
