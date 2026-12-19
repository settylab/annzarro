**Reloading a browser tab right after it crashed no longer draws the same view again by itself.** Within 15 seconds of the crash the
reload opened the view that had just run the tab out of memory. The welcome screen now comes up instead. This works where AnnZarro is
opened over https, or on the computer it runs on (`localhost`). At a plain http address the 15 seconds remain.
