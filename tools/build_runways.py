"""Make docs/runways.json, the runways the map page draws landing paths for, from OurAirports (public domain).

Keeps airports with scheduled flights and their runways of 5,000 ft or more.
Each is [code, name, [[lat, lon, lat, lon] for each runway, end to end]].

Usage: python3 tools/build_runways.py
"""
import csv
import json
import os
import urllib.request

SOURCE = "https://davidmegginson.github.io/ourairports-data/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "runways.json")


def rows(name):
    with urllib.request.urlopen(SOURCE + name) as response:
        yield from csv.DictReader(line.decode("utf-8") for line in response)


airports = {}
for a in rows("airports.csv"):
    if a["scheduled_service"] == "yes" and a["type"] in ("large_airport", "medium_airport"):
        airports[a["ident"]] = [a["iata_code"] or a["ident"], a["name"], []]
for r in rows("runways.csv"):
    ends = [r["le_latitude_deg"], r["le_longitude_deg"], r["he_latitude_deg"], r["he_longitude_deg"]]
    if r["airport_ident"] in airports and r["closed"] != "1" and all(ends) and int(r["length_ft"] or 0) >= 5000:
        airports[r["airport_ident"]][2].append([round(float(v), 4) for v in ends])
kept = [a for a in airports.values() if a[2]]
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(kept, f, ensure_ascii=False, separators=(",", ":"))
print(len(kept), "airports,", sum(len(a[2]) for a in kept), "runways,", os.path.getsize(OUT) // 1024, "KB")
