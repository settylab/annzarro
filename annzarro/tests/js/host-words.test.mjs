/**
 * The table of words that differ between the web and the desktop app (static/js/utils/host-words.json, design-091-desktop-words.md):
 * both records hold the same keys, the desktop record never says server, host, upload or remote, the web record is the wording it
 * always was, and the one reader of `data-desktop` picks the record.
 *
 * Run:  node --test annzarro/tests/js/host-words.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { HOST_WORDS, wordsFor, isDesktop, hw, applyHostWords } = await import('../../../static/js/utils/host-words.js');
const BANNED = /\b(servers?|upload\w*|host(ed|s)?|remote)\b/i;

test('both records hold the same keys', () => {
    assert.deepEqual(Object.keys(HOST_WORDS.desktop).sort(), Object.keys(HOST_WORDS.web).sort());
});

test('no word of the desktop record says server, host, upload or remote', () => {
    for (const [key, text] of Object.entries(HOST_WORDS.desktop)) assert.doesNotMatch(text, BANNED, key);
});

test('the web record is the wording the web always had', () => {
    const w = HOST_WORDS.web;
    assert.deepEqual([w.here, w.onHere, w.Here, w.actor, w.offSuffix, w.uploadFile, w.browserOnly],
        ['this server', 'on this server', 'On this server', 'the server', ' on this server', 'Upload file', 'In this browser only']);
});

test('wordsFor picks by the flag, and the page reads the flag from its document', () => {
    assert.equal(wordsFor(true).here, 'this computer');
    assert.equal(wordsFor(false).here, 'this server');
    const doc = (flag) => ({ documentElement: { hasAttribute: (name) => flag && name === 'data-desktop' } });
    assert.equal(isDesktop(doc(true)), true);
    assert.equal(isDesktop(doc(false)), false);
    assert.equal(isDesktop(undefined), false, 'no document: the web');
    assert.equal(hw.here, 'this server', 'Node has no page: the web record');
});

test('applyHostWords fills the static headings by their key', () => {
    const nodes = [{ attrs: { 'data-hw': 'Here' }, textContent: 'x' }, { attrs: { 'data-hw': 'nope' }, textContent: 'keep' }];
    const root = { querySelectorAll: () => nodes.map((n) => ({ get textContent() { return n.textContent; }, set textContent(v) { n.textContent = v; }, getAttribute: (k) => n.attrs[k] })) };
    applyHostWords(root);
    assert.deepEqual(nodes.map((n) => n.textContent), ['On this server', 'keep']);
});

test('the desktop words send to the log where the app keeps it: the menus have no "Show log"', () => {
    const desktop = wordsFor(true);
    for (const key of ['checkLog', 'checkLogFor']) assert.match(desktop[key], /Settings, General, Show log file/, key);
});
