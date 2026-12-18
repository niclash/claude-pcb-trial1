#!/usr/bin/env python3
"""Generate the front-board schematics (hardware/front-board/*.kicad_sch).

One-shot bootstrap: run once, then edit in KiCad. Re-running overwrites the sheets.
Usage: python3 tools/schgen/front_board.py [--lookup]
"""
import os, sys

sys.path.insert(0, os.path.dirname(__file__))
from common import Board, Grid, REPO  # noqa: E402
import verify  # noqa: E402

HW = os.path.join(REPO, "hardware", "front-board")
GLOBAL = {"LED_SCK", "LED_MOSI", "LED_LATCH", "LED_OE", "USB_DP", "USB_DM", "USB_VBUS", "NRST", "BOOT0"}

LED = {"green": ("C12624", "KT-0603G"), "yellow": ("C2287", "KT-0603Y"), "red": ("C2286", "KT-0603R")}

# 74HC595 chain: 5 chips x 8 outputs (QA..QH). Shift order = first bit out lands in the last chip.
OUTPUTS = ([(f"DI{i}", "green") for i in range(1, 17)] + [(f"DO{i}", "yellow") for i in range(1, 17)]
           + [("RUN", "green"), ("ERR", "red"), ("COMM", "yellow"), ("LINK", "green")] + [None] * 4)


def leds(b):
    s = b.sheet("leds.kicad_sch", 100)
    s.text("Status LEDs: 5 x 74HC595 on SPI3 (LED_SCK/LED_MOSI/LED_LATCH/LED_OE). Q -> 470R -> LED -> GND "
           "(active high, ~2.5 mA).  U1 = DI1-8, U2 = DI9-16, U3 = DO1-8, U4 = DO9-16, U5 = RUN/ERR/COMM/LINK",
           (15, 12), 1.8)
    qs = ["QA", "QB", "QC", "QD", "QE", "QF", "QG", "QH"]
    ser = "LED_MOSI"
    for chip in range(5):
        x = 25 + chip * 80
        u = s.part("74xx:74HC595", "U", "74HC595D", (x + 10, 55), footprint="Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
                   lcsc="C5947", mpn="74HC595D,118")
        nxt = f"SR_CHAIN{chip + 1}" if chip < 4 else None
        s.pins(u, {"SER": ser, "SRCLK": "LED_SCK", "RCLK": "LED_LATCH", "~{OE}": "LED_OE", "~{SRCLR}": "+3V3",
                   "VCC": "+3V3", "GND": "GND", "QH'": nxt})
        ser = nxt
        g = Grid(x - 8, 100, dx=10.16, dy=25.4, cols=8)
        for k, q in enumerate(qs):
            o = OUTPUTS[chip * 8 + k]
            if o is None:
                s.conn(u, q, None)
                continue
            name, color = o
            s.conn(u, q, f"LED_{name}")
            s.R("470", g(), f"LED_{name}", f"LED_{name}_A")
        for k, q in enumerate(qs):
            o = OUTPUTS[chip * 8 + k]
            if o is None:
                continue
            name, color = o
            s.two("Device:LED", "D", f"{name} {color}", g(), "GND", f"LED_{name}_A", "LED_SMD:LED_0603_1608Metric",
                  *LED[color])
        s.C("100n", g(), "+3V3", "GND", volt=16)
    g = Grid(25, 190, dx=10.16, dy=25.4, cols=4)
    s.R("1k", g(), "+3V3", "LED_PWR_A")
    s.two("Device:LED", "D", "PWR green", g(), "GND", "LED_PWR_A", "LED_SMD:LED_0603_1608Metric", *LED["green"])
    s.R("10k", g(), "+3V3", "LED_OE")
    s.text("LED_OE pulled high: LEDs dark until firmware drives OE low.\n"
           "Place LEDs in two rows matching the terminal order (DI top row, DO bottom row).\n"
           "Keep 2.5 mm free along both long board edges (card slots).", (25, 230))
    return s


