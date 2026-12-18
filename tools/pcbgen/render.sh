#!/usr/bin/env bash
# Render a board's front side (copper, silk, courtyards, fab) to PNG for a quick look.
# Usage: tools/pcbgen/render.sh <board.kicad_pcb> <out.png> [layers]
set -euo pipefail
L=${3:-F.Cu,F.SilkS,F.CrtYd,Edge.Cuts,F.Fab}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
kicad-cli pcb export svg --mode-single --layers "$L" --fit-page-to-board --exclude-drawing-sheet -o "$T/b.svg" "$1" >/dev/null
inkscape "$T/b.svg" --export-type=png --export-width=2400 --export-background=white --export-filename="$2" 2>/dev/null
