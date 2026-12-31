# syntax=docker/dockerfile:1
#
# AnnZarro server image: gunicorn serving the app, login on, data read-only.
#
#   docker build -f packaging/container/Dockerfile -t annzarro:local .
#   docker build -f packaging/container/Dockerfile --build-arg EXTRAS=remote -t annzarro:remote .
#
# Build context is the repository root.

# python:3.12-slim, pinned by digest (multi-arch index); bump it deliberately.
ARG PYTHON_IMAGE=python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1

# The frontend bundles, where the caller has them: --build-context vendored=static/vendor takes this stage's place. Else it is
# as good as empty, and the next stage downloads them.
FROM scratch AS vendored
COPY scripts/vendor-assets.json /

FROM ${PYTHON_IMAGE} AS build
WORKDIR /src
COPY scripts/vendor_assets.py scripts/vendor-assets.json scripts/
COPY scripts/plotly/plotly-2.35.3-annzarro.min.js scripts/plotly/
COPY --from=vendored / static/vendor/
# The frontend bundles (jQuery, ...) that were not handed in are downloaded here (Plotly's trimmed bundle is copied from scripts/plotly/), and all are
# verified against the SHA-256 in scripts/vendor-assets.json; a changed upstream file fails the build. setup.py then packages them.
RUN python scripts/vendor_assets.py
COPY pyproject.toml setup.py MANIFEST.in README.md LICENSE CHANGELOG.md ./
COPY annzarro annzarro
COPY static static
COPY templates templates
# static/vendor was filled above (the .dockerignore keeps a local copy out of the context).
# Extra extras beyond `server`, comma separated: --build-arg EXTRAS=remote
ARG EXTRAS=
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/venv/bin/pip install --no-cache-dir ".[server${EXTRAS:+,$EXTRAS}]" \
 && /opt/venv/bin/python -c "import annzarro; print('annzarro', annzarro.__version__)"

FROM ${PYTHON_IMAGE}
ARG VERSION=unknown
ARG REVISION=unknown
LABEL org.opencontainers.image.title="AnnZarro" \
      org.opencontainers.image.description="Read-only browser viewer for AnnData (zarr, h5ad), except, if enabled, for storing panel sets in a dataset; production server" \
      org.opencontainers.image.source="https://github.com/settylab/annzarro" \
      org.opencontainers.image.url="https://annzarro.readthedocs.io" \
      org.opencontainers.image.documentation="https://annzarro.readthedocs.io" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

# A fixed uid/gid, so a bind-mounted /state can be chown'ed on the host: chown -R 10001:10001 state
RUN groupadd --system --gid 10001 annzarro \
 && useradd --system --uid 10001 --gid annzarro --home-dir /state --shell /usr/sbin/nologin annzarro \
 && mkdir -p /data /state /etc/annzarro && chown annzarro:annzarro /state
COPY --from=build /opt/venv /opt/venv
COPY packaging/container/container.yaml /etc/annzarro/container.yaml
COPY packaging/container/healthcheck.py packaging/container/entrypoint.sh /opt/

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ANNZARRO_HOME=/state \
    ANNZARRO_CONFIG=/etc/annzarro/container.yaml

USER annzarro
WORKDIR /state
# /data: the datasets, mount read-only. /state: users, panel sets, admin settings, logs.
VOLUME ["/state"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "/opt/healthcheck.py"]

ENTRYPOINT ["/opt/entrypoint.sh"]
# gunicorn with the bundled configuration; `annzarro serve` replaces itself with it
CMD ["annzarro", "serve"]
