/**
 * Widgets for the Settings tab, generated from the policy registry
 * (design 10.3, 10.6): one row per key, a widget chosen by the key's type, a
 * source badge, a lock or read-only state, and "reset to inherited".
 *
 * A key as served by GET /api/v1/admin/policy:
 *   {name, type, default, scope, area, description, combine, outbound_hosts_now,
 *    restart, locked, value, source, config_value}
 * `type` is {kind, ...}: bool; enum {choices}; int|float {min, max};
 * hosts; paths; subset {choices} (choices are ids or {id, label, host}).
 * A bare string is read as {kind}.
 *
 * The pure helpers (typeSpec, validateValue, formatValue, groupByArea,
 * keyState) run under `node --test`; the renderers build DOM through dom.js.
 */

import { h, setChildren, badge } from './dom.js';
import { keyHelp } from './help-catalog.js';
import { renderPasteRules } from './paste-rules.js';

/** Order and titles of the registry's `area` values; an unknown area follows, titled from its name. */
export const AREAS = [
    ['panels', 'Panels'],
    ['outbound', 'Outbound'],
    ['data', 'Data'],
    ['features', 'Features'],
    ['limits', 'Limits'],
    ['display', 'Plot display'],
];

const SOURCE_TONE = { default: 'secondary', config: 'info', env: 'warning', admin: 'primary', user: 'primary', forced: 'danger' };
const SOURCE_TITLE = {
    env: 'An environment variable of the server overrides the config file',
    forced: 'Forced by another setting, for example Gene Set Analysis: no external services',
};

/**
 * @param {Object|string} type - a key's `type`
 * @returns {{kind: string, choices: Array, min: (number|null), max: (number|null)}}
 */
export function typeSpec(type) {
    const t = typeof type === 'string' ? { kind: type } : (type || {});
    return {
        kind: String(t.kind || t.name || 'text').toLowerCase(),
        choices: Array.isArray(t.choices) ? t.choices : [],
        min: typeof t.min === 'number' ? t.min : null,
        max: typeof t.max === 'number' ? t.max : null,
    };
}

/** The id and label of a choice that is a plain id or {id, label, host}. */
export function choiceOf(choice) {
    if (choice && typeof choice === 'object') {
        return { id: String(choice.id), label: String(choice.label || choice.id), host: choice.host || '' };
    }
    return { id: String(choice), label: String(choice), host: '' };
}

/**
 * Check a value against its type before it is sent; the server checks again.
 * @param {Object|string} type
 * @param {*} value
 * @returns {string|null} the problem, or null when acceptable
 */
export function validateValue(type, value) {
    const spec = typeSpec(type);
    switch (spec.kind) {
        case 'bool':
            return typeof value === 'boolean' ? null : 'Must be on or off.';
        case 'int':
        case 'float': {
            if (typeof value !== 'number' || !Number.isFinite(value)) return 'Enter a number.';
            if (spec.kind === 'int' && !Number.isInteger(value)) return 'Enter a whole number.';
            if (spec.min !== null && value < spec.min) return `At least ${spec.min}.`;
            if (spec.max !== null && value > spec.max) return `At most ${spec.max}.`;
            return null;
        }
        case 'enum':
            return spec.choices.some((c) => choiceOf(c).id === value) ? null : 'Pick one of the listed values.';
        case 'subset':
            return Array.isArray(value) && value.every((v) => spec.choices.some((c) => choiceOf(c).id === v))
                ? null : 'Pick from the listed values.';
        case 'hosts':
            if (!Array.isArray(value)) return 'Enter a list of hosts.';
            return value.every((v) => /^[A-Za-z0-9.-]+(:\d+)?$/.test(v)) ? null : 'Hosts are bare names such as example.org.';
        case 'paste_rules':
            return Array.isArray(value) ? null : 'Enter a list of rules.';
        case 'paths':
            if (!Array.isArray(value)) return 'Enter a list of paths.';
            return value.every((v) => typeof v === 'string' && v.startsWith('/')) ? null : 'Paths must be absolute.';
        default:
            return null;
    }
}

