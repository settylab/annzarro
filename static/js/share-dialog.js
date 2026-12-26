/**
 * The dialog of Share link, for who may make links that need no account: today's link, or one that opens this one dataset to anybody who has it, and the
 * links made so far. The server decides everything (share_routes.py); this only asks and shows.
 */
import { h } from './agents/dom.js';
import { openDialog } from './agents/modal.js';
import { appUrl } from './utils/app-url.js';
import { copyText } from './utils/clipboard.js';
import { sayCopied } from './utils/copied-mark.js';
import { csrfFetch } from './utils/csrf.js';
import { decodeViewPayload, parseDeepLinkLocation } from './utils/deeplink.js';
import { readJson } from './utils/load-scope.js';
import { dateLabel as day } from './utils/dataset-browser-model.js';

const LINKS = '/api/v1/share/links';
const DAYS = 7;
const MOST_DAYS = 30;
/** Behind the token of a link that only the first browser opens: the page says so before the press, without asking the server. */
const ONE_BROWSER = '.1';
export const WARNING = ['Anybody who gets this link can see and copy the whole dataset: all cells, all columns and everything stored with them, not only what you see now.',
    'If values in it are changed later, the guest sees the changed ones. If its cells, genes or columns change, or another dataset takes its place, the link waits for you.',
    'Do not send it for unpublished or patient data unless you may pass that data on.'];
/** Why a link is on hold, and what to do before it goes on. */
const HOLD = {
    replaced: 'On hold: its cells, genes or columns changed, or another dataset is in its place. Open it and look before you resume.',
    leads_out: 'On hold: something in the dataset is a link to a file outside of it. That has to go before you can resume.',
    turned_off: 'On hold: links without an account were turned off. Resume it if it should go on.',
    right_lost: 'On hold: its owner could not share it for a while. Resume it if it should go on.' };
/** Why a link ended before its date, where that was nobody's press. */
const ENDED = { new_password: 'Ended: its owner got a new password', account_gone: 'Ended: its owner\u2019s account was removed' };

const button = (text, cls, onclick) => {
    const el = h('button', { class: `btn btn-sm ${cls}`, text, attrs: { type: 'button' } });
    el.addEventListener('click', () => onclick(el));
    return el;
};

/** The server's answer; its own sentence is thrown where it refuses. */
async function ask(path, body = null) {
    const init = body === null ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const reply = await (body === null ? fetch : csrfFetch)(appUrl(path), init);
    if (reply.ok) return reply.json();
    throw new Error((await readJson(reply, { fallback: {} })).error || 'AnnZarro did not answer. Try again.');
}

/** One link in the list: for whom, the dataset, whose it is where that is somebody else, until when, the last use, and the button that ends it. */
export function linkRow(link, act) {
    const open = link.state === 'open';
    const used = link.last ? `Last used ${link.last} in ${link.opened} ${link.opened === 1 ? 'browser' : 'browsers'}` : link.state === 'ended' ? 'Never opened' : 'Not opened yet';
    const until = open ? `Until ${day(link.ends)}` : link.state === 'waits' ? HOLD[link.why] || HOLD.replaced : ENDED[link.why] || 'Ended';
    return h('li', { class: 'share-link-row' },
        h('div', { class: 'share-link-about' },
            h('strong', { text: link.for || 'No name' }), h('span', { class: 'share-link-dataset', text: link.dataset }),
            ...(link.mine ? [] : [h('span', { class: 'small', text: `Made by ${link.owner}` })]),
            h('span', { class: 'small text-muted', text: `${until}${link.state === 'waits' ? '' : ' \u00b7'} ${used}` })),
        h('div', { class: 'share-link-buttons' },
            ...(link.state === 'waits' ? [button('Resume', 'btn-outline-secondary', () => act(link, 'go-on'))] : []),
            ...(open || link.state === 'waits' ? [button(link.mine ? 'End now' : `End link of ${link.owner}`, 'btn-outline-danger', () => act(link, 'end'))] : [])));
}

/**
 * @param {{dataset: string, link: () => Promise<string>, plain: () => void}} env - the open dataset, today's link of the view, and what copies it
 */
