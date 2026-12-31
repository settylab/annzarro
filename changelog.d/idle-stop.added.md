**A server can stop by itself when nobody uses it.** `annzarro start --idle-stop 60` (or `server.idle_stop_min`) ends it after 60 minutes
without a request. The default never stops it.
