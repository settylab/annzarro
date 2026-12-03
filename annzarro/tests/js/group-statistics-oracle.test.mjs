// The Cell-Gene statistics oracle (tests/data/oracle/group_statistics.json) is what the browser's functions give now: the
// export script, run with --check, rewrites nothing. The server's Python port is held to the same file
// (annzarro/tests/core/test_group_statistics.py), so the two sides cannot drift apart unnoticed.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const SCRIPT = join(dirname(fileURLToPath(import.meta.url)), '..', 'data', 'oracle', 'export_group_statistics_json.mjs');

test('the group statistics oracle is what the browser computes today', () => {
    const out = execFileSync(process.execPath, [SCRIPT, '--check'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
    assert.match(out, /group_statistics\.json is current/);
});
