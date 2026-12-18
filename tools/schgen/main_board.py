#!/usr/bin/env python3
"""Generate the main-board schematics (hardware/main-board/*.kicad_sch).

One-shot bootstrap: run once, then edit in KiCad. Re-running overwrites the sheets.
Usage: python3 tools/schgen/main_board.py [--lookup]   (--lookup fills missing LCSC numbers)
"""
import math, os, sys

sys.path.insert(0, os.path.dirname(__file__))
from common import Board, Grid, REPO  # noqa: E402
import verify  # noqa: E402

HW = os.path.join(REPO, "hardware", "main-board")

# Nets that cross sheets (global labels). Power nets (+24V, +3V3, +3.3VA, GND) are power symbols.
GLOBAL = {
    "FE", "V24_SENSE", "NRST", "BOOT0",
    "ETH_REF_CLK", "ETH_MDIO", "ETH_MDC", "ETH_CRS_DV", "ETH_RXD0", "ETH_RXD1", "ETH_TX_EN", "ETH_TXD0",
    "ETH_TXD1", "PHY_NRST", "PHY_NINT",
    "QSPI_CLK", "QSPI_NCS", "QSPI_IO0", "QSPI_IO1", "QSPI_IO2", "QSPI_IO3",
    "RS485_TX", "RS485_RX", "RS485_DE", "DBG_TX", "DBG_RX", "SWDIO", "SWCLK", "SWO",
    "USB_DM", "USB_DP", "USB_VBUS_SENSE", "LED_SCK", "LED_MOSI", "LED_LATCH", "LED_OE", "LED_HEARTBEAT",
    "DO_DIAG_EN",
} | {f"DI{i}" for i in range(1, 17)} | {f"DO{i}" for i in range(1, 17)} \
  | {f"SW_GRP{i}_SENSE" for i in range(1, 5)} | {f"DO_FAULT{i}" for i in range(1, 5)}


