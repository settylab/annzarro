/**
 * One placeholder style for the search boxes outside the tables: "Search <what>", with no ellipsis.
 *
 * Run:  node --test annzarro/tests/js/ui-words-placeholders.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (path) => readFileSync(new URL(`../../../${path}`, import.meta.url), 'utf8');
const FILES = ['templates/index.html', 'static/js/panels/gene-set.js', 'static/js/panels/gene-signature.js', 'static/js/panels/cell-grouping/group-grid.js',
    'static/js/utils/gene-paste-preview.js', 'static/js/utils/panel-surface.js'];

test('search boxes say "Search …" one way', () => {
    const found = FILES.flatMap((f) => [...read(f).matchAll(/placeholder[=:] ?["']((?:Search|Find)[^"']*)["']/g)].map((m) => m[1]));
    assert.ok(found.length >= 8, found.join());
    assert.deepEqual(found.filter((p) => !/^Search( [a-z ]+)?$/.test(p)), []);
});
