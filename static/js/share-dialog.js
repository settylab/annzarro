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

const LINKS = '/api/v1/share/links';
const DAYS = 7;
const MOST_DAYS = 30;
export const WARNING = ['Anybody who gets this link can see and copy the whole dataset: all cells, all columns and everything stored with them, not only what you see now.',
    'The link shows the dataset as it is then, not as it is today. Do not send it for unpublished or patient data unless you may pass that data on.'];

const button = (text, cls, onclick) => {
    const el = h('button', { class: `btn btn-sm ${cls}`, text, attrs: { type: 'button' } });
    el.addEventListener('click', () => onclick(el));
    return el;
};
const day = (seconds) => new Date(seconds * 1000).toLocaleDateString('en-US', { dateStyle: 'medium' });

/** The server's answer; its own sentence is thrown where it refuses. */
async function ask(path, body = null) {
    const init = body === null ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const reply = await (body === null ? fetch : csrfFetch)(appUrl(path), init);
    const answer = await reply.json().catch(() => ({}));
    if (!reply.ok) throw new Error(answer.error || 'AnnZarro did not answer. Try again.');
    return answer;
}

/** One link in the list: for whom, the dataset, until when, the last use, and the button that ends it. */
export function linkRow(link, act) {
    const open = link.state === 'open';
    const used = link.last ? `Last used ${day(link.last)} from ${link.address || 'an unknown address'}` : 'Not opened yet';
    const until = open ? `Until ${day(link.ends)}` : link.state === 'waiting' ? 'On hold: the dataset was changed' : 'Ended';
    return h('li', { class: 'share-link-row' },
        h('div', { class: 'share-link-about' },
            h('strong', { text: link.for || 'No name' }), h('span', { class: 'share-link-dataset', text: link.dataset }),
            h('span', { class: 'small text-muted', text: `${until} \u00b7 ${used}` })),
        h('div', { class: 'share-link-buttons' },
            ...(link.state === 'waiting' ? [button('Let it go on', 'btn-outline-secondary', () => act(link, 'go-on'))] : []),
            ...(open || link.state === 'waiting' ? [button('End now', 'btn-outline-danger', () => act(link, 'end'))] : [])));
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
    const anyone = h('div', { class: 'share-anyone' },
        h('div', { class: 'share-fields' },
            h('label', { class: 'small', text: 'For', attrs: { for: 'share-for' } }), who,
            h('label', { class: 'small', text: 'Days', attrs: { for: 'share-days' } }), days),
        h('label', { class: 'form-check small' }, first, ' Only the first browser that opens it'),
        warning, made);
    const list = h('ul', { class: 'share-links' });
    const mine = h('section', {}, h('h3', { class: 'fs-6', text: 'Your links' }), list);
    const choices = h('div', { class: 'share-choices' },
        radio('signed-in', 'Signed-in users only', 'Opens this view for people who have an account here and may open this dataset.', true),
        radio('anyone', 'Anyone with this link', 'Opens this one dataset, without an account.', false));
    const go = button('Copy link', 'btn-primary', () => (chosen() === 'anyone' ? make() : (dialog.hide(), plain())));
    const dialog = openDialog({ title: 'Share link', body: [choices, anyone, mine], footer: [button('Close', 'btn-outline-secondary', () => dialog.hide()), go] });
    dialog.el.classList.add('share-dialog');
    const chosen = () => dialog.el.querySelector('input[name="share-who"]:checked').value;
    const follow = () => {
        anyone.hidden = chosen() !== 'anyone';
        go.textContent = anyone.hidden ? 'Copy link' : 'Make link';
    };
    choices.addEventListener('change', follow);
    follow();

    const attempt = async (work) => {
        dialog.setError('');
        try { await work(); } catch (error) { dialog.setError(error.message); }
    };
    const act = (row, what) => attempt(async () => { await ask(`${LINKS}/${row.id}/${what}`, {}); await refresh(); });
    async function refresh() {
        const { links } = await ask(LINKS);
        list.replaceChildren(...links.map((row) => linkRow(row, act)));
        mine.hidden = !links.length;
    }
    const make = () => attempt(async () => {
        go.disabled = true;
        try {
            const at = parseDeepLinkLocation(new URL(await link()));
            const view = at && at.payload ? await decodeViewPayload(at.payload) : undefined;
            const got = await ask(`${LINKS}?dataset_path=${encodeURIComponent(dataset)}`, { for: who.value, days: Number(days.value), first_only: first.checked, view });
            const address = `${location.origin}${appUrl('/share')}#${got.token}`;
            const field = h('input', { class: 'form-control form-control-sm', attrs: { type: 'text', readonly: '', 'aria-label': 'The link' } });
            field.value = address;
            made.replaceChildren(h('p', { class: 'small', text: `The link works until ${day(got.ends)}${got.only_here ? ', on this computer only' : ''}. It is shown once: copy it now.` }),
                h('div', { class: 'input-group input-group-sm' }, field, button('Copy', 'btn-outline-primary', async (el) => { if (await copyText(address)) sayCopied(el); else field.select(); })));
            await refresh();
        } finally { go.disabled = false; }
    });
    mine.hidden = true;
    refresh().catch((error) => dialog.setError(error.message));
    dialog.show();
    return dialog;
}
