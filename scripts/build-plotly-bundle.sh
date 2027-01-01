#!/bin/sh
# Rebuild scripts/plotly/plotly-annzarro.min.js, the Plotly.js bundle AnnZarro ships,
# from plotly.js's own partial-bundle tool, at the pinned commit of our fork.
#
#   scripts/build-plotly-bundle.sh [--check] [WORKDIR]
#
# Builds in WORKDIR (default: a new temporary directory, removed afterwards) and, without
# --check, writes the result next to this script. With --check the committed file is left alone
# and the script fails unless the rebuild is the committed one. Needs git, npm and node 22 or later; the
# source comes from github.com/settylab/plotly.js (the upstream release TAG plus the commits that
# ANNZARRO_CHANGES.md there explains) and the npm registry, with
# `npm ci --ignore-scripts`. Also writes scripts/plotly/bundle-packages.txt, the names of the npm
# packages inside the file (esbuild's modules plus the prebuilt stackgl set; input of
# scripts/plotly_licences.py).
#
# To take a new Plotly release: make the fork's branch as its ANNZARRO_CHANGES.md says, set TAG, COMMIT, FORK_BRANCH and
# FORK_COMMIT below, run this script, and update the version, sha256 and size in scripts/vendor-assets.json. Everything
# AnnZarro wants from the fork it asks for in its own layouts (static/js/utils/scene-points.js and the `lod` options), so the
# fork changes no default. What relies on Plotly's internals: utils/gl-scene.js, gl-markers.js, scattergl-calc.js and
# release-plot.js, each held by browser tests that compare with Plotly's own drawing.
#
# The traces are the ones static/js creates: scatter (the colour-scale probe), scattergl (every
# 2D plot), scatter3d (3D plots), mesh3d (the 3D bars of utils/bars-3d.js: Cell-Gene and Cell
# Count in 3D), and heatmap, bar, pie and contour (the Cell-Gene and Cell Count plots). plotly.js's tool always adds the calendars
# component and the core, which carry the layout features AnnZarro uses (legend, colour bar,
# shapes, annotations, modebar, image export). Update the list below together with any new trace
# type in static/js; the browser test annzarro/tests/browser/test_plotly_traces.py fails when a trace type
# AnnZarro creates is missing.
#
# The build is plotly.js's strict one (--strict true): regl's shader programs are precompiled
# (src/generated/regl-codegen), so the bundle never calls Function and the app page's CSP needs no
# 'unsafe-eval'. Keep the flag in any rebuild or fork build; without it the plots draw nothing under that CSP.
#
# The committed file is the source of truth, pinned by the sha256 in scripts/vendor-assets.json. The only thing in a
# rebuild that depends on when it was made is the year in the banner; --check leaves the banner out.
set -eu

# After a new upstream release, compare the defaults in its src/plot_api/plot_config.js too: 4.x began to offer an upload of every
# chart to Plotly's cloud by default (off in static/js/main.js, held by test_no_chart_upload.py).
TAG=v4.4.0
COMMIT=169195fcbad3f3fe6ba0e7907a5c48ad23cb600c
FORK=https://github.com/settylab/plotly.js.git
FORK_BRANCH=annzarro/v4.4.0
FORK_COMMIT=23163eea873ab9586f0f51ef64cd719f99ce7316
TRACES=scatter,scattergl,scatter3d,mesh3d,heatmap,bar,pie,contour
OUT_NAME=plotly-annzarro.min.js
TERSER=terser@5.51.4

here=$(cd "$(dirname "$0")" && pwd)
dest=$here/plotly/$OUT_NAME
check=0
if [ "${1:-}" = "--check" ]; then check=1; shift; fi
if [ -n "${1:-}" ]; then work=$1; keep=1; mkdir -p "$work"; else work=$(mktemp -d); keep=0; fi
[ "$keep" = 1 ] || trap 'rm -rf "$work"' EXIT

src=$work/plotly.js
if [ ! -d "$src" ]; then
  git clone --quiet --depth 100 --branch "$FORK_BRANCH" "$FORK" "$src"
elif [ "$(git -C "$src" rev-parse HEAD)" != "$FORK_COMMIT" ]; then
  # a WORKDIR of an earlier commit
  git -C "$src" fetch --quiet origin "$FORK_BRANCH"
  git -C "$src" checkout --quiet --detach "$FORK_COMMIT"
fi
[ "$(git -C "$src" rev-parse HEAD)" = "$FORK_COMMIT" ] || { echo "error: $FORK_BRANCH is not commit $FORK_COMMIT" >&2; exit 1; }
git -C "$src" merge-base --is-ancestor "$COMMIT" HEAD || { echo "error: the fork commit is not on top of $TAG ($COMMIT)" >&2; exit 1; }

cd "$src"
npm ci --ignore-scripts --no-audit --no-fund >/dev/null
npm run --silent preprocess
# without the world calendars (75 KB), which the tool's command line always adds: no axis here has a calendar
sed 's/opts.calendars = true;/opts.calendars = false;/' tasks/custom_bundle.mjs > tasks/annzarro_bundle.mjs
grep -q 'opts.calendars = false;' tasks/annzarro_bundle.mjs || { echo "error: custom_bundle.mjs no longer sets opts.calendars" >&2; exit 1; }
node tasks/annzarro_bundle.mjs --out annzarro --traces "$TRACES" --strict true >/dev/null
# esbuild minifies less than webpack's terser did: one terser pass takes about 4 per cent off (7 s). It drops the banner, which goes back on top.
esb=$src/dist/plotly-annzarro.min.js
built=$work/$OUT_NAME
{
  sed -n '1,/^\*\/$/p' "$esb"
  npx --yes "$TERSER" "$esb" --ecma 2016 --compress passes=2 --mangle
} > "$built"

# The banner holds the year of the build; the code does not.
norm() { grep -v '^\* Copyright 2012-' "$1" | shasum -a 256 | cut -d' ' -f1; }
if [ "$(norm "$built")" != "$(norm "$dest")" ]; then
  echo "rebuilt bundle differs from $dest" >&2
  [ "$check" = 1 ] && exit 1
  echo "replacing it; update the sha256 and size in scripts/vendor-assets.json" >&2
fi
if [ "$check" = 1 ]; then echo "ok: the committed bundle is what $TAG builds"; exit 0; fi

cp "$built" "$dest"
{
  node "$here/plotly/modlist.js" "$src"
  # stackgl_modules/index.js (scatter3d's WebGL code) is prebuilt from this lock file
  node -e 'const p=require(process.argv[1]).packages;for(const k in p)if(k&&!p[k].dev)console.log(k.split("node_modules/").pop())' "$src/stackgl_modules/package-lock.json"
} | sort -u > "$here/plotly/bundle-packages.txt"
shasum -a 256 "$dest"
wc -c < "$dest"
