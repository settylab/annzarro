/**
 * What the user has dismissed: lines of the panel that are shown until then. Kept under the instance id in the storage it is given: the
 * tab's own for a request that ended, the browser's for an agent that connected. A storage that refuses keeps nothing after this load.
 */
const PREFIX = 'annzarro-agent-told:';
const KEPT = 50;      // chosen: the newest lines; an agent or a request that old is gone

export function createTold(storage, instance) {
    const name = PREFIX + instance;
    let memory = [];
    const read = () => {
        try { const kept = JSON.parse((storage && storage.getItem(name)) || '[]'); return Array.isArray(kept) ? [...kept, ...memory] : memory; } catch { return memory; }
    };
    return {
        has: (line) => read().includes(line),
        add(line) {
            memory = [...memory, line].slice(-KEPT);
            try { if (storage) storage.setItem(name, JSON.stringify([...new Set(read())].slice(-KEPT))); } catch { /* kept in memory */ }
        },
    };
}