/**
 * A value as read-only text.
 * @param {Object|string} type
 * @param {*} value
 * @returns {string}
 */
export function formatValue(type, value) {
    const spec = typeSpec(type);
    if (value === null || value === undefined) return 'not set';
    if (spec.kind === 'bool') return value ? 'on' : 'off';
    if (spec.kind === 'paste_rules') return Array.isArray(value) ? `${value.length} rule${value.length === 1 ? '' : 's'}` : 'not set';
    if (Array.isArray(value)) return value.length ? value.join(', ') : 'none';
    return String(value);
}

/**
 * How a key may be edited.
 * @param {Object} key
 * @param {{frozen: string}} [opts] - a reason that rules out editing whatever the key is
 * @returns {{editable: boolean, note: string}} `note` says why it is not
 */
export function keyState(key, { frozen = '' } = {}) {
    if (frozen) return { editable: false, note: frozen };
    if (key.restart) return { editable: false, note: 'change in the config file and restart' };
    if (key.scope === 'config') return { editable: false, note: 'read-only, from the config file' };
    if (key.locked) return { editable: false, note: 'locked by the config file' };
    return { editable: true, note: '' };
}

/** Keys shown in this order ahead of the alphabetical rest of their area (the point style, size before opacity). */
const KEY_ORDER = ['ui.defaults.auto_opacity_level', 'ui.defaults.auto_size_scale', 'ui.defaults.point_size',
    'ui.defaults.point_opacity'];
const keyRank = (key) => (KEY_ORDER.includes(key.name) ? KEY_ORDER.indexOf(key.name) : KEY_ORDER.length);

/**
 * Keys by area, in AREAS order and then by name; areas with no key are left out.
 * @param {Array<Object>} keys
 * @returns {Array<{area: string, title: string, keys: Array<Object>}>}
 */
export function groupByArea(keys) {
    const byArea = new Map();
    for (const key of keys) {
        const area = key.area || 'other';
        if (!byArea.has(area)) byArea.set(area, []);
        byArea.get(area).push(key);
    }
    const order = AREAS.map(([a]) => a);
    const names = Object.fromEntries(AREAS);
    return [...byArea.keys()]
        .sort((a, b) => {
            const ia = order.indexOf(a);
            const ib = order.indexOf(b);
            return (ia < 0 ? order.length : ia) - (ib < 0 ? order.length : ib) || a.localeCompare(b);
        })
        .map((area) => ({
            area,
            title: names[area] || area.charAt(0).toUpperCase() + area.slice(1),
            keys: byArea.get(area).sort((a, b) => keyRank(a) - keyRank(b) || a.name.localeCompare(b.name)),
        }));
}

/** The order of the Limits headings the server sends (annzarro/core/cost_limits.py GROUPS, server/limits.py); a
 *  heading not listed here follows them, in the order it first appears. */
const SUBGROUP_ORDER = ['When to ask and refuse', 'Groupings, matrices and grids', 'Drawn and exported in the browser',
    'Server resources'];

/**
 * An area's keys under their headings (`subgroup`), the keys with none first, under no heading.
 * @param {Array<Object>} keys - one area's, in their order
 * @returns {Array<{title: string, keys: Array<Object>}>}
 */
export function subgroupsOf(keys) {
    const by = new Map();
    for (const key of keys) {
        const title = typeof key.subgroup === 'string' ? key.subgroup : '';
        if (!by.has(title)) by.set(title, []);
        by.get(title).push(key);
    }
    const rank = (t) => (t === '' ? -1 : (SUBGROUP_ORDER.indexOf(t) < 0 ? SUBGROUP_ORDER.length : SUBGROUP_ORDER.indexOf(t)));
    const titles = [...by.keys()].sort((a, b) => rank(a) - rank(b));
    return titles.map((title) => ({ title, keys: by.get(title) }));
}

