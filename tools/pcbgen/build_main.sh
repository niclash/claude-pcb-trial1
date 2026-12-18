#!/usr/bin/env bash
# Rebuild the main-board layout from the scaffold (outline + mounting holes, commit 2dbc694):
# placement -> pre-route of critical nets -> plane fanout [-> autoroute with --route].
# Discards everything on the current main-board PCB: only for the bootstrap, never after hand edits.
set -euo pipefail
cd "$(dirname "$0")/../.."
PCB=hardware/main-board/office-io-main.kicad_pcb
PY="/usr/bin/python3 -I"
quiet() { grep -v "memory leak\|Debug:" || true; }
git show 2dbc694:$PCB > $PCB
$PY tools/pcbgen/place_main.py 2>&1 | quiet
$PY tools/pcbgen/preroute.py 2>&1 | quiet      # critical nets first: they get the short paths
$PY tools/pcbgen/fanout.py 2>&1 | quiet        # then plane vias around them
if [[ "${1:-}" == "--route" ]]; then
  $PY tools/pcbgen/route.py main --passes 40 --keep "${ROUTE_DIR:-/tmp/office-io-route}" 2>&1 | quiet
  $PY tools/pcbgen/sync_fields.py main 2>&1 | quiet
  $PY tools/pcbgen/silk.py main 2>&1 | quiet
fi
