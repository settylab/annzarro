#!/bin/bash
#
# Run Annzarro with Gunicorn for production
#

# Configuration: the same merged config as `annzarro start` (built-in defaults,
# then this file, then ANNZARRO_* variables). Login is ON and dataset paths are
# confined to the data directory unless the configuration says otherwise.
# Start from annzarro/server/site.example.yaml.
export ANNZARRO_CONFIG=${ANNZARRO_CONFIG:-"/etc/annzarro/site.yaml"}
if [ ! -f "$ANNZARRO_CONFIG" ]; then
    echo "Error: configuration file $ANNZARRO_CONFIG not found."
    echo "Copy annzarro/server/site.example.yaml there and edit it."
    exit 1
fi
CONFIG_FILE=$ANNZARRO_CONFIG

echo "Using config file: $CONFIG_FILE"

# `annzarro serve` of the AnnZarro this script belongs to, with the environment's Python.
SELF="${BASH_SOURCE[0]}"
while [ -L "$SELF" ]; do    # started by a link
    NEXT="$(readlink "$SELF")"
    case "$NEXT" in /*) SELF="$NEXT" ;; *) SELF="$(dirname "$SELF")/$NEXT" ;; esac
done
exec python3 -P "$(cd -P "$(dirname "$SELF")/.." && pwd)/utils/own_start.py" annzarro.cli serve