/**
 * The keys of a block that the admin set and may reset: "Reset all" clears these from the admin's layer, and each
 * returns to the config file's value or its default.
 * @param {Array<Object>} keys
 * @returns {string[]} their names
 */
export function adminSet(keys) {
    return keys.filter((k) => keyState(k).editable && k.source === 'admin').map((k) => k.name);
}

/** The label shown for a key: its name without the area prefix it is grouped under. */
export function keyLabel(key) {
    const parts = key.name.split('.');
    return parts.length > 1 ? parts.slice(1).join('.') : key.name;
}

/** Whether two policy values are the same (they are JSON: scalars and lists). */
export function sameValue(a, b) {
    return JSON.stringify(a) === JSON.stringify(b);
}

/**
 * What "reset to inherited" returns to, for a row of the layer being edited.
 * @param {Object} key
 * @param {string} layer - "admin" (the Settings tab) or "user" (a user's overrides)
 * @returns {{set: boolean, inherited: *, capped: boolean}} `set`: the layer holds a value
 *          that counts; `capped`: a lower layer keeps the effective value from being that value
 */
export function layerState(key, layer) {
    let inherited = key.inherited;
    if (!inherited && layer === 'admin' && key.source === 'admin') {
        // an older server sends no per-layer breakdown: the layer below the admin is the config, then the default
        inherited = { admin: key.config_value !== undefined ? key.config_value : key.default };
    }
    inherited = inherited || {};
    const set = Object.prototype.hasOwnProperty.call(inherited, layer);
    const own = layer === 'user' ? key.override : (key.layers || {})[layer];
    return {
        set,
        inherited: set ? inherited[layer] : key.value,
        capped: set && own !== undefined && own !== null && !sameValue(own, key.value),
    };
}

/** Sentences for the reasons the server gives for a stored value it ignores. */
export const ISSUE_TEXT = {
    unknown_key: 'not a setting this version knows',
    bad_type: 'has the wrong type',
    out_of_range: 'is out of range',
    bad_choice: 'is not an allowed value',
    config_scope: 'can only be set in the config file',
    server_scope: 'is server-wide, not per user',
    locked_by_config: 'is locked by the config file',
    admin_user: 'is an override on an administrator, which has no effect',
};

/** What a refused change says on its row, by the server's reason for that setting. */
export const REFUSAL_TEXT = {
    unknown_key: 'This server does not know this setting.',
    bad_type: 'The value has the wrong type.',
    out_of_range: 'The value is out of range.',
    bad_choice: 'That is not one of the allowed values.',
    locked_by_config: 'The config file locks this setting.',
    config_scope: 'This can only be changed in the config file.',
    server_scope: 'This setting is server-wide and cannot be set per user.',
    config_ceiling: 'The config file does not allow a wider value than it sets.',
    admin_user: 'Administrators have no per-user overrides.',
    out_of_order: 'This limit must stay in order with another: live update ≤ ask first ≤ refuse.',
};

/**
 * Editor for a list of strings (hosts, paths).
 * @param {string[]} values
 * @param {function(string[]): void} commit
 * @param {Object} opts - {disabled, placeholder, mono}
 */
function listEditor(values, commit, { disabled, placeholder }) {
    const current = Array.isArray(values) ? values.slice() : [];
    const list = h('ul', { class: 'list-unstyled mb-1 policy-list' }, current.map((v, i) => h('li', { class: 'd-flex align-items-center gap-2' },
        h('code', { text: v }),
        disabled ? null : h('button', {
            type: 'button', class: 'btn btn-sm btn-link text-danger p-0', 'aria-label': `Remove ${v}`, title: 'Remove',
            onclick: () => commit(current.filter((_, j) => j !== i)),
        }, h('i', { class: 'fas fa-times', 'aria-hidden': 'true' })))));
    if (disabled) return h('div', null, current.length ? list : h('span', { class: 'text-muted', text: 'none' }));
    const input = h('input', { type: 'text', class: 'form-control form-control-sm', placeholder, 'aria-label': 'Add an entry', oninput: () => input.toggleAttribute('data-unsaved', input.value.trim() !== '') });
    const add = () => {
        const v = input.value.trim();
        if (v && !current.includes(v)) commit([...current, v]);
    };
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); input.blur(); add(); }
    });
    return h('div', null, list, h('div', { class: 'input-group input-group-sm' }, input,
        h('button', { type: 'button', class: 'btn btn-outline-secondary', text: 'Add', onclick: add })));
}

