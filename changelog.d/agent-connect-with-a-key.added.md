**An agent connects with a key of its own.** `annzarro agent connect ADDRESS AZC1-...` prints a request code; you paste it into AnnZarro, and the
same command, run again, connects. The agent uses AnnZarro's encrypted port where it can reach it, else the page's port with every message signed.
With `--local` or `--app` no code is needed. `annzarro agent check ADDRESS AZC1-...` says which way an agent would take.