# =====================================================================================
def power(b):
    s = b.sheet("power.kicad_sch", 100)
    s.text("24 VDC INPUT, PROTECTION, 3V3 BUCK  -  see docs/PLAN.md 3.1", (20, 15), 2.5)

    # --- input terminal (bottom edge, guard 1): +24V, +24V, 0V, 0V, FE
    j = s.part("Connector:Screw_Terminal_01x05", "J", "PWR 24V", (30, 60), mirror="y",
               footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-5-5.08_1x05_P5.08mm_Horizontal",
               mpn="KF128-5.08-3P + KF128-5.08-2P (hand solder)")
    s.pins(j, {"1": "24V_IN", "2": "24V_IN", "3": "GND", "4": "GND", "5": "FE"})
    s.flag(j, "3")
    s.text("Bottom edge, guard 1: +24V, +24V, 0V, 0V, FE", (20, 45))

    g = Grid(55, 50, dx=15.24, dy=25.4, cols=6)
    s.two("Device:D_TVS", "D", "SMBJ33CA", g(), "24V_IN", "GND", "Diode_SMD:D_SMB", "C726874", "SMBJ33CA", p1="1", p2="2")
    s.two("Device:Polyfuse", "F", "2A hold", g(), "24V_IN", "24V_F", "Fuse:Fuse_1210_3225Metric", "C20808",
          "SMD1210P200TF")
    d = s.two("Device:D_Schottky", "D", "SS210", g(), "+24V", "24V_F", "Diode_SMD:D_SMA", "C14996", "SS210",
              p1="1", p2="2")  # K=1 -> +24V, A=2 -> 24V_F : reverse-polarity diode
    s.flag(d, "1")
    s.two("Device:C_Polarized", "C", "47u 50V", g(), "+24V", "GND", "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
          "C106665", "ERS1HM470E110T")
    s.C("2u2", g(), "+24V", "GND", volt=50, pkg="1210")
    s.C("100n", g(), "+24V", "GND", volt=50)
    g.newrow()
    # FE coupling to 0V (RC), chassis bonding
    s.C("1n", g(), "FE", "GND", volt=2000, pkg="1206")
    s.R("1M", g(), "FE", "GND", pkg="1206", tol="5%")
    # 24 V sense -> ADC (100k/10k: 36 V -> 3.27 V)
    s.R("100k", g(), "+24V", "V24_SENSE")
    s.R("10k", g(), "V24_SENSE", "GND")
    s.C("100n", g(), "V24_SENSE", "GND", volt=16)
    s.text("FE: 1n/2kV || 1M to 0V.  V24_SENSE = 24V x 10/110 -> PA4", (55, 98))

    # --- TPS54360B buck, 24 V -> 3.3 V, fsw ~400 kHz (TI SNVSB93 section 8.2.2)
    vin_max, vout, iout, fsw = 30.0, 3.3, 1.5, 400e3
    rt = 101756 * (fsw / 1e3) ** -1.008                   # kOhm -> 239 k
    cout = 60e-6                                          # 2x47u derated
    fp = iout / (2 * math.pi * vout * cout)
    fco = min(math.sqrt(fp * 1 / (2 * math.pi * 2.5e-3 * cout)), math.sqrt(fp * fsw / 2))
    r_comp = (2 * math.pi * fco * cout / 12) * (vout / (0.8 * 350e-6))
    c_comp = 1 / (2 * math.pi * r_comp * fp)
    c_pole = max(cout * 2.5e-3 / r_comp, 1 / (r_comp * fsw * math.pi))
    calc = (f"Design (TI eq. 44-51): RT={rt:.0f}k  fp={fp:.0f}Hz  fco={fco/1e3:.1f}kHz  "
            f"Rcomp={r_comp/1e3:.2f}k  Ccomp={c_comp*1e9:.1f}n  Cpole={c_pole*1e12:.0f}p")
    s.text("TPS54360B 24V -> 3V3, ~400 kHz.  UVLO: start 16.2 V, stop 14.3 V (560k / 43k).  FB 47k/15k -> 3.307 V.  RT 240k -> 404 kHz\n" + calc,
           (150, 15), 1.8)
    u = s.part("Regulator_Switching:TPS54360DDA", "U", "TPS54360BDDAR", (200, 70), lcsc="C524806",
               mpn="TPS54360BDDAR")
    s.pins(u, {"VIN": "+24V", "EN": "BUCK_EN", "RT/CLK": "BUCK_RT", "BOOT": "BUCK_BOOT", "SW": "BUCK_SW",
               "COMP": "BUCK_COMP", "FB": "BUCK_FB", "GND": "GND", "GNDPAD": "GND"})
    g = Grid(150, 110, dx=15.24, dy=25.4, cols=8)
    s.C("2u2", g(), "+24V", "GND", volt=50, pkg="1210")
    s.C("2u2", g(), "+24V", "GND", volt=50, pkg="1210")
    s.C("100n", g(), "+24V", "GND", volt=50)
    s.R("560k", g(), "+24V", "BUCK_EN")
    s.R("43k", g(), "BUCK_EN", "GND")
    s.R("240k", g(), "BUCK_RT", "GND")
    s.C("100n", g(), "BUCK_BOOT", "BUCK_SW", volt=25)
    s.two("Device:D_Schottky", "D", "SS210", g(), "BUCK_SW", "GND", "Diode_SMD:D_SMA", "C14996", "SS210")
    g.newrow()
    s.two("Device:L", "L", "22u", g(), "BUCK_SW", "+3V3", "Inductor_SMD:L_Bourns_SRN6045TA", "",
          "SRN6045TA-220M (22uH, Isat>=2A, shielded)")
    s.R("5.6k", g(), "BUCK_COMP", "BUCK_COMP_RC")
    s.C("22n", g(), "BUCK_COMP_RC", "GND", volt=25)
    s.C("150p", g(), "BUCK_COMP", "GND", volt=50)
    s.R("47k", g(), "+3V3", "BUCK_FB")
    s.R("15k", g(), "BUCK_FB", "GND")
    c = s.C("47u", g(), "+3V3", "GND", volt=10, pkg="1206")
    s.flag(c, "1")
    s.C("47u", g(), "+3V3", "GND", volt=10, pkg="1206")
    g.newrow()
    s.C("100n", g(), "+3V3", "GND", volt=16)
    # analog 3V3 for MCU VDDA/VREF+
    fb = s.two("Device:FerriteBead", "FB", "600R@100MHz", g(), "+3V3", "+3.3VA", "Inductor_SMD:L_0603_1608Metric",
               "C1002", "GZ1608D601TF")
    s.flag(fb, "2")
    s.C("1u", g(), "+3.3VA", "GND", volt=16)
    s.C("100n", g(), "+3.3VA", "GND", volt=16)
    s.text("+3.3VA (ferrite) feeds MCU VDDA / VREF+", (150, 190))
    return s


SHEETS = [power]


def main():
    b = Board(HW, "office-io-main", GLOBAL)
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
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
