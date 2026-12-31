/**
 * Shared links section: every link that opens a dataset without an account, whoever made it, with its use; ending one, resuming one, ending all.
 */
import { h } from '../agents/dom.js';
import { LINKS, button, linkList } from '../share-list.js';
import { newestOnly } from './dom.js';

/** Whose links end with "End all links": "alice (2), bob (1)". */
// export-unused-ok: held by annzarro/tests/js/share-list.test.mjs
export function whose(links) {
    const owners = {};
    for (const { owner } of links) owners[owner] = (owners[owner] || 0) + 1;
    return Object.keys(owners).sort().map((owner) => `${owner} (${owners[owner]})`).join(', ');
}

let load = async () => {};

export default {
    id: 'share-links',
    title: 'Shared links',
    async mount(el, api, { toast }) {
        const attempt = async (work) => { try { await work(); } catch (error) { toast(error.message, 'danger'); } };
        const post = (path) => attempt(async () => { await api.adminFetch(path, { method: 'POST', body: {} }); await load(); });
        const list = linkList((link, what) => post(`${LINKS}/${link.id}/${what}`));
        const none = h('p', { class: 'text-muted', text: 'No links yet.' });
        const all = h('div', { class: 'share-end-all' });
        let running = [];
        const ask = () => {
            const back = button('Cancel', 'btn-outline-secondary', () => { offer(); all.querySelector('button').focus(); });
            const count = running.length;
            all.replaceChildren(h('p', { text: `End ${count === 1 ? 'the one link' : `all ${count} links`}, of ${whose(running)}? Guests see nothing more at once, and an ended link cannot be opened again.` }),
                button(count === 1 ? 'End it' : `End ${count} links`, 'btn-danger', () => post('/api/v1/share/end-all')), back);
            back.focus();
        };
        const offer = () => all.replaceChildren(...(running.length ? [button('End all links\u2026', 'btn-outline-danger', ask)] : []));
        const newest = newestOnly();
        load = async () => {
            const got = await newest(() => api.adminFetch(LINKS));
            if (!got) return;
            const { links } = got.answer;
            running = links.filter((link) => link.state !== 'ended');
            none.hidden = links.length > 0;
            list.show(links);
            offer();
        };
        await load();
        el.replaceChildren(h('p', {}, 'Links that open one dataset without an account. AnnZarro counts how often a link is used and how much is sent, not what is looked at. ',
            h('a', { text: 'Settings', attrs: { href: '#settings' } }), ' says who may make them.'),
            all, none, list.el);
    },
    refresh: () => load(),
};