/**
 * The ids of an enum that is On/Off in meaning, or null. The rule: exactly two offered choices
 * whose labels (a plain id is its own label), trimmed and case-insensitive, are "on" and "off".
 * It reads the offered choices, not the storage type, so the desktop's narrowed `dataset.refresh`
 * (ids all/off, labelled On/Off) draws as the same switch as a boolean key.
 * @returns {{on: string, off: string}|null}
 */
export function onOffChoices(spec) {
    if (spec.kind !== 'enum' || spec.choices.length !== 2) return null;
    const byLabel = {};
    spec.choices.map(choiceOf).forEach(({ id, label }) => { byLabel[label.trim().toLowerCase()] = id; });
    return byLabel.on !== undefined && byLabel.off !== undefined ? { on: byLabel.on, off: byLabel.off } : null;
}

/** The switch of a boolean key and of an On/Off enum; `toValue(checked)` maps it to the value to store. */
function renderSwitch(key, id, disabled, commit, isOn, toValue) {
    return h('div', { class: 'form-check form-switch' },
        h('input', {
            class: 'form-check-input', type: 'checkbox', role: 'switch', id, checked: isOn, disabled,
            onchange: (e) => commit(toValue(Boolean(e.target.checked)), () => { e.target.checked = isOn; }),
        }),
        h('label', { class: 'form-check-label', for: id, text: isOn ? 'on' : 'off' }));
}

/**
 * The input for one key. `commit(value, revert)` is called with a validated
 * value and a function that puts the input back as it was (for a refused
 * change); `fail(message)` shows a client-side problem.
 * @param {Object} key
 * @param {boolean} disabled
 * @param {function(*): void} commit
 * @param {function(string): void} fail
 * @returns {HTMLElement}
 */
export function renderControl(key, disabled, commit, fail) {
    const spec = typeSpec(key.type);
    const id = `policy-${key.name.replace(/[^A-Za-z0-9_-]/g, '-')}`;
    switch (spec.kind) {
        case 'bool':
            return renderSwitch(key, id, disabled, commit, key.value === true, (on) => on);
        case 'enum': {
            const onOff = onOffChoices(spec);
            if (onOff) return renderSwitch(key, id, disabled, commit, key.value === onOff.on, (on) => (on ? onOff.on : onOff.off));
            return h('select', {
                class: 'form-select form-select-sm', id, disabled, 'aria-label': key.name,
                onchange: (e) => commit(e.target.value, () => { e.target.value = key.value; }),
            }, spec.choices.map((c) => {
                const { id: cid, label } = choiceOf(c);
                return h('option', { value: cid, selected: cid === key.value, text: label });
            }));
        }
        case 'int':
        case 'float': {
            const input = h('input', {
                class: 'form-control form-control-sm', type: 'number', id, disabled, 'aria-label': key.name,
                value: key.value === null || key.value === undefined ? '' : String(key.value),
                min: spec.min, max: spec.max, step: spec.kind === 'int' ? '1' : 'any',
            });
            // sent when the field is left, which Enter does: an arrow key held down is one change. A window that loses the focus leaves no field.
            let sent = input.value;
            input.addEventListener('keydown', (e) => { if (e.key === 'Enter') input.blur(); });
            input.addEventListener('blur', () => {
                if (input.value === sent || globalThis.document.activeElement === input) return;
                const n = input.value === '' ? NaN : Number(input.value);
                const problem = validateValue(key.type, n);
                if (problem) { fail(problem); return; }
                sent = input.value;
                commit(n, () => { input.value = sent = key.value === null || key.value === undefined ? '' : String(key.value); });
            });
            return input;
        }
        case 'subset': {
            const selected = new Set(Array.isArray(key.value) ? key.value : []);
            return h('div', null, spec.choices.map((c) => {
                const { id: cid, label, host } = choiceOf(c);
                const box = `${id}-${cid}`;
                return h('div', { class: 'form-check' },
                    h('input', {
                        class: 'form-check-input', type: 'checkbox', id: box, checked: selected.has(cid), disabled,
                        onchange: (e) => {
                            const next = new Set(selected);
                            if (e.target.checked) next.add(cid); else next.delete(cid);
                            commit(spec.choices.map((x) => choiceOf(x).id).filter((x) => next.has(x)),
                                () => { e.target.checked = selected.has(cid); });
                        },
                    }),
                    h('label', { class: 'form-check-label', for: box }, label, host ? h('span', { class: 'text-muted ms-2 small', text: host }) : null));
            }));
        }
        case 'hosts':
        case 'paths':
            return listEditor(key.value, (next) => {
                const problem = validateValue(key.type, next);
                if (problem) fail(problem);
                else commit(next);
            }, { disabled, placeholder: spec.kind === 'hosts' ? 'host.example.org' : '/absolute/path' });
        case 'paste_rules':
            return renderPasteRules(key, disabled, commit, fail);
        default:
            return h('code', { text: formatValue(key.type, key.value) });
    }
}

