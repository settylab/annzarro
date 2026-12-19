import { test } from 'node:test';
import assert from 'node:assert/strict';

import { createReadyOpener } from '../../../static/js/app/open-when-ready.js';

const turn = () => new Promise(resolve => setImmediate(resolve));

test('a request before the panels are up opens once, when they are, with its own options', async () => {
    const opened = [];
    const opener = createReadyOpener((options) => { opened.push(options); });
    opener.request({ startFolder: '/data' });
    opener.request();
    await turn();
    assert.deepEqual(opened, [], 'nothing opens before the panels are up');
    opener.ready();
    await turn();
    assert.deepEqual(opened, [{ startFolder: '/data' }], 'the two requests are one');
});

test('once the panels are up every request opens, and a second ready changes nothing', async () => {
    const opened = [];
    const opener = createReadyOpener((options) => { opened.push(options); return 'open'; });
    opener.ready();
    opener.ready();
    assert.equal(await opener.request(), 'open');
    assert.equal(await opener.request(), 'open');
    assert.equal(opened.length, 2);
});
