#!/usr/bin/env bash
# Run every design check and export BOMs. Does NOT regenerate schematics (they are hand-edited from now on);
# pass --regen to rerun the tools/schgen generators first.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${1:-}" == "--regen" ]]; then
  python3 -I tools/schgen/main_board.py
  python3 -I tools/schgen/front_board.py
fi
python3 -I tools/check_pinout.py
python3 -I tools/check_link.py
for p in hardware/main-board/office-io-main hardware/front-board/office-io-front; do
  kicad-cli sch erc --severity-all --exit-code-violations -o "/tmp/$(basename $p)-erc.rpt" "$p.kicad_sch" >/dev/null \
    && echo "ERC OK: $p" || { echo "ERC FAILED: $p (see /tmp/$(basename $p)-erc.rpt)"; exit 1; }
  kicad-cli sch export bom --fields 'Reference,Value,Footprint,LCSC,MPN,${QUANTITY},${DNP}' \
    --labels 'Designator,Value,Footprint,LCSC,MPN,Qty,DNP' --group-by 'Value,Footprint,LCSC,MPN,${DNP}' \
    --ref-range-delimiter '' -o "docs/bom-$(basename $p | sed 's/office-io-//').csv" "$p.kicad_sch" >/dev/null
  echo "BOM: docs/bom-$(basename $p | sed 's/office-io-//').csv"
done
