**Saving a panel set into an `.h5ad` file with an access list (ACL) keeps the list.** On Linux file systems that copy by reference
(Btrfs, XFS) the list was lost, and the group could get rights the list had not given it. The copy that `annzarro store repair --copy-to`
writes of such a file is readable by its owner only; share it with `setfacl` or `chmod`.
