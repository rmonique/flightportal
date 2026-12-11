"""Tests for place.py, run on a computer: python3 tests/test_place.py
Add --live to also try the real lookup services."""
import json
import os
import random
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "circuitpy"))
import place as pl  # noqa: E402
import wifi_store  # noqa: E402

# Coordinates as people paste them
for text, want in (("47.6205, -122.3493", (47.6205, -122.3493)), ("(47.6205,-122.3493)", (47.6205, -122.3493)),
                   ("47.6205° N, 122.3493° W", (47.6205, -122.3493)), ("33.9 S, 151.2 E", (-33.9, 151.2)),
                   ("47°37'13.8\"N 122°20'57.5\"W", (47.62052, -122.3493)), ("33° 54′ 0″ S, 151° 12′ 0″ E", (-33.9, 151.2)),
                   ("71 W, 42 N", None), ("42 N", None), ("12 34 56, 1", None), ("5 E St, 2", None), ("-0.5, 0.25", (-0.5, 0.25)),
                   ("Quincy, MA", None), ("98109", None), ("95, 10", None), ("1,2,3", None), ("", None), (",", None)):
    got = pl.parse_coordinates(text)
    assert (got is None) == (want is None) and (not want or max(abs(a - b) for a, b in zip(got, want)) < 1e-4), (text, got)

# Plus Codes: known ones, then every short form against an independent encoder
for code, lat, lon in (("8FVC9G8F+6X", 47.365562, 8.524937), ("849VCWC8+R9", 37.422063, -122.084063), ("4VCPPQGP+Q9", -41.273062, 174.785937)):
    got = pl.decode_plus_code(code)
    assert abs(got[0] - lat) < 1e-4 and abs(got[1] - lon) < 1e-4, (code, got)
def encode(lat, lon):
    lat, lon, size, code = lat + 90, lon + 180, 20.0, ""
    for _ in range(5):
        for v in (lat, lon):
            code += pl._PLUS_DIGITS[int(v / size) % 20]
        size /= 20
    return code[:8] + "+" + code[8:]
rng = random.Random(3)
for _ in range(3000):
    lat, lon = rng.uniform(-80, 80), rng.uniform(-179, 179)
    code = encode(lat, lon)
    for drop, reach in ((0, 0), (2, 8), (4, 0.4)):
        got = pl.decode_plus_code(code[drop:], (lat + rng.uniform(-reach, reach), lon + rng.uniform(-reach, reach)))
        assert abs(got[0] - lat) < 1e-4 and abs(got[1] - lon) < 1e-4, (code, drop, got)
assert pl.split_plus_code(" 9g8f+6x Zurich, Switzerland") == ("9G8F+6X", "Zurich, Switzerland")
for bad in ("9G8F+6X", "Quincy, MA", "98109", "A+B", "9G8F+A1 Zurich", "C++ Town"):
    assert pl.split_plus_code(bad) is None, bad
assert pl.zip_in_address("400 Broad St, Seattle, WA 98109, USA") == "98109" == pl.zip_in_address("Seattle WA 98109-1234")
for other in ("10115 Berlin", "12345 Main Street, Boston", "Quincy, MA", "98109"):
    assert pl.zip_in_address(other) is None, other

# Boxes
top, bottom, left, right = (float(v) for v in pl.make_box(42.0, -71.0, 6.9).split(","))
assert abs(top - 42.1) < 1e-3 and abs(bottom - 41.9) < 1e-3 and abs((right - left) / 2 - 0.1346) < 1e-3
for looking, side in (("north", 0), ("south", 1), ("west", 2), ("east", 3)):
    box = [float(v) for v in pl.make_box(42.0, -71.0, 6.9, looking).split(",")]
    reach = [box[0] - 42, 42 - box[1], (-71 - box[2]) / 1.346, (box[3] + 71) / 1.346]
    opposite = {0: 1, 1: 0, 2: 3, 3: 2}[side]
    assert abs(reach[side] - 0.1) < 1e-3 and abs(reach[opposite] - 0.01) < 1e-3, looking

# Boxes copied from the map page
assert pl.parse_box(" 47.65, 47.6,-122.4, -122.301234 ") == "47.6500,47.6000,-122.4000,-122.3012"
for bad in ("47.6,47.65,-122.4,-122.3", "47.65,47.6,-122.3,-122.4", "47.65,47.6,-122.4", "80,10,-122,-120", "a,b,c,d", "98109", ""):
    assert pl.parse_box(bad) is None, bad

