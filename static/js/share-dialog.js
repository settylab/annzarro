/**
 * The dialog of Share link, for who may make links that need no account: today's link, or one that opens this one dataset to anybody who has it, and the
 * links made so far. The server decides everything (share_routes.py); this only asks and shows.
 */
import { h } from './agents/dom.js';
import { openDialog } from './agents/modal.js';
import { LINKS, button, linkList } from './share-list.js';
import { appUrl } from './utils/app-url.js';
import { copyText } from './utils/clipboard.js';
import { sayCopied } from './utils/copied-mark.js';
import { csrfFetch } from './utils/csrf.js';
import { decodeViewPayload, parseDeepLinkLocation } from './utils/deeplink.js';
import { readJson } from './utils/load-scope.js';
import { dateLabel as day } from './utils/dataset-browser-model.js';

const DAYS = 7;
const MOST_DAYS = 30;
/** Behind the token of a link that only the first browser opens: the page says so before the press, without asking the server. */
const ONE_BROWSER = '.1';
export const WARNING = ['Anybody who gets this link can see and copy the whole dataset: all cells, all columns and everything stored with them, not only what you see now.',
    'If values in it are changed later, the guest sees the changed ones. If its cells, genes or columns change, or another dataset takes its place, the link waits for you.',
    'Do not send it for unpublished or patient data unless you may pass that data on.'];

/** The server's answer; its own sentence is thrown where it refuses. */
async function ask(path, body = null) {
    const init = body === null ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const reply = await (body === null ? fetch : csrfFetch)(appUrl(path), init);
    if (reply.ok) return reply.json();
    throw new Error((await readJson(reply, { fallback: {} })).error || 'AnnZarro did not answer. Try again.');
}

/**
 * @param {{dataset: string, mayShare: boolean, link: () => Promise<string>, plain: () => void}} env - the open dataset, whether this user may make links
 *        (one who no longer may still sees and ends their own), today's link of the view, and what copies it
 */
export function openShareDialog({ dataset, mayShare, link, plain }) {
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
    const list = linkList((row, what) => act(row, what));
    const mine = h('section', { attrs: { hidden: '' } }, h('h3', { class: 'fs-6', text: 'Your links' }), list.el);
    const others = h('p', { class: 'small share-others', attrs: { hidden: '' } }, h('a', { text: 'Links of others', attrs: { href: appUrl('/admin#share-links') } }), ' are in Admin.');
    const choices = h('div', { class: 'share-choices' },
        radio('signed-in', 'Signed-in users only', 'Opens this view for people who have an account here and may open this dataset.', true),
        mayShare ? radio('anyone', 'Anyone with this link', 'Opens this one dataset, without an account.', false) : null);
    const go = button('Copy link', 'btn-primary', () => { dialog.hide(); plain(); });
    const dialog = openDialog({ title: 'Share link', body: [choices, anyone, mine, others], footer: [button('Close', 'btn-outline-secondary', () => dialog.hide()), go] });
    dialog.el.classList.add('share-dialog');
    dialog.el.querySelector('.modal-dialog').classList.add('modal-dialog-scrollable');        // many links scroll, the choices and the button stay in sight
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

    const refused = (error) => { dialog.setError(error.message); dialog.el.querySelector('[role=alert]').scrollIntoView({ block: 'nearest' }); };       // below a long list too
    const attempt = async (work) => {
        dialog.setError('');
        try { await work(); } catch (error) { refused(error); }
    };
    const act = (row, what) => attempt(async () => { await ask(`${LINKS}/${row.id}/${what}`, {}); await refresh(); });
    async function refresh() {
        const { links } = await ask(LINKS);
        const own = links.filter((row) => row.mine);
        list.show(own);
        mine.hidden = !own.length;
        others.hidden = own.length === links.length;                 // an administrator is told everybody's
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
    refresh().catch(refused);
    dialog.show();
    return dialog;
}
