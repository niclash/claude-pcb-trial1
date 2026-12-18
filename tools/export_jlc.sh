#!/usr/bin/env bash
# JLCPCB manufacturing outputs for both boards -> production/out/<board>/
#   gerbers + drill (zipped for upload), CPL (pick and place) and BOM in JLCPCB's column format.
# Hand-soldered parts (terminals, headers; no LCSC number) stay out of the assembly BOM/CPL, and so do DNP parts.
# Runs DRC first and refuses to export a board with errors (pass --force to skip that).
set -euo pipefail
cd "$(dirname "$0")/.."
FORCE=${1:-}
ALL="main:hardware/main-board/office-io-main front:hardware/front-board/office-io-front"
for b in ${BOARDS:-$ALL}; do     # BOARDS="front:hardware/front-board/office-io-front" to export one board
  name=${b%%:*}; p=${b#*:}; out=production/out/$name
  rm -rf "$out"; mkdir -p "$out/gerber"
  if [[ "$FORCE" != "--force" ]]; then
    kicad-cli pcb drc --severity-error --exit-code-violations --schematic-parity -o "$out/drc.rpt" "$p.kicad_pcb" >/dev/null \
      || { echo "DRC errors on $name (see $out/drc.rpt) - not exporting"; exit 1; }
  fi
  nl=2; [[ $name == main ]] && nl=4
  layers="F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
  [[ $nl == 4 ]] && layers="F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
  kicad-cli pcb export gerbers --check-zones --subtract-soldermask -l "$layers" -o "$out/gerber/" "$p.kicad_pcb" >/dev/null
  kicad-cli pcb export drill --format excellon --excellon-separate-th --generate-map --map-format gerberx2 \
    -o "$out/gerber/" "$p.kicad_pcb" >/dev/null
  (cd "$out/gerber" && zip -q "../${name}-gerber.zip" ./*)
  kicad-cli pcb export pos --format csv --units mm --side both --exclude-dnp -o "$out/pos-raw.csv" "$p.kicad_pcb" >/dev/null
  kicad-cli sch export bom --fields 'Reference,Value,Footprint,LCSC,${DNP}' --labels 'Designator,Comment,Footprint,LCSC,DNP' \
    --group-by 'Value,Footprint,LCSC,${DNP}' --ref-range-delimiter '' -o "$out/bom-raw.csv" "$p.kicad_sch" >/dev/null
  python3 -I - "$out" <<'EOF'
import csv, sys, os
out = sys.argv[1]
bom = list(csv.DictReader(open(os.path.join(out, "bom-raw.csv"))))
asm = [r for r in bom if r["LCSC"].strip() and not r["DNP"].strip()]
refs = {d.strip() for r in asm for d in r["Designator"].split(",")}
with open(os.path.join(out, "bom-jlc.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for r in asm:
        w.writerow([r["Comment"], r["Designator"], r["Footprint"].split(":")[-1], r["LCSC"]])
hand = [r["Designator"] for r in bom if not r["LCSC"].strip() and not r["DNP"].strip()]
with open(os.path.join(out, "cpl-jlc.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    for r in csv.DictReader(open(os.path.join(out, "pos-raw.csv"))):
        if r["Ref"] in refs:
            w.writerow([r["Ref"], r["PosX"] + "mm", r["PosY"] + "mm", "Top" if r["Side"] == "top" else "Bottom", r["Rot"]])
open(os.path.join(out, "hand-solder.txt"), "w").write("\n".join(hand) + "\n")
print(f"{out}: {len(refs)} assembled parts in {len(asm)} BOM lines; hand-solder: {', '.join(hand)}")
EOF
  rm -f "$out/pos-raw.csv" "$out/bom-raw.csv"
done
