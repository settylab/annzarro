**A zarr store whose gene or cell names are stored as fixed-width byte strings shows them as names.** They read `b'gene0'`, and a gene
was not found by its name. Text columns stored so read as text too. A link or a panel set made from such a store before asks
whether the dataset is the same; save the link again to stop it.
