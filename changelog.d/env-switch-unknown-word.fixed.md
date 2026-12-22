**A typing error in an environment variable that switches something on or off is said at the start.** A word such as `ture` was taken as "on"
without a word, and as "off" for `server.metrics_enabled` and `server.update_check`. It still is, and the log now names the variable, the setting
and what is taken.