/**
 * One settings row.
 * @param {Object} key - a key of GET /admin/policy (or of GET /admin/users/<u>/policy)
 * @param {Object} handlers
 * @param {function(string, *): Promise<*>} handlers.onChange - called with
 *        (name, value), or (name, null) to reset to the inherited value; a
 *        rejection with `fieldErrors` or a message is shown on the row; `handlers.onRefused(name, sentence)` is told what the row's own check refuses
 * @param {string} [handlers.layer] - "admin" (default) or "user": which stored
 *        layer the row edits
 * @param {string} [handlers.frozen] - a reason this whole block cannot be edited
 * @returns {HTMLElement}
 */
export function renderPolicyRow(key, { onChange, onRefused = () => {}, layer = 'admin', frozen = '', sourceLabels = {}, hostsLabel = 'Browsers may contact', showKeyNames = true, notes = {} } = {}) {
    const state = keyState(key, { frozen });
    const note = notes[state.note] || state.note;
    const own = layerState(key, layer);
    const message = h('div', { class: 'invalid-feedback d-block', role: 'alert', hidden: true });
    const fail = (text) => {
        message.textContent = text;
        message.hidden = !text;
    };
    const refuse = (text) => { fail(text); if (text) onRefused(key.name, text); };
    const run = async (value, revert) => {
        fail('');
        try {
            await onChange(key.name, value);
        } catch (e) {
            const field = e && e.fieldErrors && e.fieldErrors[key.name];
            // a limit out of order: the server's sentence names the other limit and its value
            const said = field === 'out_of_order' && e.body && e.body.messages ? e.body.messages[key.name] : '';
            fail((said && `${key.label || keyLabel(key)} ${said}.`) || (field && (REFUSAL_TEXT[field] || field)) || (e && e.message) || 'The change failed.');
            if (revert) revert();
        }
    };
    const control = state.editable
        ? renderControl(key, false, run, refuse)
        : (typeSpec(key.type).kind === 'bool' || ['hosts', 'paths', 'subset', 'paste_rules'].includes(typeSpec(key.type).kind)
            ? renderControl(key, true, () => {}, () => {})
            : h('code', { class: 'policy-readonly-value', text: formatValue(key.type, key.value) }));
    const source = key.locked ? 'locked' : (key.source || 'default');
    const hosts = Array.isArray(key.outbound_hosts_now) && key.outbound_hosts_now.length
        ? h('div', { class: 'small text-muted', text: `${hostsLabel}: ${key.outbound_hosts_now.join(', ')}` }) : null;
    const inherited = own.set
        ? h('div', { class: 'small text-muted policy-inherited', text: `inherited: ${formatValue(key.type, own.inherited)}` }) : null;
    const capped = own.capped
        ? h('div', { class: 'small text-warning-emphasis policy-capped', text: `capped by a wider setting: ${formatValue(key.type, key.value)} applies` }) : null;
    // a limit says its default beside a value that is not it, so a change is never lost track of
    const shipped = key.area === 'limits' && key.default !== undefined && key.default !== null && key.value !== key.default
        ? h('div', { class: 'small text-muted policy-default',
            text: `default: ${typeof key.default === 'number' ? key.default.toLocaleString('en-US') : formatValue(key.type, key.default)}` }) : null;
    return h('div', { class: 'policy-row', data: { key: key.name, setting: key.name } },
        h('div', { class: 'policy-name d-flex flex-wrap align-items-center gap-1' },
            h('span', { class: 'fw-semibold policy-label', text: key.label || keyLabel(key) }),
            keyHelp(key, key.label || key.name, { describes: [control] }),
            showKeyNames ? h('code', { class: 'small text-muted policy-key', text: key.name }) : null),
        h('div', { class: 'policy-control' }, control, hosts, inherited, capped, shipped, message,
            note ? h('div', { class: 'small text-muted fst-italic', text: note }) : null),
        h('div', { class: 'policy-meta' },
            key.locked ? h('i', { class: 'fas fa-lock text-muted me-1', title: 'Locked by the config file', 'aria-label': 'locked' }) : null,
            badge(sourceLabels[source] || source, key.locked ? 'dark' : (SOURCE_TONE[key.source] || 'secondary'), SOURCE_TITLE[source] || `Value comes from: ${source}`),
            state.editable && own.set
                ? h('button', {
                    type: 'button', class: 'btn btn-sm btn-link', text: 'reset', title: 'Remove this value and inherit again',
                    onclick: () => run(null),
                }) : null));
}

