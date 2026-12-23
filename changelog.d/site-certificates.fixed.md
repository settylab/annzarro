**The certificate of a web site is trusted where your computer trusts it, also one that your institution has installed.** Some Pythons find no
certificates on some systems, such as uv's on macOS 26. AnnZarro then could not open a dataset or a panel set at an https:// address, and told an agent that a
good certificate is not trusted. It now asks the computer itself, and refuses every other certificate as before. If you name your own certificates, with
`--ca`, `SSL_CERT_FILE` or `SSL_CERT_DIR`, those are used as before.
