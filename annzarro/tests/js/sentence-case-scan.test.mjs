/**
 * Buttons and control labels are written in sentence case: only the first word has a capital ("Plot options", "Save panel set").
 * Names keep theirs: a panel's name (Cell Plot, Gene Table), an acronym (UMAP, CSV, NaN), a product, a palette, a key of the keyboard,
 * and a control named inside a sentence ("Turn on Hole"). The desktop app's native menu bar is not looked at: it follows the system's
 * Title Case.
 *
 * What is looked at: every short piece of text (two to five words, starting with a capital) of static/js, the templates and the desktop
 * app's own pages, as the page shows it. A piece fails when a later word starts with a capital and is not a name listed here. A new name is added to NAMES with
 * what it is; a new label is written in sentence case.
 *
 * Run:  node --test annzarro/tests/js/sentence-case-scan.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { literalsOf } from './lib-literals.mjs';

const JS = new URL('../../../static/js/', import.meta.url).pathname;
const TEMPLATES = new URL('../../../templates/', import.meta.url).pathname;
const ROOT = new URL('../../../', import.meta.url).pathname;
const DESKTOP = new URL('../../desktop/electron/', import.meta.url).pathname;   // the desktop app's own pages
const CONSOLE = /\bconsole\.(log|info|warn|error|debug)\(/;   // a line written to the console is not interface

/** Names of more than one word, taken out before the words are looked at. */
const PHRASES = [
    // the panels
    'Cell Plot', 'Gene Plot', 'Cell Table', 'Gene Table', 'Cell-Gene Plot', 'Cell Count Plot', 'Cell Count', 'Cell Grouping', 'Gene Set Analysis', 'Gene Signature',
    // fonts, institutions, services and their collections
    'Open Sans', 'Helvetica Neue', 'Times New Roman', 'Fred Hutch Cancer Center', 'Setty Lab', 'Google Scholar', 'Human Protein Atlas', 'NCBI Gene', 'NCBI Taxonomy',
    'GWAS Catalog', 'Open Targets', 'MSigDB Hallmark', 'Reactome Pathways', 'PanglaoDB Augmented', 'GO Biological Process', 'GO Cellular Component', 'GO Molecular Function',
    'GO Component', 'GO Function', 'GO Process', 'Apple M3 Max',
    // palettes
    'Dutch Field', 'Retro Metro', 'River Nights', 'Spring Pastels', 'Paul Tol',
    // a command of the desktop app's native menu, quoted in a sentence
    'Check for Updates Automatically'
];
/** Single words that are names: products, palettes, institutions. */
const NAMES = new Set(['Chroma', 'Viridis', 'Greys', 'Blues', 'Reds', 'Greens', 'Accent', 'Paired', 'Python', 'Euclidean', 'Mac', 'Hutch', 'Ensembl', 'Entrez', 'Okabe-Ito']);
/** A key of the keyboard written with its modifier (Alt+Up, Control+Shift+Z, Ctrl/Cmd-click, Shift+F10). */
const CHORD = /\b(?:(?:Alt|Control|Ctrl|Shift|Meta|Cmd)[+/])+[A-Za-z0-9-]+/g;
/** Short sentences that name a control, or a key by itself. Listed whole, so that no name in them lets a label through elsewhere. */
const SENTENCES = new Set([
    'Choose Quit to stop it', 'AnnZarro credit in About', 'Fred Hutch logo in About', 'Enter or Space drops it',
    'Choose one in Focused gene', 'Remove the Genes half', 'Remove the One-row half', 'Same as Color used', 'Enter Space F2 E Shift+F10', 'Up/Down',
    'Use Tick all', 'Needs Equal aspect', 'On Default', 'Under Log', 'What the Load buttons do', 'Turn on Reverse for light',
    'Combining needs Dataset colors', 'Turn on Hole', 'Choose Groups first', 'The Gene legend is shown', 'The Group legend is off',
    'Scale changed to None', 'Use it for Color', 'Same as Color', 'Show as Heatmap', 'Remove Color by', 'Same as All groups',
    'The content is the About',
    'Run the agent in Windows', 'Added to Current panels', 'Copy Python', 'Press Copy Python again', 'Close the Agents panel',
    // sentences of the panel schema that name a control, a color map or a setting
    'The Color by', 'The Links list', 'The Links section', 'Picnic or Bluered', 'Min and Max where set'
]);

