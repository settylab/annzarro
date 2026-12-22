**Saving a panel set into a shared `.h5ad` file no longer takes the right to write from the group.** On Linux file systems that copy
by reference (Btrfs, XFS) the saved file got the permissions of a new file. It now keeps its mode, and its group where the account may set it.
A file that lost the right gets it back with `chmod g+w`.
