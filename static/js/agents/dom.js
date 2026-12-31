/**
 * Small DOM helpers for the Agents interface. Nothing here builds markup from a string: text goes in as text nodes and `textContent`,
 * so text an agent or a dataset chose can never become an element (the page's Agents code has no `innerHTML` at all).
 */

import { cleanBlock } from './connect-prompt.js';
import { oneLine, quotedLine } from '../utils/one-line.js';
import { limits } from './contract.js';

/**
 * @param {string} tag
 * @param {{class?: string, text?: string, attrs?: object, on?: object, data?: object}} [props]
 * @param {...(Node|string|null|false)} children - strings become text nodes
 */
export function h(tag, props = {}, ...children) {
    const el = document.createElement(tag);
    if (props.class) el.className = props.class;
    if (props.text !== undefined) el.textContent = props.text;
    for (const [k, v] of Object.entries(props.attrs || {})) if (v !== null && v !== undefined && v !== false) el.setAttribute(k, v === true ? '' : String(v));
    for (const [k, v] of Object.entries(props.data || {})) el.dataset[k] = String(v);
    for (const [k, fn] of Object.entries(props.on || {})) el.addEventListener(k, fn);
    for (const c of children) if (c !== null && c !== false && c !== undefined) el.append(c);
    return el;
}

/**
 * Agent-chosen text in a place of one line (a name, a plot title, a description cut short): quoted, attributed, one line, cut to `max`
 * (the length of an agent's name, `limits.nameChars`, by default). The one helper every such place uses, so AnnZarro's own words never run on from it (M2-CONTRACT 3h item 6, C4).
 * `framed` is the element; `quoted` is the same text for a place that holds only a string (a label read aloud, a tooltip).
 */
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const AGENT_LINE_MAX = limits.nameChars;
export const quoted = (text, max = AGENT_LINE_MAX) => quotedLine(text, max);
/** An agent, named in a sentence of AnnZarro's: the word agent stands before every name, which the agent chose itself. */
export const theAgent = (name) => `the agent ${quoted(name || 'agent')}`;
/** The one caption over words an agent wrote. */
export const agentWrote = (name) => `The agent ${quoted(name || 'agent')} wrote`;
export function framed(text, max = AGENT_LINE_MAX) {
    const clean = oneLine(text, max);
    return h('span', { class: 'agents-frame agents-frame-inline', attrs: { 'aria-label': `Agent text: ${clean}` } },
        h('span', { class: 'agents-frame-tag', text: 'agent' }), h('span', { class: 'agents-frame-text', text: `\u201c${clean}\u201d` }));
}

/**
 * A longer text an agent wrote (a proposal's description and reason): the multi-line sibling of `framed` (M3 contract 5.2). Text nodes only,
 * line breaks kept, no links and no markup, scrolls above 12 lines (chosen, agents.css); the attribution is AnnZarro's and stands outside the
 * agent's text. The server has already capped the text, so this never cuts it.
 */
const BLOCK_MAX = 20000;
export function framedBlock(text, agent) {
    const attribution = agentWrote(agent);
    return h('figure', { class: 'agents-frame agents-frame-block', attrs: { role: 'group', 'aria-label': attribution } },
        h('figcaption', { class: 'agents-frame-label', text: attribution }),
        h('div', { class: 'agents-frame-text', text: cleanBlock(text, BLOCK_MAX), attrs: { tabindex: '0' } }));
}

/** Which cells the set of a drawing chooses, a line each: the server's words (server/agent/set_conditions.py), on the card and at the finished one. */
export const conditionLines = (drawing) => (drawing.conditions || []).map((text) => h('div', { class: 'small agents-condition', text }));

/** A button of the panel. `kind`: primary | secondary | danger | link. */
export function button(label, onClick, { kind = 'secondary', focusKey = null, attrs = {} } = {}) {
    const cls = { primary: 'btn btn-sm btn-primary', secondary: 'btn btn-sm btn-outline-secondary', danger: 'btn btn-sm btn-outline-danger', link: 'btn btn-sm btn-link' }[kind];
    return h('button', { class: cls, text: label, attrs: { type: 'button', ...attrs }, on: { click: onClick }, data: focusKey ? { focusKey } : {} });
}

/** The box of a stop's button, before it in the order of the Tab key: where the focus goes when the button has turned into what gives, or is switched off. */
function focusBox(el) { el.closest('.agents-row-actions, .agents-all, .agents-foot')?.focus({ preventScroll: true }); }

/**
 * Replace the children of `host` with `build()`'s, keeping the keyboard focus on the control that held it: the panel is repainted
 * when the state changes, and a focused button must not be lost with the node it was. A `build` that mended what stands gives back `host`.
 * What `build` gives back of what stands there is left in its place, not taken out and put in again: a browser makes no click of a press that went on meanwhile.
 */
export function repaint(host, build) {
    const active = document.activeElement;
    const key = active && host.contains(active) && active.dataset ? active.dataset.focusKey : null;
    const stopped = !!active && !!active.dataset && 'stops' in active.dataset;
    const made = build();
    if (made === host) return;
    const nodes = [].concat(made).filter(Boolean);
    if (nodes.some((node) => node.parentNode === host)) {
        for (const old of [...host.childNodes]) if (!nodes.includes(old)) old.remove();
        nodes.forEach((node, i) => { if (host.childNodes[i] !== node) host.insertBefore(node, host.childNodes[i] || null); });
    } else host.replaceChildren(...nodes);      // all or nothing: where one cannot be put in, what stood there stays
    if (key) {
        const again = [...host.querySelectorAll('[data-focus-key]')].find((n) => n.dataset.focusKey === key);
        if (again && stopped && (again.disabled || !('stops' in again.dataset))) focusBox(again); else if (again) again.focus({ preventScroll: true });
    }
}

/** `name` as a part of an id, another for each name: a label works the control that has its id, and the focus returns by it. */
export const keyOf = (name) => name.replace(/[^A-Za-z0-9-]/g, (c) => (c === '.' ? '_' : `:${c.charCodeAt(0).toString(16)}:`));

const pad = (n) => String(n).padStart(2, '0');

/** "14:02" for today, "11 Dec 14:02" for another day; '' for a time that does not parse. */
export function clock(iso, now = new Date()) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    if (d.toDateString() === now.toDateString()) return hm;
    return `${d.getDate()} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getMonth()]} ${hm}`;
}