/**
 * The stored values the server ignores, flagged, each with a remove button.
 * `policy.issues` lists them all (unknown names, bad values, locked or
 * out-of-scope keys); a server that only sends `unknown` is read as unknown names.
 */
function renderIssues(policy, onRemove, titles) {
    const issues = Array.isArray(policy.issues)
        ? policy.issues
        : (policy.unknown || []).map((u) => ({ name: u.name, value: u.value, reason: 'unknown_key' }));
    if (!issues.length) return null;
    return h('section', { class: 'policy-group policy-unknown', data: { area: 'unknown' } },
        h('h2', { class: 'h5', text: issues.every((i) => i.reason === 'unknown_key') ? titles[0] : titles[1] }),
        h('p', { class: 'text-muted small', text: 'Kept in the file and ignored. A newer or older version may have written them.' }),
        issues.map((i) => h('div', { class: 'policy-row', data: { key: i.name } },
            h('div', { class: 'policy-name' }, h('code', { text: i.name }),
                h('div', { class: 'small text-warning-emphasis', text: ISSUE_TEXT[i.reason] || i.reason })),
            h('div', { class: 'policy-control' }, h('code', { text: JSON.stringify(i.value) })),
            h('div', { class: 'policy-meta' }, h('button', {
                type: 'button', class: 'btn btn-sm btn-outline-danger', text: 'remove',
                onclick: () => onRemove && onRemove(i.name),
            })))));
}

