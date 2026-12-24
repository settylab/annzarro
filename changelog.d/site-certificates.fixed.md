**The certificate of a web site is trusted where your computer trusts it.** Python's own list of authorities can lack one that your computer knows, or one
that your institution has installed. AnnZarro then could not open a dataset or a panel set at such an https:// address, and told an agent that a good
certificate is not trusted. It now asks the computer itself, and refuses every other certificate as before. If you name your own certificates, with
`--ca`, `SSL_CERT_FILE` or `SSL_CERT_DIR`, those are used as before.