function walk(dir, ext, out = []) {
    for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (name === 'vendor') continue;
        if (statSync(path).isDirectory()) walk(path, ext, out);
        else if (path.endsWith(ext)) out.push(path);
    }
    return out;
}

/** What a reader sees of a piece of HTML: its text and the attributes that are read out. */
const readable = (html) => {
    const plain = html.replace(/\{#.*?#\}|<!--[\s\S]*?-->/g, '');
    return [plain.replace(/<[^>]*>?/g, '|').replace(/^[^<|]*>/, '|'), ...[...plain.matchAll(/\b(?:title|aria-label|placeholder|alt)="([^"]*)"/g)].map((m) => m[1])];
};

/** The word of a label that has a capital it should not have; null for a piece that is fine or is not a label. */
export function titleCased(piece) {
    let text = piece.trim().replace(/[…▾⟳✓+]+$/, '').trim();
    if (!/^[A-Z]/.test(text) || text.split(' ').length > 5) return null;
    if (SENTENCES.has(text)) return null;
    text = text.replace(CHORD, '·');
    for (const name of PHRASES) text = text.split(name).join('·');
    const words = text.split(/[ /+]+/);
    if (words.length < 2) return null;
    // a word of a capital and small letters; a code name (Dark2, YlGnBu, WebGL) is not a word of a label
    const plain = (w) => w.replace(/[^A-Za-z0-9-]+$/, '').replace(/['’]s$/, '');
    return words.slice(1).find((w) => /^[A-Z][a-z]+(-[A-Za-z][a-z]+)*$/.test(plain(w)) && !NAMES.has(plain(w))) || null;
}

const pieces = (text) => (/<[a-z!/]/i.test(text) ? readable(text) : [text]).flatMap((t) => t.split(/[|<>\n.:;,(){}"=]+| - /));

test('the scan sees a Title Case label and lets names through', () => {
    assert.equal(titleCased('Plot Options'), 'Options');
    assert.equal(titleCased('Save Panel Set…'), 'Panel');
    assert.equal(titleCased('Plot options'), null);
    assert.equal(titleCased('Add Gene Table'), null);
    assert.equal(titleCased('Export CSV'), null);
    assert.equal(titleCased('Hide NaN'), null);
    assert.equal(titleCased('Turn on Hole'), null);
    assert.equal(titleCased('Clear All'), 'All');                  // a control's name lets only its own sentence through
    assert.equal(titleCased('Add Group'), 'Group');
    assert.equal(titleCased('Alt+Up'), null);
    assert.deepEqual(pieces('<button title="Hide Controls">Share Link</button>').map(titleCased).filter(Boolean), ['Link', 'Controls']);
});

test('no button or control label of the interface is in Title Case', () => {
    const bad = [];
    for (const file of walk(JS, '.js')) {
        const src = readFileSync(file, 'utf8');
        const lines = src.split('\n');
        for (const { line, text } of literalsOf(src)) {
            if (CONSOLE.test(lines[line - 1]) || text.length > 2000) continue;
            for (const piece of pieces(text)) if (titleCased(piece)) bad.push(`${relative(JS, file)}:${line}: ${piece.trim()}`);
        }
    }
    const desktopPages = readdirSync(DESKTOP).filter((n) => n.endsWith('.html')).map((n) => join(DESKTOP, n));
    for (const file of [...walk(TEMPLATES, '.html'), ...desktopPages]) {
        readFileSync(file, 'utf8').split('\n').forEach((raw, i) => {
            for (const piece of pieces(raw)) if (titleCased(piece)) bad.push(`${relative(ROOT, file)}:${i + 1}: ${piece.trim()}`);
        });
    }
    assert.deepEqual(bad, []);
});
