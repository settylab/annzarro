/**
 * The notice after panels are deleted, with its Undo for 10 seconds: one function for the opener's trash button, Clear closed panels
 * and the X's Close and delete (panels-groups-083.md 2). The notice holds the snapshots; when it leaves they are dropped.
 */
import { notify } from './notify.js';
import { joinNotices } from './notice-rules.js';
import { deleteNoticeText, restoredText } from './panel-users.js';
import { keptInUse } from './panel-references.js';
import { carried } from './closed-restore.js';

const UNDO_MS = 10000;

/**
 * The unlisted panels (utils/closed-restore.js) of a Clear closed panels: they go with the others, unless in use.
 * @param {Set<string>} stays - the listed closed panels that stay
 * @returns {() => void} puts them back, for the notice's Undo
 */
export function clearCarried(stays) {
    return carried.drop(keptInUse([...stays, ...carried.ids()]));
}

/**
 * @param {Array<Object>} snapshots - from PanelManager.deletePanel
 * @param {'closed'|'opener'|'clear'} kind
 * @param {{title: string, message: string}|null} [also] - another sentence of the same moment (what a clear kept)
 * @param {() => void} [after] - runs once Undo has restored something (the opener redraws its list)
 * @param {() => void} [first] - runs as Undo starts
 */
export function noticeDeleted(snapshots, kind, also = null, after = null, first = null) {
    if (!snapshots.length) return;
    const text = joinNotices([deleteNoticeText(kind, snapshots[0].title, snapshots.length), also]);
    notify(text.title, text.message, 'info', UNDO_MS, { label: 'Undo', run: async () => {
        if (first) first();
        const results = [];
        for (const s of snapshots) { const r = await window.PanelManager.restorePanel(s); if (r) results.push([s, r]); }
        if (!results.length) return;
        if (after) after();
        const users = { refs: results.flatMap(([, r]) => r.refs), changed: results.flatMap(([, r]) => r.changed) };
        notify('Panel restored', restoredText(results.map(([s]) => s.title), users), 'info');
    } });
}
