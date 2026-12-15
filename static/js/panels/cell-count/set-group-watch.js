/**
 * The groupings a Venn or UpSet's group sets read (utils/group-sources.js): one watch for each, shared with everything else that reads
 * it. It answers what the list needs: a grouping's groups by key with their default labels, the groups turned off, the changes said
 * once this session, and where each set stands (`statesCtx`, utils/set-plot-model.js `setStates`).
 */
import { groupSources, panelOf, titleOfPanel } from '../../utils/group-host.js';
import { canonKey } from '../../utils/level-id.js';
import { groupingOfSet } from '../../utils/set-plot-model.js';

/**
 * @param {Object} o
 * @param {string} o.panelId
 * @param {() => boolean} o.visible
 * @param {(config: Object) => string[]} o.extra - the groupings an open menu or a row being edited names
 * @param {() => void} o.onHeard - a grouping's state or reply changed (a progress frame is no change)
 * @param {string[]} o.modes - the modes that read sets
 */
export function createGroupWatch({ panelId, visible, extra, onHeard, modes }) {
    /** grouping id -> its handle, while a group set or an open menu reads it */
    const watches = new Map();
    /** grouping id -> the session's memory of the changes said (group-reference.js `seen`) */
    const seen = new Map();
    /** grouping id -> the state and reply last heard, so a progress frame redraws nothing */
    const heard = new Map();

    function labelledOf(gid) {
        const h = watches.get(gid);
        const snap = h ? h.read() : null;
        return snap && snap.state === 'ready' && snap.values && snap.values.reply ? groupSources().sources.labelsOf(gid, snap.values.reply) : null;
    }

    /** The groups of a grouping as its menu lists them: key and name, or null while they are computed. */
    function groupsOf(gid) {
        const h = watches.get(gid);
        const snap = h ? h.read() : null;
        if (!snap || snap.state !== 'ready' || !snap.values || !snap.values.reply) return null;
        const reply = snap.values.reply;
        const names = groupSources().sources.namesOf(gid, reply);
        const generated = groupSources().sources.coloursOf(gid, reply).generated;
        // a group that is turned off is no group to choose (its cells are left out of every plot that uses the grouping)
        const off = offOf(gid);
        return reply.groups.map((g, i) => ({ key: g.key, name: names[i], alt: generated[i] })).filter((g) => !off.has(canonKey(g.key)));
    }

    /** The keys of the groups of grouping `gid` that are turned off, as `canonKey` text. */
    function offOf(gid) {
        const h = watches.get(gid);
        const snap = h ? h.read() : null;
        const reply = snap && snap.state === 'ready' && snap.values && snap.values.reply ? snap.values.reply : null;
        const ord = reply ? groupSources().sources.orderOf(gid, reply) : null;
        return new Set(ord ? ord.all.filter((g) => g.off).map((g) => canonKey(g.key)) : []);
    }

    function seenOf(gid) {
        if (!seen.has(gid)) seen.set(gid, new Map());
        return seen.get(gid);
    }

    const statesCtx = {
        exists: (pid) => !!panelOf(pid),
        labelledOf,
        offOf,
        seenOf,
        titleOf: (gid) => titleOfPanel(gid)
    };

    /** Watch every grouping a group set or the open menu names; release the others. */
    function sync(config) {
        const want = new Set();
        if (modes.includes(config.mode)) {
            for (const set of config.sets || []) { const g = groupingOfSet(set); if (g && panelOf(g)) want.add(g); }
            for (const g of extra(config)) want.add(g);
        }
        for (const [gid, h] of watches) if (!want.has(gid)) { h.release(); watches.delete(gid); heard.delete(gid); }
        for (const gid of want) {
            if (watches.has(gid)) continue;
            watches.set(gid, groupSources().sources.watch(gid, {
                consumer: { kind: 'plot', role: 'set', panelId }, option: {}, visible,
                onChange: (snap) => {
                    // a progress frame changes nothing the list shows: only a new state or a new reply does
                    const now = `${snap && snap.state}`;
                    const reply = snap && snap.values ? snap.values.reply : null;
                    const was = heard.get(gid);
                    if (was && was.state === now && was.reply === reply) return;
                    heard.set(gid, { state: now, reply });
                    onHeard();
                }
            }));
        }
    }

    function release() {
        for (const h of watches.values()) h.release();
        watches.clear();
    }

    return { labelledOf, groupsOf, offOf, seenOf, statesCtx, sync, release };
}
