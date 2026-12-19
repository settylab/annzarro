/**
 * The dataset browser asked for by the user (the button, Cmd/Ctrl+O, the desktop menu) while the page starts: it opens once the panel manager is up,
 * as the view on screen cannot be captured before. Not once the start-up is over: that includes the load of a link, which the user may leave for
 * another dataset meanwhile.
 */

/**
 * @param {(options: Object) => *} open - opens the browser
 * @returns {{ready: () => void, request: (options?: Object) => Promise<*>}} `ready`: the panels are up (told again, it changes nothing);
 *   `request`: open now, or once they are. More requests while one waits are the same request.
 */
export function createReadyOpener(open) {
    let ready = () => {};
    const up = new Promise(resolve => { ready = resolve; });
    let waiting = false;
    return {
        ready: () => ready(),
        request(options = {}) {
            if (waiting) return Promise.resolve();
            waiting = true;
            return up.then(() => { waiting = false; return open(options); });
        }
    };
}
