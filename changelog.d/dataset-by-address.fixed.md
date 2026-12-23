**A dataset opened by its address (http, s3, gs) opens on every server.** With `server.follow_symlinks_outside: false`, and on every
server with zarr 3.0 to 3.3, the page's first question about the dataset, its fingerprint, was answered with "Dataset not found".