export function openShareDialog({ dataset, link, plain }) {
    const radio = (value, title, text, checked) => h('label', { class: 'share-choice' },
        h('input', { class: 'form-check-input', attrs: { type: 'radio', name: 'share-who', value, ...(checked ? { checked: '' } : {}) } }),
        h('span', {}, h('strong', { text: title }), h('span', { class: 'd-block small text-muted', text })));
    const who = h('input', { class: 'form-control form-control-sm', attrs: { id: 'share-for', type: 'text', maxlength: '100', placeholder: 'A name for your list' } });
    const days = h('input', { class: 'form-control form-control-sm', attrs: { id: 'share-days', type: 'number', min: '1', max: String(MOST_DAYS), value: String(DAYS) } });
    const first = h('input', { class: 'form-check-input', attrs: { id: 'share-first', type: 'checkbox', checked: '' } });
    const warning = h('div', { class: 'share-warning small' }, ...WARNING.map((text) => h('p', { text })));
    const made = h('div', { class: 'share-made', attrs: { role: 'status' } });
    const make = button('Make link', 'btn-primary', () => makeLink());
    const anyone = h('div', { class: 'share-anyone' },
        h('div', { class: 'share-fields' },
            h('label', { class: 'small', text: 'For', attrs: { for: 'share-for' } }), who,
            h('label', { class: 'small', text: 'Days', attrs: { for: 'share-days' } }), days),
        h('label', { class: 'form-check small' }, first, ' Only the first browser that opens it'),
        warning, make, made);
    const part = (title) => {
        const list = h('ul', { class: 'share-links' }), el = h('section', { attrs: { hidden: '' } }, h('h3', { class: 'fs-6', text: title }), list);
        const show = (links) => { list.replaceChildren(...links.map((row) => linkRow(row, act))); el.hidden = !links.length; };
        return { el, show };
    };
    const mine = part('Your links'), others = part('Links of others');          // an administrator's list has everybody's
    const choices = h('div', { class: 'share-choices' },
        radio('signed-in', 'Signed-in users only', 'Opens this view for people who have an account here and may open this dataset.', true),
        radio('anyone', 'Anyone with this link', 'Opens this one dataset, without an account.', false));
    const go = button('Copy link', 'btn-primary', () => { dialog.hide(); plain(); });
    const dialog = openDialog({ title: 'Share link', body: [choices, anyone, mine.el, others.el], footer: [button('Close', 'btn-outline-secondary', () => dialog.hide()), go] });
    dialog.el.classList.add('share-dialog');
    const chosen = () => dialog.el.querySelector('input[name="share-who"]:checked').value;
    const follow = () => {
        anyone.hidden = chosen() !== 'anyone';
        go.hidden = !anyone.hidden;
    };
    choices.addEventListener('change', follow);
    follow();
    // one press makes one link: another only once something about it was changed
    anyone.addEventListener('input', () => { make.disabled = false; });
    dialog.el.addEventListener('shown.bs.modal', () => go.focus());         // Enter copies the link, as the button alone did before

    const attempt = async (work) => {
        dialog.setError('');
        try { await work(); } catch (error) { dialog.setError(error.message); }
    };
    const act = (row, what) => attempt(async () => { await ask(`${LINKS}/${row.id}/${what}`, {}); await refresh(); });
    async function refresh() {
        const { links } = await ask(LINKS);
        mine.show(links.filter((row) => row.mine));
        others.show(links.filter((row) => !row.mine));
    }
    const makeLink = () => attempt(async () => {
        make.disabled = true;
        try {
            const at = parseDeepLinkLocation(new URL(await link()));
            const view = at && at.payload ? await decodeViewPayload(at.payload) : undefined;
            const got = await ask(`${LINKS}?dataset_path=${encodeURIComponent(dataset)}`, { for: who.value, days: Number(days.value), first_only: first.checked, view });
            const address = `${location.origin}${appUrl('/share')}#${got.token}${first.checked ? ONE_BROWSER : ''}`;
            const field = h('input', { class: 'form-control form-control-sm', attrs: { type: 'text', readonly: '', 'aria-label': 'The link' } });
            field.value = address;
            made.replaceChildren(h('p', { class: 'small', text: `The link works until ${day(got.ends)}${got.only_here ? ', on this computer only' : ''}. It is shown once: copy it now.` }),
                h('div', { class: 'input-group input-group-sm' }, field, button('Copy', 'btn-outline-primary', async (el) => { if (await copyText(address)) sayCopied(el); else field.select(); })));
            make.textContent = 'Make another link';
            field.focus();
        } catch (error) {
            make.disabled = false;
            throw error;
        }
        await refresh();
    });
    refresh().catch((error) => dialog.setError(error.message));
    dialog.show();
    return dialog;
}
