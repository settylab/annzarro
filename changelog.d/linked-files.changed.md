**An `.h5ad` file that takes its data from other files no longer opens by default.** This concerns files with external links, virtual
datasets or external storage, which are rare; an ordinary `.h5ad` opens as before. To read such files, set
`server.follow_h5ad_external_files: true` and restart. A link that leads into AnnZarro's own state, cache or configuration folders is
never followed.
