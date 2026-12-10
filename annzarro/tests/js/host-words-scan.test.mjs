/**
 * The desktop app never says "server", "host", "upload" or "remote" about itself (design-091-desktop-words.md): no string literal of
 * static/js says one of the four unless it is on the allowed list (annzarro/tests/js/host-words.allow.json) or comes from the table
 * (static/js/utils/host-words.json). This is what stops the list from growing back; the browser walk (test_desktop_words.py) only
 * sees what it reaches.
 *
 * A literal counts when it is prose: it holds a space, or starts with a capital (a label). Single lower-case tokens are identifiers
 * (a class, a key, a data attribute) and import paths are paths.
 *
 * Run:  node --test annzarro/tests/js/host-words-scan.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { literalsOf } from './lib-literals.mjs';

const ROOT = new URL('../../../static/js/', import.meta.url).pathname;
const ALLOW = JSON.parse(readFileSync(new URL('./host-words.allow.json', import.meta.url), 'utf8'));
const WORDS = /\b(servers?|upload\w*|host(ed|s)?|remote)\b/i;

function walk(dir, out = []) {
    for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path, out);
        else if (path.endsWith('.js')) out.push(path);
    }
    return out;
}

const isProse = (text) => /\s/.test(text) || /^[A-Z]/.test(text);
const isPath = (text) => /^\.{1,2}\//.test(text);

test('the tokenizer finds strings, templates (with substitutions), regular expressions and comments', () => {
    const found = literalsOf("const a = 'one'; // 'no'\nconst re = /'x\"/g; const b = `t ${f('in')} u`; /* 'no' */ const c = \"two\";").map((l) => l.text);
    assert.deepEqual(found, ['one', 'in', 't ', ' u', 'two'].sort((x, y) => found.indexOf(x) - found.indexOf(y)));
    assert.ok(['one', 'two', 'in'].every((t) => found.includes(t)));
    assert.ok(!found.includes('no') && !found.some((t) => t.includes("'x")));
});

test('no string of the app says server, host, upload or remote outside the allowed list', () => {
    const bad = [];
    for (const file of walk(ROOT)) {
        const rel = relative(ROOT, file);
        if ((ALLOW.paths).some((p) => rel.startsWith(p))) continue;
        const source = readFileSync(file, 'utf8');
        const lines = source.split('\n');
        for (const { line, text } of literalsOf(source)) {
            if (!WORDS.test(text) || isPath(text) || !isProse(text)) continue;
            if (/\bconsole\.(log|warn|error|info|debug)\(/.test(lines[line - 1] || '')) continue;      // the developer console is not the app's text
            const allowed = ALLOW.strings.some((a) => a.file === rel && text.includes(a.includes));
            if (!allowed) bad.push(`${rel}:${line}: ${text.slice(0, 120).replace(/\n/g, ' ')}`);
        }
    }
    assert.deepEqual(bad, [], `these strings say server, host, upload or remote: put them in utils/host-words.json, or on the allowed list with a reason:\n${bad.join('\n')}`);
});

test('every allowed string is still there (the list only shrinks)', () => {
    const stale = [];
    for (const a of ALLOW.strings) {
        const src = readFileSync(join(ROOT, a.file), 'utf8');
        if (!literalsOf(src).some((l) => l.text.includes(a.includes))) stale.push(`${a.file}: ${a.includes}`);
        assert.ok(a.why && a.why.length > 8, `${a.file}: ${a.includes} has no reason`);
    }
    assert.deepEqual(stale, [], 'allowed strings that no longer exist: remove them');
});
