/**
 * Every key the page's code reads from a panel's configuration is one the panel schema describes. The schema is what the check of a panel set, the
 * view an agent is told and the card "What will change" go by: a key that is read and not described would change a plot and be named nowhere.
 *
 * The reads are found in the source by the name of what is read from (`config.x`, `cfg.x`, `setting.x`, `'x' in config`, `const { x } = config`);
 * a name that also stands for something else is listed in NOT_A_PANEL with what it is.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const JS = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'static', 'js');
const SCHEMA = JSON.parse(readFileSync(join(JS, 'panels', 'panel-schema.json'), 'utf8'));

const HOLDER = '(?:config|cfg|_config|_cfg|settings|_settings|setting|_setting|panelConfig|colorSetting)';
const READS = [
    new RegExp(`(?<![\\w.'"])(?:\\w+\\.)?${HOLDER}(?:\\(\\))?\\??\\.([A-Za-z_]\\w*)\\b(?!\\s*\\()`, 'g'),
    /getConfig\(\)\??\.([A-Za-z_]\w*)\b(?!\s*\()/g,
    new RegExp(`['"]([A-Za-z_]\\w*)['"] in (?:src|${HOLDER})\\b`, 'g'),
];
const TAKEN = new RegExp(`\\{([^{}=]*)\\}\\s*=\\s*(?:\\w+\\.)?${HOLDER}\\b(?!\\.)`, 'g');

function described() {
    const names = new Set();
    const walk = (value) => {
        if (!value || typeof value !== 'object') return;
        if (Array.isArray(value)) { value.forEach(walk); return; }
        if (value.keys && typeof value.keys === 'object' && !Array.isArray(value.keys)) Object.keys(value.keys).forEach((k) => names.add(k));
        for (const option of (value.look && value.look.options) || []) for (const k of [option.key, option.unlinkedKey]) if (k) k.split('.').forEach((part) => names.add(part));
        Object.values(value).forEach(walk);
    };
    walk(SCHEMA);
    Object.keys(SCHEMA.commonKeys).forEach((k) => names.add(k));
    return names;
}

function reads(files) {
    const found = new Map();
    const add = (key, where) => found.set(key, [...(found.get(key) || []), where]);
    for (const [file, text] of files) {
        text.split('\n').forEach((line, i) => {
            if (/^\s*(?:\*|\/\/|\/\*)/.test(line)) return;
            for (const pattern of READS) for (const m of line.matchAll(pattern)) add(m[1], `${file}:${i + 1}`);
            for (const m of line.matchAll(TAKEN)) for (const k of m[1].matchAll(/(?:^|,)\s*(\w+)\s*(?=[:,=]|$)/g)) add(k[1], `${file}:${i + 1}`);
        });
    }
    return found;
}

const sources = () => readdirSync(join(JS, 'panels'), { recursive: true }).map((f) => join('panels', f))
    .concat(readdirSync(join(JS, 'utils'), { recursive: true }).map((f) => join('utils', f)))
    .filter((f) => f.endsWith('.js')).map((f) => [f, readFileSync(join(JS, f), 'utf8')]);

/** Names read from something else that is called config, settings or setting, by what that is. */
const NOT_A_PANEL = {
    'the record of a panel, not its settings': ['_closed', 'active'],
    'a table while it is on screen': ['_tableId'],
    'the memory guard': ['buffersGb', 'crashedBuffers', 'enforce', 'heapGb', 'hostBytes', 'margin', 'totalGb'],
    'Plotly\u2019s own config': ['displayModeBar', 'modeBarButtonsToAdd', 'modeBarButtonsToRemove', 'toImageButtonOptions'],
    'DataTables': ['oApi', 'oLanguage'],
    'what the page asked the server for': ['annzarro_version', 'available', 'maxRows'],
    'an axis menu\u2019s request': ['axisId', 'option', 'optionKey'],
    'values worked out for a drawing': ['pointColor', 'scaling'],
    'a file name or the length of a list': ['js', 'length'],
    'an element of the page': ['element'],
    'written by the page alone, no part of a set (annzarro/agent/schema.py PAGE_KEYS)': ['namesOf'],
    'a group statistic\u2019s reference, kept as it is': ['follow'],
};

test('every key the page reads from a panel\u2019s settings is described by the schema', () => {
    const known = described(), other = new Set(Object.values(NOT_A_PANEL).flat());
    const missing = [...reads(sources())].filter(([key]) => !known.has(key) && !other.has(key)).map(([key, at]) => `${key} (${at[0]})`);
    assert.deepEqual(missing, [], 'describe the key in static/js/panels/schema/, or say in NOT_A_PANEL what it is read from');
});

test('the script sees the keys it is there for, and a new one', () => {
    const found = reads(sources());
    for (const key of ['hiddenLevels', 'cellScore', 'colorsPast', 'namesOf', 'history', 'hoverInfo']) assert.ok(found.has(key), key);
    const code = ['if (config.one) {', "'two' in cfg", 'const { three, four: x } = settings;', 'panel.getConfig().five', '_settings.six = 1;', '// config.seven', 'config.eight()'].join('\n');
    assert.deepEqual([...reads([['new.js', code]]).keys()].sort(), ['five', 'four', 'one', 'six', 'three', 'two']);
});

test('nothing is listed as no panel\u2019s that the schema describes or nobody reads', () => {
    const known = described(), found = reads(sources());
    assert.deepEqual(Object.values(NOT_A_PANEL).flat().filter((key) => known.has(key) || !found.has(key)), []);
});
