**With `server.follow_symlinks_outside: false`, the check of an `.h5ad` file covers the whole file.** A file that needs another
file to be read is refused, as the docs say. Files that anndata writes read as before.
