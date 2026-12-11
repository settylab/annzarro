// The F1 help (app/shortcut-help.js): every key has words, and the paste row says what the rules in force accept.
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, statusText: 'offline in test' });
const { Config } = await import('../../../static/js/config.js');
const { shortcutRows, undescribed, pasteLines, copiedText, OTHER_KEYS } = await import('../../../static/js/app/shortcut-help.js');
const { pasteSettings, matchRules, DEFAULT_RULES } = await import('../../../static/js/utils/paste-focus.js');

test('every key of the config has words in the help, so a new shortcut without an entry fails here', () => {
    assert.deepEqual(undescribed(Config.KEYBOARD_SHORTCUTS), []);
    assert.ok(Config.KEYBOARD_SHORTCUTS.COPY_PLOT, 'Ctrl/Cmd+C is listed');
});

test('the rows: the config keys on both platforms, the keys outside the config, and no Refresh in a browser', () => {
    const win = shortcutRows({ shortcuts: Config.KEYBOARD_SHORTCUTS, mac: false, desktop: false });
    const mac = shortcutRows({ shortcuts: Config.KEYBOARD_SHORTCUTS, mac: true, desktop: false });
    const by = (rows, name) => rows.find((r) => r.name === name);
    assert.deepEqual(by(win, 'COPY_PLOT').keys, ['Ctrl+C']);
    assert.deepEqual(by(mac, 'COPY_PLOT').keys, ['\u2318C']);
    assert.deepEqual(by(mac, 'paste').keys, ['\u2318V']);
    assert.ok(by(win, 'UNDO_VIEW') && by(win, 'REDO_VIEW') && by(win, 'COPY_HOVER') && by(win, 'move') && by(win, 'steps'));
    assert.match(by(mac, 'COPY_HOVER').action, /Paste it with \u2318V/, 'the platform glyph, as the keys column');
    assert.match(by(win, 'COPY_HOVER').action, /Paste it with Ctrl\+V/);
    assert.doesNotMatch(by(mac, 'COPY_HOVER').action, /Ctrl/);
    assert.equal(by(win, 'REFRESH_DATASETS'), undefined);
    assert.ok(by(shortcutRows({ shortcuts: Config.KEYBOARD_SHORTCUTS, mac: false, desktop: true }), 'REFRESH_DATASETS'));
    assert.equal(by(shortcutRows({ shortcuts: Config.KEYBOARD_SHORTCUTS, mac: false, desktop: true, refresh: false }), 'REFRESH_DATASETS'), undefined,
        'an administrator turned Refresh off: its key does nothing, so it is not listed');
    assert.equal(win.length, Object.keys(Config.KEYBOARD_SHORTCUTS).length - 3 + OTHER_KEYS.length, 'one row per key; BROWSER_COMPATIBLE, the desktop-only Refresh and the unlisted Ctrl+Shift+L left out');
    assert.deepEqual(by(win, 'LOAD_SESSION_KEY').keys, ['L']);
    assert.equal(by(win, 'LOAD_SESSION'), undefined, 'the chord browsers keep is not listed; L is');
    assert.match(by(win, 'COPY_PLOT').action, /selected text is copied as usual/);
});

const get = (values) => (key, fallback) => (key in values ? values[key] : fallback);

test('with the standard rule the row names it, says it is compatible with C, and the source is in the hover only', () => {
    const settings = pasteSettings(get({}));
    assert.notEqual(matchRules(copiedText('AAAC-1'), settings.rules), null, 'the default rule takes the hover label C writes');
    const [first, second] = pasteLines(settings);
    assert.equal(first.text, 'Set the focused cell or gene from the text in the clipboard, if it matches: a cell name, else a gene symbol or Ensembl ID. Compatible with the hover info copied with C.');
    assert.equal(second.text, 'A copied view or a dataset link is applied or opened too.');
    assert.equal(first.compat, true);
    assert.match(first.title, /The standard rule\. To change it: Settings, Features, Paste to focus/);
    assert.doesNotMatch(first.text, /Settings|administrator|outside/);
});

test('a rule that does not take C\'s text leaves the sentence about C out completely', () => {
    const rules = [{ pattern: '^(?<cell>[ACGT]+-1)$', dataset_match: 'prefix', enabled: true }];
    const [first] = pasteLines(pasteSettings(get({ 'ui.paste_focus.rules': rules })));
    assert.equal(matchRules(copiedText('AAAC-1'), rules), null);
    assert.equal(first.compat, false);
    assert.doesNotMatch(first.text, /hover info|C\b.*copied|Compatible/);
    assert.match(first.title, /Set by the administrator/);
    assert.equal(copiedText('c1'), 'c1\nx: 1.234\ny: -0.567');
});

test('custom rules are shown short with the whole pattern on hover; more than two give "and N more"; off and none are said', () => {
    const long = 'A'.repeat(80);
    const rules = [1, 2, 3, 4].map((n) => ({ pattern: `^(?<cell>${long}${n})$`, dataset_match: 'exact', enabled: true }));
    const lines = pasteLines(pasteSettings(get({ 'ui.paste_focus.rules': rules })));
    assert.match(lines[0].text, /pattern \^\(\?<cell>A+\u2026; or pattern/);
    assert.ok(lines[0].title.includes(long + '1') && lines[0].title.includes('exact'), 'the whole pattern is the hover');
    assert.match(lines[0].text, /, and 2 more\./);
    assert.ok(lines[0].title.includes(long + '4'), 'all of them in the hover');
    assert.match(lines[0].title, /Set by the administrator/);
    assert.match(pasteLines(pasteSettings(get({ 'ui.paste_focus.enabled': false })))[0].text, /switched off/);
    assert.match(pasteLines({ enabled: true, rules: [{ pattern: '(', enabled: true }] })[0].text, /no working rule/);
    assert.deepEqual(DEFAULT_RULES.length, 1);
});
