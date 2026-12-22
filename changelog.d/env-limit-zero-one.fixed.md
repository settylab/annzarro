**A limit of 0 or 1 set in an environment variable takes effect.** `ANNZARRO_SERVER_MAX_SESSIONS=0`, for example, was read as "false" and
not as the number, so the limit was ignored; the same value in a configuration file worked. If a variable of yours sets a number to 0 or 1, it
counts from this version on (for many limits 0 means no limit).
