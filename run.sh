#!/usr/bin/env sh
# Launch Proko Offline from the source tree.
cd "$(dirname "$0")" && exec python3 -m prokoffline "$@"