/**
 * The whole Settings body into `el`.
 * @param {HTMLElement} el
 * @param {{keys: Array<Object>, unknown: Array<Object>}} policy - GET /admin/policy
 * @param {{onChange: function, onRemoveUnknown: function}} handlers
 * @param {Object} [view] - how the desktop Settings pages draw a part of the registry; the admin page passes none
 * @param {string[]} [view.areas] - draw only these areas, in this order (the master switch only when `outbound` is one)
 * @param {Object<string, string>} [view.titles] - heading by area, over the admin page's
 * @param {Object<string, string>} [view.sourceLabels] - badge words by source ("admin" to "changed")
 * @param {string|Node} [view.intro] - a paragraph above the first area
 * @param {string} [view.hostsLabel] - "Browsers may contact" by default
 * @param {boolean} [view.showKeyNames] - the dotted key beside each label (true by default)
 * @param {string|Node} [view.masterText] - replaces the master switch's explanation
 * @param {string} [view.masterTitle] - replaces the master switch's title
 * @param {Object<string, string>} [view.notes] - replaces the sentence a row gives for why it cannot be edited, by that sentence
 * @param {string} [view.fixedNote] - replaces "read-only, from the config file" beside a fixed limits area
 */
export function renderPolicy(el, policy, { onChange, onRefused, onRemoveUnknown, onResetAll } = {}, view = {}) {
    const { areas = null, titles = {}, sourceLabels = {}, intro = null, hostsLabel, showKeyNames = true, masterText = null, masterTitle = null, notes = {},
        fixedNote = 'read-only, from the config file' } = view;
    const keys = (policy.keys || []).filter((k) => !k.section && (!areas || areas.includes(k.area)));     // a key with a `section` has its control on that page
    const master = keys.find((k) => k.name === 'outbound.allow_external');
    let groups = groupByArea(keys.filter((k) => k !== master));
    if (areas) groups = areas.map((a) => groups.find((g) => g.area === a)).filter(Boolean);
    const rowView = { sourceLabels, hostsLabel, showKeyNames, notes };
    const blocks = [];
    const banner = renderStoreProblems(policy);
    if (banner) blocks.push(banner);
    if (intro) blocks.push(typeof intro === 'string' ? h('p', { class: 'policy-intro text-muted', text: intro }) : intro);
    if (master) {
        blocks.push(renderMasterSwitch(master, onChange, { sourceLabels, showKeyNames, text: masterText, title: masterTitle }));
    }
    for (const group of groups) {
        const readOnlyArea = group.keys.every((k) => !keyState(k).editable);
        const limits = group.area === 'limits';
        const changed = limits ? adminSet(group.keys) : [];
        const reset = changed.length && onResetAll
            ? h('button', {
                type: 'button', class: 'btn btn-sm btn-outline-secondary ms-2 policy-reset-all',
                text: changed.length === 1 ? 'Reset 1 limit' : `Reset all ${changed.length} limits`,
                title: 'Remove every limit set on this page; each returns to the config file\'s value or its default',
                onclick: () => onResetAll(changed),
            }) : null;
        const rows = group.keys.some((k) => k.subgroup)
            ? subgroupsOf(group.keys).map((sub) => h('div', { class: 'policy-subgroup', data: { subgroup: sub.title } },
                sub.title ? h('h3', { class: 'h6 mt-3', text: sub.title }) : null,
                sub.keys.map((k) => renderPolicyRow(k, { onChange, onRefused, ...rowView }))))
            : group.keys.map((k) => renderPolicyRow(k, { onChange, onRefused, ...rowView }));
        blocks.push(h('section', { class: 'policy-group', data: { area: group.area } },
            h('h2', { class: 'h5' }, titles[group.area] || group.title,
                readOnlyArea && limits ? h('small', { class: 'text-muted ms-2', text: fixedNote }) : null,
                reset),
            rows));
    }
    const issues = areas ? null : renderIssues(policy, onRemoveUnknown, ['Unknown keys in stored files', 'Stored values that are ignored']);
    if (issues) blocks.push(issues);
    setChildren(el, blocks);
}

