**A restricted user can save and import a panel set on every dataset they are shown.** This was refused with "Dataset not
found" where the granted folder did not lie directly in the data directory. The set keeps a dataset of the data directory by
its path from there down, so every reader opens the same dataset, and the set names the folders above the grant. Write
`data_dir` and `allowed_dirs` as full paths: with a relative data directory, a server with login serves no dataset.
