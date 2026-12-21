/**
 * One word for one thing in the interface (static/js/utils/vocabulary.js holds the nouns; these are the rules it cannot hold):
 *
 * - an ellipsis is the one character "…", never three dots;
 * - the button that starts something again says "Retry", not "Try again" (a sentence may still say "try again"); the one
 *   exception is the button after a tried run was stopped at its limit, which the try-anyway design names "Try again": a new try
 *   of something that ran, not a repeat of something that failed;
 * - the user chooses: no text tells them to "pick" something, or to "Select a" thing from a list;
 * - the list of saved panel sets is not called sessions (a session is the autosaved state);
 * - a missing value is "no value" (the vocabulary's word), in a table cell too, never "N/A"; a menu with nothing to choose shows "—".
 *   A plot's own short form for hidden numbers, "Hide NaN" and "NaN hidden", is meant and stays.
 *
 * Read from the prose literals of static/js (a space, or a capital first), console lines left out, and from the templates.
 *
 * Run:  node --test annzarro/tests/js/interface-words-scan.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { literalsOf } from './lib-literals.mjs';

const JS = new URL('../../../static/js/', import.meta.url).pathname;
const TEMPLATES = new URL('../../../templates/', import.meta.url).pathname;
const CONSOLE = /\bconsole\.(log|info|warn|error|debug)\(/;
const RULES = [
    ['three dots for an ellipsis', /[A-Za-z]\.\.\.(\s|$|<)/],
    ['"Try again" as a button', /^Try again$/],
    ['"pick" for choose', /\b[Pp]ick(s|ed)?\b(?!-)(?! up)/],
    ['"Select a" for choose', /\bSelect an? /],
    ['"sessions" for saved panel sets', /Loading sessions/],
    ['"N/A" for no value', /\bN\/A\b/]
];
/**
 * Texts the loading display replaces (design of 2026-12-20, not merged when this was written): the header's three steps
 * "Loading." "Loading.." "Loading..." and the hidden text of Bootstrap's spinner. Remove the entry once they are gone.
 */
const LOADING_DISPLAY = (rel, text) => (rel === 'main.js' && text === 'Loading...') || /visually-hidden">Loading\.\.\.</.test(text);
/** The one "Try again" that is meant: after a stopped tried run (utils/source-notices.js, state 'stopped'). */
const TRIED_RUN = (rel, text, src) => rel === 'utils/source-notices.js' && text === 'Try again' && src.split("'Try again'").length === 2;
/** Not an instruction to the user: a random draw, and the name of a class. */
const NOT_AN_INSTRUCTION = /picked at random|gl-canvas-pick|^picked$/;

function walk(dir, ext, out = []) {
    for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (name === 'vendor') continue;
        if (statSync(path).isDirectory()) walk(path, ext, out);
        else if (path.endsWith(ext)) out.push(path);
    }
    return out;
}

const isProse = (text) => /\s/.test(text) || /^[A-Z]/.test(text);
const broken = (text) => { const rule = RULES.find(([, rx]) => rx.test(text) && !NOT_AN_INSTRUCTION.test(text)); return rule ? rule[0] : null; };

test('the rules see what they are for', () => {
    assert.equal(broken('Loading palettes...'), 'three dots for an ellipsis');
    assert.equal(broken('Try again'), '"Try again" as a button');
    assert.equal(broken('Reload the page to try again.'), null);
    assert.equal(broken('Pick a gene table as the source.'), '"pick" for choose');
    assert.equal(broken('Select a dataset to see what it holds.'), '"Select a" for choose');
    assert.equal(broken('per swarm, picked at random with a fixed seed.'), null);
    assert.equal(broken('Loading panel sets…'), null);
    assert.equal(broken('<span class="text-muted">N/A</span>'), '"N/A" for no value');
    assert.equal(broken('Hide NaN'), null);
});

test('no text of the interface breaks a rule', () => {
    const bad = [];
    for (const file of [...walk(JS, '.js'), ...walk(JS, '.json')]) {
        const rel = relative(JS, file);
        const src = readFileSync(file, 'utf8');
        const lines = src.split('\n');
        for (const { line, text } of literalsOf(src)) {
            if (!isProse(text) || CONSOLE.test(lines[line - 1]) || LOADING_DISPLAY(rel, text) || TRIED_RUN(rel, text, src)) continue;
            const rule = broken(text);
            if (rule) bad.push(`${rel}:${line}: ${rule}: ${text.trim().slice(0, 80)}`);
        }
    }
    for (const file of walk(TEMPLATES, '.html')) {
        readFileSync(file, 'utf8').split('\n').forEach((raw, i) => {
            const rule = broken(raw.replace(/\{#.*?#\}|<!--.*?-->/g, ''));
            if (rule) bad.push(`${relative(TEMPLATES, file)}:${i + 1}: ${rule}: ${raw.trim().slice(0, 80)}`);
        });
    }
    assert.deepEqual(bad, []);
});
