/**
 * A date is written one way (static/js/utils/day.js): 2026-12-09, with 14:05 where the time matters, in the user's own time zone
 * and in no country's own order. No module formats a date by the browser's language.
 *
 * Run:  node --test annzarro/tests/js/day.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { day, clock } from '../../../static/js/utils/day.js';

const ROOT = new URL('../../../static/js/', import.meta.url).pathname;

function walk(dir, out = []) {
    for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (name === 'vendor') continue;
        if (statSync(path).isDirectory()) walk(path, out);
        else if (path.endsWith('.js')) out.push(path);
    }
    return out;
}

test('a day and a time of day, from a Date, milliseconds or an ISO string', () => {
    const at = new Date(2026, 11, 9, 14, 5);
    assert.equal(day(at), '2026-12-09');
    assert.equal(clock(at), '14:05');
    assert.equal(day(at.getTime()), '2026-12-09');
    assert.equal(day('2026-01-02T03:04:00'), '2026-01-02');
    assert.equal(clock('2026-01-02T03:04:00'), '03:04');
});

test('a time that cannot be read is empty, never "Invalid Date"', () => {
    for (const bad of ['not a date', NaN, undefined]) {
        assert.equal(day(bad), '', String(bad));
        assert.equal(clock(bad), '', String(bad));
    }
});

test('no module writes a date in the language of the browser or of one country', () => {
    const bad = [];
    for (const file of walk(ROOT)) {
        readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
            if (/\.toLocale(Date|Time)String\(|Intl\.DateTimeFormat/.test(line)) bad.push(`${relative(ROOT, file)}:${i + 1}`);
        });
    }
    assert.deepEqual(bad, []);
});
