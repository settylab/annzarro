/**
 * The action an event belongs to, as a key (utils/url-history.js: the changes of one action share a history entry): one key per control that takes
 * repeated input, one per series of wheel turns, one per press with its release and its click; a new one for every discrete action.
 */
export function createActionKeys() {
    let seq = 0;
    let wheel = null, turnedAt = 0;
    let pointer = null;         // the action a press started, until its click
    const controls = new WeakMap();
    return {
        next: (kind) => `${kind}-${++seq}`,
        /** A step ends the press it came with. */
        released() { pointer = null; },
        of(event) {
            // Controls whose repeated input is one gesture: a slider, a number box, a field.
            const target = event && event.target instanceof Element ? event.target : null;
            const control = target && target.closest('input, textarea');
            if (control && !['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'color'].includes(control.type)) {
                if (!controls.has(control)) controls.set(control, this.next('control'));
                wheel = null;
                return controls.get(control);
            }
            // wheel turns that follow each other are one zoom
            if (event && event.type === 'wheel') {
                const now = Date.now();
                if (!wheel || now - turnedAt >= 700) wheel = this.next('wheel');
                turnedAt = now;
                return wheel;
            }
            wheel = null;
            // a press, its release and its click are one action
            if (event && (event.type === 'pointerup' || event.type === 'click') && pointer) {
                const key = pointer;
                if (event.type === 'click') pointer = null;
                return key;
            }
            const key = this.next('action');
            pointer = event && event.type === 'pointerdown' ? key : null;
            return key;
        }
    };
}
