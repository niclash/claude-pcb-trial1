"""Fill lcsc_cache.json for passives (R|value|pkg, C|value|pkg|volt) from tscircuit's JLCPCB mirror.

Usage: python3 lcsc.py KEY [KEY ...]
Prefers JLCPCB Basic parts; resistors prefer 1 %; capacitors need voltage >= requested and X7R/X5R/C0G.
Stock data is a snapshot - recheck on jlcpcb.com before ordering.
"""
import json, subprocess, sys, time, urllib.parse
from common import CACHE, parse_value, load_cache

API = "https://jlcsearch.tscircuit.com"


def get(path, **params):
    url = f"{API}/{path}?" + urllib.parse.urlencode(params)
    out = subprocess.run(["curl", "-s", "-m", "30", url], capture_output=True, text=True).stdout
    time.sleep(0.8)
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {}


def resistor(value, pkg):
    ohms = parse_value(value)
    for basic in (True, False):
        params = dict(resistance=f"{ohms:g}", package=pkg)
        if basic:
            params["is_basic"] = "true"
        rows = [r for r in get("resistors/list.json", **params).get("resistors", [])
                if abs(r["resistance"] - ohms) < ohms * 1e-3 and (basic or r.get("stock") is None or r["stock"] > 1000)]
        rows.sort(key=lambda r: (abs((r.get("tolerance_fraction") or 1) - 0.01) > 1e-6, -(r.get("stock") or 0)))
        if rows:
            return f"C{rows[0]['lcsc']}", rows[0]["mfr"], basic
    return None


def capacitor(value, pkg, volt):
    farads = parse_value(value)
    for basic in (True, False):
        params = dict(capacitance=f"{farads:g}", package=pkg)
        if basic:
            params["is_basic"] = "true"
        rows = [c for c in get("capacitors/list.json", **params).get("capacitors", [])
                if (c.get("voltage_rating") or 0) >= volt
                and any(d in (c.get("description") or "") for d in ("X7R", "X5R", "C0G", "NP0"))
                and (basic or c.get("stock") is None or c["stock"] > 1000)]
        rows.sort(key=lambda c: (c.get("voltage_rating") or 0, -(c.get("stock") or 0)))
        if rows:
            return f"C{rows[0]['lcsc']}", rows[0]["mfr"], basic
    return None


def main(keys):
    cache = load_cache()
    for key in keys:
        if key in cache:
            continue
        kind, *rest = key.split("|")
        hit = resistor(*rest) if kind == "R" else capacitor(rest[0], rest[1], int(rest[2]))
        if hit:
            cache[key] = hit[0]
            print(f"{key:28s} {hit[0]:10s} {hit[1]:28s} {'BASIC' if hit[2] else 'ext'}")
        else:
            print(f"{key:28s} NOT FOUND")
        json.dump(cache, open(CACHE, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
