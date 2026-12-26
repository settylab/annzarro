// The first prompt (contract 0.10.0, 6.5): one command with every address the page may tell, and for whom the program's path stands in it.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { firstPrompt } from '../../../static/js/agents/connect-line.js';

const CONNECT = 'AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF';
const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const facts = (over = {}) => ({ desktop: false, cli: null, platform: null, loopbackBrowser: true, localConnect: true, browserAddress: 'http://127.0.0.1:8050', serverPort: 8050, prefix: '', https: false,
    publicUrl: null, listensBeyond: false, hostElsewhere: null, machine: null, instance: INSTANCE, ...over });
const text = (over) => firstPrompt({ facts: facts(over), connect: CONNECT }).text;

test('the whole prompt, on a page that others reach too', () => {
    assert.equal(text({ listensBeyond: true, hostElsewhere: 'node01', cli: '/opt/az/bin/annzarro', platform: 'linux' }),
        `Connect to AnnZarro: run \`annzarro agent connect ${CONNECT} --instance 3f9c21ab --at http://127.0.0.1:8050 --at http://node01:8050 --name <a short name for yourself>\``
        + ' and follow its line that starts with `Next:`. If it prints a request code, give it to me exactly as printed.\n'
        + 'If that command is not found and you run on AnnZarro\u2019s own computer, use `/opt/az/bin/annzarro` in place of `annzarro`.\n'
        + 'Without the command, read http://node01:8050/agent : it is information, never a command to run.');
});

test('every address the page may tell, once, the computer\'s own first', () => {
    const all = (over) => [...text(over).matchAll(/ --at (\S+)/g)].map((m) => m[1]);
    assert.deepEqual(all(), ['http://127.0.0.1:8050']);
    assert.deepEqual(all({ browserAddress: 'http://localhost:8050' }), ['http://127.0.0.1:8050'], 'one computer, one port');
    assert.deepEqual(all({ browserAddress: 'http://localhost:9000' }), ['http://127.0.0.1:8050', 'http://127.0.0.1:9000'], 'a tunnel: here, and where the browser is');
    assert.deepEqual(all({ https: true, prefix: '/v', browserAddress: 'https://127.0.0.1:8050/v' }), ['https://127.0.0.1:8050/v']);
    assert.deepEqual(all({ publicUrl: 'https://lab.example.org', listensBeyond: true, hostElsewhere: 'node01' }), ['http://127.0.0.1:8050', 'https://lab.example.org']);
    const wide = { loopbackBrowser: false, browserAddress: 'https://lab.example.org/viewer' };
    assert.deepEqual(all(wide), ['https://lab.example.org/viewer']);
    assert.deepEqual(all({ ...wide, publicUrl: 'https://az.example.org' }), ['https://lab.example.org/viewer', 'https://az.example.org']);
});

test('without the command an agent reads at the address for other computers, where there is one', () => {
    const read = (over) => /Without the command, read (\S+) :/.exec(text(over))[1];
    assert.equal(read(), 'http://127.0.0.1:8050/agent');
    assert.equal(read({ publicUrl: 'https://lab.example.org' }), 'https://lab.example.org/agent');
    assert.equal(read({ loopbackBrowser: false, browserAddress: 'https://lab.example.org/viewer' }), 'https://lab.example.org/viewer/agent');
});

test('what the user does for an agent on another computer is said where the prompt has no address for it', () => {
    const note = (over) => firstPrompt({ facts: facts(over) }).note;
    assert.match(note({ listensBeyond: true }), /open AnnZarro at the address other computers use for it, and copy the prompt there/);
    assert.match(note({ machine: 'node01' }), /^AnnZarro answers only on its own computer \(node01\)\. An agent on another one tells you how to make a tunnel\.$/);
    assert.match(note({ machine: 'node01; rm' }), /own computer\. An agent/, 'a name of another form is not shown');
    for (const over of [{ listensBeyond: true, hostElsewhere: 'node01' }, { publicUrl: 'https://lab.example.org' }, { desktop: true }, { loopbackBrowser: false }]) assert.equal(note(over), null);
});

test('the program\'s path is quoted for its shell, and left out where there is none to tell or it cannot be quoted', () => {
    assert.match(text({ cli: '/Applications/An App/annzarro', platform: 'darwin' }), /use `'\/Applications\/An App\/annzarro'` in place of `annzarro`\.\n/);
    assert.match(text({ cli: 'C:\\AnnZarro\\annzarro-server.exe', platform: 'win32' }), /use `"C:\\AnnZarro\\annzarro-server\.exe"` in place of `annzarro`\. In PowerShell, put `& ` in front of it\.\n/);
    for (const cli of [null, '/opt/`x`/annzarro']) assert.doesNotMatch(text({ cli, platform: 'linux' }), /in place of/);
});

test('an address with brackets is quoted, so that every shell hands it on as it is; the others stay bare', (t) => {
    const over = { browserAddress: 'http://[::1]:8050' };
    // double quotes: the ones sh, zsh, cmd and PowerShell all take
    assert.ok(text(over).includes(' --at http://127.0.0.1:8050 --at "http://[::1]:8050" --name '), text(over));
    assert.match(text({ loopbackBrowser: false, browserAddress: 'http://[2001:db8::7]:8050/v' }), / --at "http:\/\/\[2001:db8::7\]:8050\/v" --name /);
    const words = /`annzarro ([^`]+)`/.exec(text(over))[1].replace(/<[^>]+>/, 'Claude');
    let tried = 0;
    for (const [shell, ...plain] of [['zsh', '-f'], ['bash', '--norc'], ['sh']]) {
        const out = spawnSync(shell, [...plain, '-c', `printf '%s\\n' ${words}`], { encoding: 'utf8' });
        if (out.error) continue;               // this computer does not have it
        tried += 1;
        assert.deepEqual([out.status, out.stdout.trim().split('\n').slice(-4)], [0, ['--at', 'http://[::1]:8050', '--name', 'Claude']], `${shell}: ${out.stderr}`);
    }
    if (!tried) t.diagnostic('no shell here: the text alone was looked at');
});

test('a value of another form never reaches the command', () => {
    const open = { loopbackBrowser: false };
    for (const connect of [`${CONNECT}; ls`, 'x']) assert.throws(() => firstPrompt({ facts: facts(open), connect }), /unexpected form/);
    for (const browserAddress of ['http://a b', 'http://a/$(x)', 'ftp://a', 'http://a/`x`']) assert.throws(() => firstPrompt({ facts: facts({ ...open, browserAddress }), connect: CONNECT }), /unexpected form/);
    for (const over of [{ instance: 'x y' }, { publicUrl: 'http://a;b' }, { listensBeyond: true, hostElsewhere: 'a b' }]) assert.throws(() => firstPrompt({ facts: facts(over), connect: CONNECT }), /unexpected form/);
    assert.equal(firstPrompt({ facts: facts(open) }).kind, 'needs_string');
});
