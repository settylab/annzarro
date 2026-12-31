/** The clock of agents/beat.js: one word at each beat. */
self.onmessage = (e) => { setInterval(() => self.postMessage(0), e.data); };
