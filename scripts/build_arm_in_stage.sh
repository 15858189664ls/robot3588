#!/usr/bin/env bash
# Build an ARM candidate only inside the extracted test bundle.
# Does NOT stop/restart systemd, alter production files, or install anything.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"
if [ ! -f PlnsCru.spec ] || [ ! -f PlnsCru.py ]; then
    echo "Missing backend source/spec in candidate bundle." >&2; exit 1
fi
if [ ! -s Config.yaml ]; then
    echo "Missing stage-only backend/Config.yaml. First review and copy an" >&2
    echo "authorized site configuration into this staging directory." >&2; exit 1
fi
if [ "$(id -u)" -eq 0 ]; then
    echo "Do not run a staged build as root." >&2; exit 1
fi
PYTHON="${PLNS_PYTHON:-python3.8}"
if ! "$PYTHON" -c 'import PyInstaller' >/dev/null 2>&1; then
    echo "The target Python does not have PyInstaller; cannot build offline." >&2
    exit 1
fi
echo "Building ARM candidate in $BACKEND/dist (NO production modifications)"
"$PYTHON" -m PyInstaller --noconfirm --clean PlnsCru.spec
test -x "$BACKEND/dist/plns_cru/plns_cru"
echo "CANDIDATE READY: $BACKEND/dist/plns_cru/"
echo "Do not overwrite any live service, configuration, or _internal directory"
echo "without an approved maintenance window, backup, and verified rollback."
