**Reading an `.h5ad` file while a panel set is being saved into it says busy.** When the save took longer than the read waited, the answer was a
bare failure. It is now the same for every read: busy, try again in a moment. Scripts get status 503 with the reason `busy` and
`Retry-After` in place of 500.
