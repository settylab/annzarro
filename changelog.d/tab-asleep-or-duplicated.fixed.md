**A browser tab that slept, or that you duplicated, is no longer taken for one that crashed.** A tab in the background that was still
drawing when the browser put it to sleep, or the computer slept, counted as crashed after 15 seconds: another tab did not open the same
link by itself, and once you closed the first tab its session was listed as one that did not finish loading. Duplicating a tab that was
still drawing did the same. AnnZarro now asks the browser whether the tab is still open. A tab that really crashed is also noticed at once
by your other tabs. This works where AnnZarro is opened over https, or on the computer it runs on (`localhost`). At a plain http address
it is as before.
