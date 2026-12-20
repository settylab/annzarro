/**
 * A drawing that throws must end the "computing" state and say so, never leave a loading line (operator rule: nothing hangs silently). The
 * shared consumer of group sources (utils/derived-sources.js) logs what a panel's `onChange` throws and, when the panel gave an `onError`,
 * tells it; a panel's own paint is guarded with `guarded`. The notice is short; the details are in the browser console.
 */

/** The short message of a failed draw, in the panel's notice. */
// export-unused-ok: read by its Node tests
export function drawFailureText(what, error) {
    const why = String((error && error.message) || error || 'unknown error').split('\n')[0].replace(/\.$/, '');
    return `${what} could not be drawn: ${why}. The details are in the browser console.`;
}

/**
 * The failure state of one panel: the error that stopped its last draw, kept until a draw that actually ran succeeds.
 * @param {{what: string, id: string, show: (error: Error) => void}} o - `what`: "The plot" or "The grouping"; `show`: paints the panel's notice
 */
export function createDrawFailure({ what, id, show }) {
    let error = null;
    const self = {
        /** Record a failure: the console has the details, the panel its notice. */
        fail(e) {
            error = e || new Error('unknown error');
            console.error(`${what} ${id}: could not be drawn`, e);
            try { show(e); } catch (again) { console.error(`${what} ${id}: its notice could not be drawn either`, again); }
        },
        /** Run `draw`; a throw is a failure, and a draw that ran (`ran()` changed; with no `ran`, every one) clears an earlier one. */
        guard(draw, ran = null) {
            const before = ran && ran();
            try { draw(); if (!ran || ran() !== before) error = null; } catch (e) { self.fail(e); }
        },
        /** The panel's state while the last draw failed: a notice with no buttons, or null. */
        say: () => (error ? { state: 'failed', text: drawFailureText(what, error), actions: [] } : null),
        clear() { error = null; }
    };
    return self;
}
