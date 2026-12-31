/**
 * Which action of the user a change belongs to (utils/url-history.js): one key for a control that takes repeated input, a new one for every
 * discrete action. Held by the view history (app/view-history.js).
 */
export function createActionKeys() {
    let seq = 0;
    let wheelKey = null;
    let pointerKey = null;         // the action a press started, until its click
    const controlKeys = new WeakMap();
    const next = (kind) => `${kind}-${++seq}`;

    /** The key of `event`; `last` and `at`: the key of the action before, and when it was. */
    function of(event, last, at) {
        const target = event && event.target instanceof Element ? event.target : null;
        const control = target && target.closest('input, textarea');
        if (control && !['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'color'].includes(control.type)) {
            if (!controlKeys.has(control)) controlKeys.set(control, next('control'));      // a slider, a number box, a field: one gesture
            return controlKeys.get(control);
        }
        // wheel turns that follow each other are one zoom
        if (event && event.type === 'wheel') {
            if (!(last && String(last).startsWith('wheel-') && Date.now() - at < 700)) wheelKey = next('wheel');
            return wheelKey;
        }
        // a press, its release and its click are one action
        if (event && (event.type === 'pointerup' || event.type === 'click') && pointerKey) {
            const key = pointerKey;
            if (event.type === 'click') pointerKey = null;
            return key;
        }
        const key = next('action');
        pointerKey = event && event.type === 'pointerdown' ? key : null;
        return key;
    }

    return { of, next, /** The press under way is over: what follows is an action of its own. */ noPress() { pointerKey = null; } };
}
