/**
 * Pause and Resume: one button at one place that turns into its opposite. Pause counts at once, and pressed again while it says so it pauses again; it is
 * never said to have worked before the server has. Resume takes a press only once its word has stood: a second press, in a hurry, was meant for Pause.
 */
import { afterAwake } from './awake.js';
import { button } from './dom.js';

const NO_ANSWER_MS = 5000;       // chosen: how long the button says that it is pausing before the user is told that nothing came back
const RESUME_MS = 1500;         // chosen, for a second press meant for Pause can come almost a second after the first; to resume a little later costs nobody anything
const PAUSING = 'Pausing\u2026';
export const NO_ANSWER = 'AnnZarro has not answered yet, so this may not be paused. Press the button again.';

/** @param {(about: string) => void} late - says that the pause of `about` ('all' or a grant's id) has no answer yet */
export function createPauseButtons(late) {
    const kept = new Map();          // about -> {paused, at: since when its word is Resume, asked: the pause that is on its way or null, el}: it outlives the button, which is drawn anew

    /** The button for `about`; `stop` and `go` ask the server. */
    const make = ({ about, paused, words, focusKey, stop, go }) => {
        const was = kept.get(about);
        const it = was || { asked: null, at: -Infinity };
        if (was && paused && !was.paused) it.at = performance.now();
        it.paused = paused;
        kept.set(about, it);
        const wait = () => it.at + RESUME_MS - performance.now();
        const back = (asked) => {
            if (!asked || it.asked !== asked) return false;
            asked.cancel?.();
            it.asked = null;
            if (!it.paused) it.el.textContent = words.pause;
            return true;
        };
        it.forget = () => back(it.asked);

        let early = false;               // the press that is on began before the word had stood
        async function press() {
            if (paused) {
                if (!early && wait() <= 0) go();
                return;
            }
            it.asked?.cancel?.();
            const asked = {};
            it.asked = asked;
            el.textContent = PAUSING;
            asked.cancel = afterAwake(NO_ANSWER_MS, () => { if (back(asked) && !it.paused) late(about); });
            try { await stop(); } finally { back(asked); }
        }
        const el = button(paused ? words.resume : it.asked ? PAUSING : words.pause, press, { focusKey });
        it.el = el;
        if (!paused) el.dataset.stops = '';      // Resume waits its place's time as well (press-guard.js)
        // a key that is held is one press, also where the button was drawn anew under it and has the focus again
        // (but not Space on Pause, which presses when it comes up: a browser might drop that press with the repeat, and a stop always counts)
        el.addEventListener('keydown', (event) => { if (event.repeat && (paused || event.key !== ' ')) event.preventDefault(); });
        if (paused && wait() > 0) {
            el.setAttribute('aria-disabled', 'true');       // not `disabled`, which would take the focus away
            setTimeout(() => el.removeAttribute('aria-disabled'), wait());
            const over = () => { setTimeout(() => { early = false; }, 0); };      // the click comes right after
            el.addEventListener('pointerdown', () => { early = wait() > 0; addEventListener('pointerup', over, { once: true }); });      // wherever it ends
            el.addEventListener('keydown', () => { early = early || wait() > 0; });
            el.addEventListener('keyup', over);
        }
        return el;
    };
    /** The panel is closed, by Lock too: nothing is said any more of a pause that was on its way. */
    const forget = () => { for (const it of kept.values()) it.forget(); };
    return { make, forget };
}