def usb_ui(b):
    s = b.sheet("usb_ui.kicad_sch", 200)
    s.text("USB-C service port (data only), RESET / BOOT buttons, link to main board", (15, 12), 2.5)
    j = s.part("Connector:USB_C_Receptacle_USB2.0_16P", "J", "USB-C", (60, 80),
               footprint="Connector_USB:USB_C_Receptacle_G-Switch_GT-USB-7051x",
               lcsc="C2843970", mpn="GT-USB-7051A (vertical, 10.5 mm: reaches the front-cover cutout)")
    s.pins(j, {"VBUS": "USB_VBUS", "GND": "GND", "CC1": "USB_CC1", "CC2": "USB_CC2", "D+": "USB_DP",
               "D-": "USB_DM", "SBU1": None, "SBU2": None, "SHIELD": "GND"})
    e = s.part("Power_Protection:USBLC6-2SC6", "U", "USBLC6-2SC6", (150, 80), lcsc="C558442",
               mpn="TPUSBLC6-2SC6")
    s.pins(e, {"1": "USB_DP", "6": "USB_DP", "3": "USB_DM", "4": "USB_DM", "5": "USB_VBUS", "2": "GND"})
    g = Grid(110, 120, dx=12.7, dy=25.4, cols=6)
    s.R("5.1k", g(), "USB_CC1", "GND")
    s.R("5.1k", g(), "USB_CC2", "GND")
    s.C("100n", g(), "USB_VBUS", "GND", volt=16)
    s.text("5.1k CC pull-downs = UFP (device). VBUS only sensed on the main board; not used as power.",
           (110, 150))
    for i, (name, net, other) in enumerate((("RESET", "NRST", "GND"), ("BOOT", "BOOT0", "+3V3"))):
        s.two("Switch:SW_Push", "SW", name, (240 + i * 30, 80), net, other, "Button_Switch_SMD:SW_SPST_TL3342",
              "C318884", "TS-1187A-B-A-B (5.1 mm; verify pad fit vs TL3342 footprint)")
    s.text("BOOT: hold while pressing RESET to enter the ROM bootloader (USB DFU)", (230, 100))
    l = s.part("Connector_Generic:Conn_02x08_Odd_Even", "J", "MAIN LINK", (300, 170),
               footprint="Connector_IDC:IDC-Header_2x08_P2.54mm_Vertical", mpn="2x8 IDC box header 2.54 mm")
    s.pins(l, {"1": "+3V3", "2": "GND", "3": "LED_SCK", "4": "GND", "5": "LED_MOSI", "6": "LED_LATCH",
               "7": "LED_OE", "8": "GND", "9": "USB_DP", "10": "USB_DM", "11": "GND", "12": "USB_VBUS",
               "13": "NRST", "14": "BOOT0", "15": "+3V3", "16": "GND"})
    s.flag(l, "1")
    s.flag(l, "2")
    s.text("Same pin-out as main board J801. 3V3 is supplied by the main board.", (260, 140))
    return s


SHEETS = [leds, usb_ui]


def main():
    b = Board(HW, "office-io-front", GLOBAL)
    for fn in SHEETS:
        fn(b)
    if b.missing:
        if "--lookup" in sys.argv:
            import lcsc
            lcsc.main(sorted(b.missing))
            print("LCSC cache updated - run again")
            return 1
        print("missing LCSC (run with --lookup):", " ".join(sorted(b.missing)))
    for sh in b.sheets:
        sh.write()
    ok = verify.check(b)
    single = verify.single_pin_nets(os.path.join(HW, "office-io-front.kicad_sch"))
    fps = verify.missing_footprints(b)
    print(f"single-pin nets: {len(single)}", *single[:40], sep="\n  ")
    print(f"missing footprints: {len(fps)}", *fps, sep="\n  ")
    return 0 if ok and not fps else 2


if __name__ == "__main__":
    sys.exit(main())
