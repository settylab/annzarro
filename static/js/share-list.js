/**
 * The list of share links that need no account, as the dialog of Share link and the admin page show it: on hold, open and ended apart, and in each row how the
 * link stands and how much it is used. The server decides everything (share_routes.py, share_usage.py).
 */
import { formatBytes } from './admin/admin-format.js';
import { h } from './agents/dom.js';
import { dateLabel as day } from './utils/dataset-browser-model.js';

export const LINKS = '/api/v1/share/links';
/** Why a link is on hold, and what to do before it goes on. */
const HOLD = {
    replaced: 'On hold: its cells, genes or columns changed, or another dataset is in its place. Open it and look before you resume.',
    leads_out: 'On hold: something in the dataset is a link to a file outside of it. That has to go before you can resume.',
    turned_off: 'On hold: links without an account were turned off. Resume it if it should go on.',
    right_lost: 'On hold: its owner could not share it for a while. Resume it if it should go on.' };
/** Why a link ended before its date, where that was nobody's press. */
const ENDED = { new_password: 'Ended: its owner got a new password', account_gone: 'Ended: its owner\u2019s account was removed' };

const many = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
const sent = (bytes) => (bytes < 1024 * 1024 ? 'less than 1 MB' : formatBytes(bytes));

export const button = (text, cls, onclick) => {
    const el = h('button', { class: `btn btn-sm ${cls}`, text, attrs: { type: 'button' } });
    el.addEventListener('click', () => onclick(el));
    return el;
};

/** How much a link was used, in one line. */
// export-unused-ok: held by annzarro/tests/js/share-list.test.mjs
export function usedText({ state, last, opened, usage }) {
    if (!last) return state === 'ended' ? 'Never opened' : 'Not opened yet';
    const much = !usage ? 'Usage is not known' : usage.pages || usage.bytes ? `Opened ${many(usage.pages, 'time')}, ${sent(usage.bytes)} sent` : '';
    return `Last used ${last} in ${many(opened, 'browser')}${much && ` \u00b7 ${much}`}`;
}

/** `text` in small print, each date and size in it in one piece. */
const small = (text) => h('span', { class: 'small text-muted' },
    ...text.split(/(\d{4}-\d\d-\d\d|[\d.]+ [KMGT]?B)/).map((part, i) => (i % 2 ? h('span', { class: 'text-nowrap', text: part }) : part)));

const cells = (tag, texts) => h('tr', {}, ...texts.map((text) => h(tag, { text })));

/** One link: for whom, the dataset, whose it is where that is somebody else, until when, its use, the days behind a press, and the buttons. */
function linkRow(link, act) {
    const open = link.state === 'open', days = link.usage ? link.usage.days : [];
    const until = open ? `Until ${day(link.ends)}` : link.state === 'waits' ? HOLD[link.why] || HOLD.replaced : ENDED[link.why] || 'Ended';
    return h('li', { class: 'share-link-row' },
        h('div', { class: 'share-link-about' },
            h('strong', { text: link.for || 'No name' }), h('span', { class: 'share-link-dataset', text: link.dataset }),
            link.mine ? null : h('span', { class: 'small', text: `Made by ${link.owner}` }),
            ...(link.state === 'waits' ? [small(until), small(usedText(link))] : [small(`${until} \u00b7 ${usedText(link)}`)]),
            days.length ? h('details', { class: 'small' }, h('summary', { text: 'By day' }),
                h('table', { class: 'share-days' }, h('thead', {}, cells('th', ['Day', 'Opened', 'Sent'])),
                    h('tbody', {}, ...days.map(([date, pages, bytes]) => cells('td', [date, String(pages), sent(bytes)]))))) : null),
        h('div', { class: 'share-link-buttons' },
            link.state === 'waits' ? button('Resume', 'btn-outline-secondary', () => act(link, 'go-on')) : null,
            open || link.state === 'waits' ? button(link.mine ? 'End now' : `End link of ${link.owner}`, 'btn-outline-danger', () => act(link, 'end')) : null));
}

/**
 * The three parts of a list; those that ended are behind a press. A part that was opened stays open when the list is shown again.
 * @param {(link: object, what: 'end'|'go-on') => void} act
 */
export function linkList(act) {
    const part = (el, title) => {
        const list = h('ul', { class: 'share-links' });
        el.append(title, list);
        return (links, say) => { list.replaceChildren(...links.map((link) => linkRow(link, act))); title.textContent = say(links.length); el.hidden = !links.length; };
    };
    const parts = { open: h('div'), waits: h('div'), ended: h('details') };
    const show = { open: part(parts.open, h('h4', { class: 'share-part' })), waits: part(parts.waits, h('h4', { class: 'share-part' })),
        ended: part(parts.ended, h('summary', { class: 'share-part' })) };
    return {
        el: h('div', {}, parts.waits, parts.open, parts.ended),            // first what waits for a press
        show(links) {
            for (const [state, say] of [['open', (n) => `Open (${n})`], ['waits', (n) => `On hold (${n})`], ['ended', (n) => `Ended (${n})`]])
                show[state](links.filter((link) => link.state === state), say);
        },
    };
}