# Storage, next to the WiFi details and the plane counter
nvm = bytearray(b"\xff" * 512)
nvm[0:6] = b"\xf1\x1c\x50\x00\x00\x07"
assert pl.load(nvm) is None
wifi_store.save("n" * 32, "p" * 63, nvm)
pl.save(pl.Place("Quincy, MA", 2, "north"), nvm)
p = pl.load(nvm)
assert (p.query, p.miles, p.looking, p.found) == ("Quincy, MA", 2, "north", False)
pl.save(pl.Place("é" * 100, 15, "any", 47.6205, -122.3493, -18000, "✈" * 100), nvm)
p = pl.load(nvm)
assert p.found and (p.lat, p.lon, p.offset) == (47.6205, -122.3493, -18000) and p.query == "é" * 40
assert wifi_store.load(nvm) == ("n" * 32, "p" * 63)
wifi_store.forget_everything(nvm)
assert pl.load(nvm) is None and wifi_store.load(nvm) is None and b"pp" not in nvm
assert nvm[0:6] == b"\xf1\x1c\x50\x00\x00\x07"

# Lookups
ZONE = {"utc_offset_seconds": -18000}
def fake(replies):
    def get_json(url):
        for part, reply in replies:
            if part in url:
                return reply
        raise AssertionError(url)
    return get_json
ZIP = {"places": [{"place name": "Seattle", "longitude": "-122.3493", "latitude": "47.6205", "state abbreviation": "WA"}]}
TOWN = {"results": [{"name": "Quincy", "admin1": "Massachusetts", "latitude": 42.25, "longitude": -71.0}]}
p = pl.Place("98109")
assert pl.look_up(p, fake([("zippopotam.us/us/98109", ZIP), ("forecast", ZONE)]))
assert (p.lat, p.lon, p.offset, p.name) == (47.6205, -122.3493, -18000, "Seattle, WA")
p = pl.Place("Quincy, MA")
assert pl.look_up(p, fake([("name=Quincy%2C%20MA", TOWN), ("forecast", ZONE)])) and p.name == "Quincy, Massachusetts"
p = pl.Place("10115")  # a ZIP-like code the ZIP service doesn't know
assert pl.look_up(p, fake([("zippopotam", None), ("name=10115", TOWN), ("forecast", ZONE)]))
p = pl.Place("47.65,47.60,-122.40,-122.30", 15, "south")
assert pl.look_up(p, fake([("latitude=47.62&longitude=-122.35", ZONE)])) and p.name == "Your flight zone"
assert p.box == "47.6500,47.6000,-122.4000,-122.3000"  # as drawn, whatever the other choices
pl.save(p, nvm)
assert pl.load(nvm).box == p.box
assert pl.Place("98109", 4, "any", 47.6, -122.3).box == pl.make_box(47.6, -122.3, 4)
p = pl.Place("42.3, -71.0")
assert pl.look_up(p, fake([("forecast", ZONE)])) and p.name == "Exact spot"
p = pl.Place("London, uk")
assert pl.look_up(p, fake([("name=London%2C%20GB", TOWN), ("forecast", ZONE)]))
p = pl.Place("CWC8+R9 Mountain View, CA")
VIEW = {"results": [{"name": "Mountain View", "admin1": "California", "latitude": 37.386, "longitude": -122.084}]}
assert pl.look_up(p, fake([("name=Mountain%20View%2C%20CA", VIEW), ("forecast", ZONE)]))
assert abs(p.lat - 37.42206) < 1e-4 and abs(p.lon + 122.08406) < 1e-4 and p.name == "Exact spot near Mountain View, California"
p = pl.Place("Nowhere")
assert pl.look_up(p, fake([("geocoding", {"generationtime_ms": 1})])) is False and not p.found

if "--live" in sys.argv:
    def get_json(url):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "test"}), timeout=15))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
    for query in ("98109", "Quincy, MA", "90210", "São Paulo", "London, UK", "Dublin, Ireland", "47.6205, -122.3493", "CWC8+R9 Mountain View, California", "400 Broad St, Seattle, WA 98109, USA", "zzzzqq"):
        p = pl.Place(query)
        print(query, "->", (p.name, p.lat, p.lon, p.offset / 3600, pl.make_box(p.lat, p.lon, 4)) if pl.look_up(p, get_json) else "not found")
print("ALL TESTS PASSED")
