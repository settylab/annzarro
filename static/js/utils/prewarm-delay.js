// The name-index prewarm of data-manager.js: the server builds the index for up to about 30 s, so it is asked only for
// a dataset the user is still on after the wait that follows a large draw.
import { sleep } from './load-scope.js';

/** How long the prewarm waits after a large draw before it asks the server. */
const PREWARM_DELAY_MS = 5000;

const _waiting = new Set();

/**
 * Wait, then call `send` only when `current()` still gives `key` (the dataset has not changed meanwhile). A key already
 * waiting is not waited for twice. Nothing owns the wait, so it has no signal.
 * @returns {Promise<boolean>} whether `send` was called
 */
export async function prewarmWhenCurrent({ key, current, send, ms = PREWARM_DELAY_MS }) {
  if (_waiting.has(key)) return false;
  _waiting.add(key);
  try {
    await sleep(ms);
    if (current() !== key) return false;
    send();
    return true;
  } finally { _waiting.delete(key); }
}