/** A red banner for stored files that do not parse (their settings are ignored, and per-user limits fail closed). */
function renderStoreProblems(policy) {
    const problems = policy.store_problems || [];
    if (!problems.length) return null;
    return h('div', { class: 'alert alert-danger policy-store-problems', role: 'alert' },
        h('strong', { text: 'A settings file cannot be read. ' }),
        'Changes are refused until it is repaired or removed. Per-user limits are applied at their strictest meanwhile. ',
        problems.map((p) => h('div', { class: 'small' }, h('code', { text: p.store }), ` ${p.error || ''}`)));
}

/**
 * A user's overrides, for the Users and Access dialogs: the keys of scope
 * "user" with the inherited value next to the override.
 * @param {HTMLElement} el
 * @param {Object} policy - GET /admin/users/<u>/policy
 * @param {{onChange: function, onRemoveUnknown: function}} handlers
 */
export function renderUserPolicy(el, policy, { onChange, onRefused, onRemoveUnknown } = {}) {
    const frozen = policy.is_admin ? 'Administrators get no per-user overrides.' : '';
    const groups = groupByArea(policy.keys || []);
    const blocks = [];
    const banner = renderStoreProblems(policy);
    if (banner) blocks.push(banner);
    if (frozen) {
        blocks.push(h('p', { class: 'alert alert-secondary small mb-2', role: 'status', text: frozen }));
    }
    for (const group of groups) {
        blocks.push(h('section', { class: 'policy-group', data: { area: group.area } },
            h('h3', { class: 'h6', text: group.title }),
            group.keys.map((k) => renderPolicyRow(k, { onChange, onRefused, layer: 'user', frozen }))));
    }
    if (!groups.length) blocks.push(h('p', { class: 'text-muted', text: 'No setting can be overridden per user.' }));
    const issues = renderIssues(policy, onRemoveUnknown, ['Unknown keys in stored overrides', 'Stored overrides that are ignored']);
    if (issues) blocks.push(issues);
    setChildren(el, blocks);
}

/**
 * "Gene Set Analysis: no external services", the inverse of `outbound.allow_external`, as the
 * header switch of the tab: on means the key is false.
 */
function renderMasterSwitch(key, onChange, { sourceLabels = {}, showKeyNames = true, text = null, title = null } = {}) {
    const state = keyState(key);
    const noExternal = key.value === false;
    const message = h('span', { class: 'text-danger small ms-2', role: 'alert', hidden: true });
    const input = h('input', {
        class: 'form-check-input', type: 'checkbox', role: 'switch', id: 'policy-no-external', checked: noExternal,
        disabled: !state.editable,
        onchange: async (e) => {
            message.hidden = true;
            try {
                await onChange(key.name, !e.target.checked);
            } catch (err) {
                message.textContent = (err && err.message) || 'The change failed.';
                message.hidden = false;
                e.target.checked = !e.target.checked;
            }
        },
    });
    return h('div', { class: 'policy-master d-flex align-items-center justify-content-between', data: { key: key.name, setting: key.name } },
        h('div', null,
            h('div', { class: 'd-flex flex-wrap align-items-center gap-1' },
                h('span', { class: 'fw-semibold', text: title || 'Gene Set Analysis: no external services' }),
                keyHelp(key, title || 'Gene Set Analysis: no external services', { describes: [input] }),
                showKeyNames ? h('code', { class: 'small text-muted', text: key.name }) : null),
            h('div', { class: 'small text-muted' }, ...(text ? [text] : ['Stops the browser from contacting any outside service.',
                ' It does not affect remote datasets: the server reading s3://, gs:// and http(s):// stores is set under ',
                h('a', { href: '#data', text: 'Data sources' }), '.']))),
        h('div', { class: 'form-check form-switch m-0' }, input,
            h('label', { class: 'form-check-label', for: 'policy-no-external', text: noExternal ? 'ON' : 'OFF' }),
            h('span', { class: 'ms-2' }, badge(sourceLabels[key.locked ? 'locked' : (key.source || 'default')] || (key.locked ? 'locked' : (key.source || 'default')), key.locked ? 'dark' : (SOURCE_TONE[key.source] || 'secondary'))),
            message));
}
