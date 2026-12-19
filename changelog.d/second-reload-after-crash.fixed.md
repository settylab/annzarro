**After a crash, a second reload no longer opens the last session by itself.** When a reloaded tab crashed before it had autosaved, the
first reload could show the welcome screen and the next one draw the same panels again. Where a reload shows the welcome screen, that
session is now listed as one that did not finish loading and waits until you choose to restore it. Not covered: a tab that had already
crashed before the reload it crashed in.
