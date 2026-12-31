/**
 * The one loading display (static/js/utils/wait.js): one element per host, the last caller's words, the bar's count, the
 * buttons, and what a screen reader is told.
 *
 * Run:  node --test annzarro/tests/js/wait.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { installFakeDocument, uninstallFakeDocument, findAll } from './fake-dom.mjs';

const { wait } = await import('../../../static/js/utils/wait.js');

const setup = () => {
    const doc = installFakeDocument();
    const host = doc.createElement('div');
    doc.body.appendChild(host);
    const part = (cls) => findAll(host, (e) => e.classes().includes(cls))[0] || null;
    return { host, part, shown: () => findAll(host, (e) => e.classes().includes('az-wait')).length };
};

test('a caller says what it waits for; one element holds it; nothing left takes it away', () => {
    const { host, part, shown } = setup();
    try {
        wait(host, { text: 'Drawing 11.9M cells…' }, 'draw');
        wait(host, { text: 'Reading 2,000 rows…' }, 'rows');
        assert.equal(shown(), 1);
        assert.equal(part('az-wait__text').textContent, 'Reading 2,000 rows…', 'the last one said is shown');
        assert.equal(host.getAttribute('data-wait'), 'over');
        assert.equal(host.getAttribute('aria-busy'), 'true');
        wait(host, null, 'rows');
        assert.equal(part('az-wait__text').textContent, 'Drawing 11.9M cells…', 'the earlier one shows again');
        wait(host, null, 'draw');
        assert.equal(shown(), 0);
        assert.equal(host.hasAttribute('data-wait'), false);
        assert.equal(host.hasAttribute('aria-busy'), false);
    } finally { uninstallFakeDocument(); }
});

test('a notice over an empty panel is not a drawing: the line is said beside it and stays when it goes', () => {
    const { host, part, shown } = setup();
    try {
        const notice = host.ownerDocument.createElement('div');
        notice.setAttribute('class', 'filter-notice');
        host.appendChild(notice);
        assert.equal(wait(host, { text: 'Drawing 2,400 cells…' }, 'draw'), 'line');
        host.removeChild(notice);
        assert.equal(shown(), 1);
        assert.equal(part('az-wait__text').textContent, 'Drawing 2,400 cells…');
        wait(host, null, 'draw');
    } finally { uninstallFakeDocument(); }
});

test('callers are told apart by their key, whatever it is', () => {
    const { host, shown } = setup();
    try {
        const x = {}; const y = {};
        wait(host, { text: 'Reading cells…' }, x);
        wait(host, { text: 'Reading cells…' }, y);
        wait(host, null, x);
        assert.equal(shown(), 1, 'the second read is still on its way');
        wait(host, null, y);
        assert.equal(shown(), 0);
    } finally { uninstallFakeDocument(); }
});

test('the bar is filled where there is a count, and a band where there is none', () => {
    const { host, part } = setup();
    try {
        wait(host, { text: 'Scoring…', detail: '7,047 of 18,000 genes', done: 7047, total: 18000 });
        const bar = part('az-wait__bar');
        assert.equal(bar.getAttribute('aria-valuenow'), '39');
        assert.equal(bar.getAttribute('aria-valuetext'), '7,047 of 18,000 genes');
        assert.equal(bar.getAttribute('aria-label'), 'Scoring…');
        assert.equal(bar.children[0].style.width, '39%');
        wait(host, { text: 'Scoring queued…' });
        assert.equal(bar.hasAttribute('aria-valuenow'), false, 'no count, no value');
        assert.equal(bar.hasAttribute('aria-valuetext'), false);
        assert.equal(bar.children[0].style.width, '');
        wait(host, { text: 'x', done: 30, total: 20 });
        assert.equal(bar.getAttribute('aria-valuenow'), '100', 'never past the end');
    } finally { uninstallFakeDocument(); }
});

test('Cancel stops the work; a question has its own buttons, the first one filled, and the host is not busy', async () => {
    const { host, part } = setup();
    try {
        const log = [];
        wait(host, { text: 'Counting…', cancel: () => log.push('cancel'), cancelLabel: 'Cancel for 2 plots' });
        const [cancel] = findAll(host, (e) => e.tagName === 'BUTTON');
        assert.equal(cancel.textContent, 'Cancel for 2 plots');
        await cancel.dispatch('click');
        assert.deepEqual(log, ['cancel']);
        wait(host, { text: 'Counting 11.9M cells will take about 2 minutes.', ask: [['Compute', () => log.push('compute'), true], ['Not now', () => log.push('no')]] });
        const buttons = findAll(host, (e) => e.tagName === 'BUTTON');
        assert.deepEqual(buttons.map((b) => b.textContent), ['Compute', 'Not now']);
        assert.ok(buttons[0].classes().includes('btn-primary') && !buttons[1].classes().includes('btn-primary'));
        assert.equal(part('az-wait').getAttribute('data-state'), 'ask');
        assert.equal(host.hasAttribute('aria-busy'), false, 'a question is not work');
        const box = () => findAll(host, (e) => e.tagName === 'INPUT');
        assert.equal(part('az-wait__tick').hidden, true, 'no box unless the question has one');
        wait(host, { text: 'Counting 11.9M cells will take about 2 minutes.', ask: [['Compute', () => {}, true]], tick: { id: 'confirm', ticked: true } });
        assert.equal(part('az-wait__tick').hidden, false);
        assert.equal(box()[0].getAttribute('data-ps-tick'), 'confirm');
        assert.equal(box()[0].checked, true);
        wait(host, { text: 'Counting 11.9M cells will take about 2 minutes.', ask: [['Compute', () => log.push('compute'), true], ['Not now', () => log.push('no')]] });
        await buttons[1].dispatch('click');
        assert.deepEqual(log, ['cancel', 'no']);
    } finally { uninstallFakeDocument(); }
});

test('a repaint with the same words keeps the buttons, so the focus stays on one; a new function is called', async () => {
    const { host } = setup();
    try {
        const log = [];
        wait(host, { text: 'Counting…', cancel: () => log.push(1) });
        const [first] = findAll(host, (e) => e.tagName === 'BUTTON');
        wait(host, { text: 'Counting…', detail: 'more', cancel: () => log.push(2) });
        const [again] = findAll(host, (e) => e.tagName === 'BUTTON');
        assert.equal(again, first);
        await again.dispatch('click');
        assert.deepEqual(log, [2]);
    } finally { uninstallFakeDocument(); }
});

test('a rest (an empty question) shows the line with no button; `line` leaves the host unfaded', () => {
    const { host, part } = setup();
    try {
        wait(host, { text: 'Computes when this plot is on screen.', ask: [] });
        assert.equal(findAll(host, (e) => e.tagName === 'BUTTON').length, 0);
        assert.equal(part('az-wait').getAttribute('data-state'), 'ask');
        wait(host, { text: 'Opening…', line: true });
        assert.equal(host.hasAttribute('data-wait'), false);
        assert.equal(part('az-wait').classes().includes('az-wait--over'), false);
        assert.equal(host.getAttribute('aria-busy'), 'true');
    } finally { uninstallFakeDocument(); }
});

test('the sentence is rewritten only when it changes (a tick is not announced again)', () => {
    const { host, part } = setup();
    try {
        wait(host, { text: 'Scoring…', done: 1, total: 10 });
        const text = part('az-wait__text');
        let writes = 0;
        let held = text.textContent;
        Object.defineProperty(text, 'textContent', { get: () => held, set: (v) => { writes++; held = v; } });
        wait(host, { text: 'Scoring…', done: 2, total: 10 });
        wait(host, { text: 'Scoring…', done: 3, total: 10 });
        assert.equal(writes, 0);
        wait(host, { text: 'Scoring 5 genes…', done: 3, total: 10 });
        assert.equal(writes, 1);
    } finally { uninstallFakeDocument(); }
});

test('an element the page took away is made again by the next call', () => {
    const { host, part, shown } = setup();
    try {
        wait(host, { text: 'Drawing…' }, 'a');
        host.removeChild(part('az-wait'));
        assert.equal(shown(), 0);
        wait(host, { text: 'Drawing…' }, 'a');
        assert.equal(shown(), 1);
    } finally { uninstallFakeDocument(); }
});
