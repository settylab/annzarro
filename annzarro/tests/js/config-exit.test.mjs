// Importing config.js must not leave a ref'd timer behind: a Node process that
// only imports it has to exit by itself (it used to idle ~10 s on READY_MS).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';

const configUrl = new URL('../../../static/js/config.js', import.meta.url).href;

test("importing config.js leaves no ref'd timer and exits promptly", () => {
  const code = `
    const quiet = console.log; console.log = () => {}; console.error = () => {};
    await import(${JSON.stringify(configUrl)});
    await new Promise((r) => setImmediate(r));
    quiet(JSON.stringify(process.getActiveResourcesInfo().filter((n) => n === 'Timeout')));`;
  const r = spawnSync(process.execPath, ['--input-type=module', '-e', code],
    { encoding: 'utf8', timeout: 5000 });
  assert.equal(r.error, undefined, 'child did not exit within 5 s: ' + r.error);
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(JSON.parse(r.stdout.trim()), []);
});
