/**
 * What the app page installs once, before it starts: the answers to the server changing under an open tab.
 *
 * - the login expiring (utils/session-expiry.js): back to the login page, and back to this view afterwards;
 * - the server being updated (utils/build-watch.js): a notice with a Reload button;
 * - a dataset's storage not answering in time (utils/ask-again.js): asked again for a minute, and said; by a headless run until its own time is over, and told as what it waits for;
 * - the open dataset being written anew with other cells or genes (utils/cells-mark.js): a notice with a Refresh button.
 *
 * @param {Object} options
 * @param {string} options.root - the mount point ("" or "/explore")
 * @param {function(): (string|Promise<string>)} options.currentViewUrl - the share link of the view
 * @param {Function} options.placesOf - data-manager.js: the cells and genes shown, by what the server knows them
 */
import { installSessionExpiryHandler } from './session-expiry.js';
import { installBuildWatch } from './build-watch.js';
import { LONGEST_S, installAskAgain } from './ask-again.js';
import { figureBrowser } from '../app/headless.js';
import { notify } from './notify.js';
import { beginWork } from './settle-bus.js';
import { installCellsMark } from './cells-mark.js';

export function installPageGuards({ root, currentViewUrl, placesOf }) {
    installSessionExpiryHandler({ root, currentViewUrl });
    installBuildWatch({ root });
    installAskAgain({ win: window, longest: () => (figureBrowser() ? Infinity : LONGEST_S),
        tell: (...said) => (figureBrowser() ? beginWork('the storage of the dataset does not answer') : notify(...said)) });
    installCellsMark({ win: window, placesOf });
}
