/**
 * The interface is written in US English: no string of static/js that is prose (it holds a space, or starts with a capital) holds a
 * British spelling, and no template either. Comments, identifiers, keys and class names are not interface and are not looked at.
 *
 * Lines written to the console are not interface either. The names of color maps keep their own spelling (utils/colour-info.js, config.js).
 *
 * Run:  node --test annzarro/tests/js/us-spelling-scan.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { literalsOf } from './lib-literals.mjs';

const JS = new URL('../../../static/js/', import.meta.url).pathname;
const TEMPLATES = new URL('../../../templates/', import.meta.url).pathname;
const BRITISH = /\b(colou?red|colour\w*|recolour\w*|grey\w*|centre[ds]?|centring|licen[c]e[ds]?|cancell(ed|ing)|labell(ed|ing)|analys(e[sd]?|ing)|normalis\w+|organis(e[ds]?|ing|ations?)|recognis\w+|initialis\w+|summaris\w+|visualis\w+|behaviour\w*|neighbour\w*|favourite\w*|catalogue\w*|dialogue\w*|modell(ed|ing)|travell(ed|ing))\b/i;
const US_FORMS = /\bcolored\b/i;   // the first alternative also matches the US word
/** Greys is the name of a color map (Plotly's and matplotlib's own spelling), which the user types and reads as it is. */
const NAMES = /\b(Greys|gist_grey|grey)\b/g;
const CONSOLE = /\bconsole\.(log|info|warn|error|debug)\(/;   // a line written to the console is not interface

function walk(dir, ext, out = []) {
    for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (name === 'vendor') continue;
        if (statSync(path).isDirectory()) walk(path, ext, out);
        else if (path.endsWith(ext)) out.push(path);
    }
    return out;
}

const isProse = (text) => /\s/.test(text) || /^[A-Z][a-z]/.test(text);
const isCode = (text) => /^\.{1,2}\//.test(text) || /^[#.[]/.test(text) || /[<>{}=;]|\$\(|=>/.test(text) && !/[.!?…]$|^[A-Z]/.test(text.trim());
/** What a reader sees of a piece of HTML: its text (comments, tags and attributes left out) and the attributes that are read out. */
const readable = (html) => {
    const plain = html.replace(/\{#.*?#\}|<!--[\s\S]*?-->/g, '');
    return [plain.replace(/<[^>]*>?/g, ' ').replace(/^[^<]*>/, ' '), ...[...plain.matchAll(/\b(?:title|aria-label|placeholder|alt)="([^"]*)"/g)].map((m) => m[1])];
};
const british = (text, names = false) => { const m = BRITISH.exec(text.replace(US_FORMS, '').replace(names ? NAMES : US_FORMS, '')); return m ? m[0] : null; };

test('the scan sees a British word in prose and not in an identifier', () => {
    assert.equal(british('Loading cancelled'), 'cancelled');
    assert.equal(british('colored by cell type'), null);
    assert.equal(british('The grey points'), 'grey');
    assert.ok(!isProse('ctl-no-colour') && isProse('Colour theme'));
});

test('no string of the interface is spelled the British way', () => {
    const bad = [];
    for (const file of walk(JS, '.js')) {
        const rel = relative(JS, file);
        const src = readFileSync(file, 'utf8');
        const lines = src.split('\n');
        for (const { line, text } of literalsOf(src)) {
            if (!isProse(text) || CONSOLE.test(lines[line - 1])) continue;
            // a piece of markup is read as the page shows it: the text between its tags and its title, label and placeholder
            const read = /<[a-z!/]/i.test(text) ? readable(text) : (isCode(text) ? [] : [text]);
            const word = read.map((t) => british(t, rel === 'utils/colour-info.js' || rel === 'config.js')).find(Boolean);
            if (word) bad.push(`${rel}:${line}: ${word}: ${text.trim().slice(0, 90)}`);
        }
    }
    assert.deepEqual(bad, []);
});

test('no template is spelled the British way', () => {
    const bad = [];
    for (const file of walk(TEMPLATES, '.html')) {
        readFileSync(file, 'utf8').split('\n').forEach((raw, i) => {
            // what is read: text between tags and the title, label and placeholder attributes (comments and class names are not)
            for (const text of readable(raw)) { const word = british(text); if (word) bad.push(`${relative(TEMPLATES, file)}:${i + 1}: ${word}: ${text.trim().slice(0, 90)}`); }
        });
    }
    assert.deepEqual(bad, []);
});
