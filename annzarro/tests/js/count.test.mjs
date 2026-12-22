/**
 * A count is written one way (static/js/utils/count.js): 16,285, whatever the browser's language. No module formats a count by
 * the browser's own language, and none keeps a copy of the formatter.
 *
 * Run:  node --test annzarro/tests/js/count.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { count, countOrText } from '../../../static/js/utils/count.js';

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

test('a count has thousands separators', () => {
    assert.equal(count(16285), '16,285');
    assert.equal(count(999), '999');
    assert.equal(count('1234567'), '1,234,567');
});

test('no module formats a number by the language of the browser, or keeps its own copy of the count formatter', () => {
    const bad = [];
    for (const file of walk(ROOT)) {
        const rel = relative(ROOT, file);
        readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
            if (/\.toLocaleString\(\s*\)/.test(line)) bad.push(`${rel}:${i + 1}: toLocaleString() with no language`);
            if (rel !== 'utils/count.js' && /^(export )?const \w+ = \(n\) => Number\(n\)\.toLocaleString\('en-(US|GB)'\);/.test(line)) bad.push(`${rel}:${i + 1}: a copy of count()`);
        });
    }
    assert.deepEqual(bad, []);
});

test('the page header writes the number of genes as a count', () => {
    const main = readFileSync(join(ROOT, 'main.js'), 'utf8');
    assert.match(main, /getElementById\('gene-count'\)\.textContent = count\(/);
});

test('a value that is not a number is written as it is', () => {
    assert.equal(countOrText(16285), '16,285');
    assert.equal(countOrText('many'), 'many');
    assert.equal(countOrText(null), 'null');
});
