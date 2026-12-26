/**
 * Let any module show a notice through the app's notification UI without
 * importing main.js (which would be circular). main.js listens for the
 * event and calls its _showNotification.
 *
 * @param {string} title
 * @param {string} message
 * @param {'info'|'warning'|'error'|'success'} [type]
 * @param {number} [duration] - ms; omitted: the rules of the toast (an error until
 *   closed, otherwise by the words); 0: until closed
 * @param {{label: string, run: () => void}} [action] - one button in the toast (an Undo); the toast closes after it runs
 * @returns {() => void} closes the notice, if it still stands
 */
export const NOTIFY_EVENT = 'annzarro:notify';

export function notify(title, message, type = 'warning', duration = undefined, action = undefined) {
    if (typeof document === 'undefined' || typeof document.dispatchEvent !== 'function') return () => {};
    const Ctor = typeof CustomEvent === 'function' ? CustomEvent : null;
    if (!Ctor) return () => {};
    const detail = duration === undefined ? { title, message, type } : { title, message, type, duration };
    if (action && typeof action.run === 'function') detail.action = action;
    document.dispatchEvent(new Ctor(NOTIFY_EVENT, { detail }));      // main.js puts `close` into it
    return () => { if (detail.close) detail.close(); };
}
