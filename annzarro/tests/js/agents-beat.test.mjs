import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { every } from '../../../static/js/agents/beat.js';

const fake = () => ({ sent: [], ended: 0, postMessage(ms) { this.sent.push(ms); }, terminate() { this.ended += 1; } });

test('the beat is the worker\'s, whose timers keep their time in a hidden tab, and none of the page\'s runs beside it', (t) => {
    t.mock.timers.enable({ apis: ['setInterval'] });
    const worker = fake();
    let beats = 0;
    const stop = every(() => { beats += 1; }, 10000, () => worker);
    t.mock.timers.tick(60000);
    assert.deepEqual([worker.sent, beats], [[10000], 0]);
    worker.onmessage();
    worker.onmessage();
    assert.equal(beats, 2);
    stop();
    worker.onmessage();
    assert.deepEqual([beats, worker.ended], [2, 1], 'nothing beats after the stop');
});

test('where no worker starts, at once or later, the page\'s own timer beats, once each time, until the stop', (t) => {
    t.mock.timers.enable({ apis: ['setInterval'] });
    const late = fake();
    for (const make of [() => { throw new Error('refused'); }, () => late]) {
        let beats = 0;
        const stop = every(() => { beats += 1; }, 10000, make);
        if (late.onerror) { late.onerror(); late.onerror && late.onerror(); late.onmessage(); }
        t.mock.timers.tick(30000);
        assert.equal(beats, 3);
        stop();
        t.mock.timers.tick(30000);
        assert.equal(beats, 3);
    }
});

test('the worker\'s own file beats at the pace it is told', () => {
    const said = [];
    const set = [];
    const self = { postMessage: (v) => said.push(v) };
    new Function('self', 'setInterval', readFileSync(new URL('../../../static/js/agents/beat-worker.js', import.meta.url), 'utf8'))(self, (fn, ms) => set.push([fn, ms]));
    self.onmessage({ data: 10000 });
    set[0][0]();
    assert.deepEqual([set[0][1], said.length], [10000, 1]);
});
