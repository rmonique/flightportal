"""Where to look for flights, set from the phone setup page (see wifi_setup.py).

The page takes a ZIP code, a town, an exact spot (coordinates or a Google Maps Plus Code), or a box drawn
on the map at https://rmonique.github.io/flightportal (docs/ in the repository). Once the board is online, look_up() turns that
into coordinates and a time zone, and make_box() into the box to search. Kept in the board's non-volatile
memory from byte 192 (wifi_store.py uses 64-164, the plane counter 0-5): 3 bytes magic, 1 byte length, text.
"""
import math

_MAGIC = b"FL1"
_START = 192
_SIZE = 250
MILES = (1, 2, 4, 8, 15)
DIRECTIONS = ("any", "north", "east", "south", "west")


class Place:
    """query, miles and looking come from the page. The rest is None until it's been looked up."""

    def __init__(self, query, miles=4, looking="any", lat=None, lon=None, offset=None, name=""):
        self.query = query
        self.miles = miles
        self.looking = looking
        self.lat = lat
        self.lon = lon
        self.offset = offset  # current seconds from UTC, daylight saving included
        self.name = name

    @property
    def found(self):
        return self.lat is not None

    @property
    def box(self):
        """Where to look, as "top,bottom,left,right". Only once it's been found."""
        return parse_box(self.query) or make_box(self.lat, self.lon, self.miles, self.looking)


def _nvm():
    import microcontroller
    return microcontroller.nvm


def load(nvm=None):
    nvm = _nvm() if nvm is None else nvm
    if bytes(nvm[_START:_START + 3]) != _MAGIC:
        return None
    try:
        text = str(bytes(nvm[_START + 4:_START + 4 + nvm[_START + 3]]), "utf-8")
        query, miles, looking, lat, lon, offset, name = text.split("\n")
        place = Place(query, int(miles), looking)
        if lat:
            place.lat, place.lon, place.offset, place.name = float(lat), float(lon), int(offset), name
        return place
    except (ValueError, UnicodeError):
        return None


def _short(text, size):
    """Cut to a number of bytes, without leaving half a character."""
    text = text.replace("\n", " ")
    while len(text.encode("utf-8")) > size:
        text = text[:-1]
    return text


def save(place, nvm=None):
    nvm = _nvm() if nvm is None else nvm
    where = ("{:.4f}".format(place.lat), "{:.4f}".format(place.lon), str(place.offset)) if place.found else ("", "", "")
    data = "\n".join((_short(place.query, 80), str(place.miles), place.looking) + where + (_short(place.name, 80),)).encode("utf-8")
    nvm[_START:_START + 4 + len(data)] = _MAGIC + bytes((len(data),)) + data


def clear(nvm=None):
    nvm = _nvm() if nvm is None else nvm
    nvm[_START:_START + _SIZE] = bytes(_SIZE)


def parse_coordinates(text):
    """(lat, lon) from any way a maps app writes them, else None: "47.6205, -122.3493",
    "47.6205\u00b0 N, 122.3493\u00b0 W" or 47\u00b037'13.8"N 122\u00b020'57.5"W."""
    text = text.upper()
    for mark in "()\u00b0'\"\u2032\u2033\u2019\u201d":
        text = text.replace(mark, " ")
    for mark in ",NSEW":
        text = text.replace(mark, " " + mark + " ")
    out = []
    numbers = []
    words = text.split()
    for word in words + [","]:
        if word in ("N", "S", "E", "W", ","):
            if not numbers:
                if word == ",":
                    continue  # the comma after a letter, or the end
                return None
            if len(numbers) > (1 if word == "," else 3) or (word in "EW" and not out) or (word in "NS" and out):
                return None
            value = 0
            for n, part in enumerate(numbers):
                value += abs(part) / 60 ** n
            out.append(-value if numbers[0] < 0 or word in "SW" else value)
            numbers = []
        else:
            try:
                numbers.append(float(word))
            except ValueError:
                return None
    if len(out) != 2 or words.count(",") > 1:
        return None
    lat, lon = out
    return (lat, lon) if -85 <= lat <= 85 and -180 <= lon <= 180 else None


_PLUS_DIGITS = "23456789CFGHJMPQRVWX"


def split_plus_code(text):
    """(code, town) from "8FVC9G8F+6X" or "9G8F+6X Zurich, Switzerland", else None."""
    code, _, town = text.strip().partition(" ")
    code = code.strip(",").upper()
    before, plus, after = code.partition("+")
    if not plus or len(before) not in (4, 6, 8) or not 2 <= len(after) <= 7:
        return None
    if any(c not in _PLUS_DIGITS for c in before + after):
        return None
    town = town.strip(" ,")
    return (code, town) if town or len(before) == 8 else None


def decode_plus_code(code, near=None):
    """(lat, lon) of a Plus Code. A short one, without its first digits, needs a place it's near."""
    before, _, after = code.partition("+")
    missing = 8 - len(before)
    digits = [_PLUS_DIGITS.find(c) for c in before + after]
    size = 20.0 / 20 ** (missing // 2)  # what the first pair of digits counts in, in degrees
    repeat = size * 20                  # a short code comes round again this often
    lat = lon = 0.0
    for i in range(0, 10 - missing, 2):
        lat += digits[i] * size
        lon += digits[i + 1] * size
        size /= 20
    tall = wide = size * 20  # the square the digits so far point to
    for digit in digits[10 - missing:]:  # further digits each pick from a 4 x 5 grid inside it
        tall /= 5
        wide /= 4
        lat += digit // 4 * tall
        lon += digit % 4 * wide
    lat += tall / 2 - 90
    lon += wide / 2 - 180
    if missing:
        lat += round((near[0] - lat) / repeat) * repeat
        lon += round((near[1] - lon) / repeat) * repeat
    return lat, lon


def zip_in_address(text):
    """The ZIP code from a US address such as "400 Broad St, Seattle, WA 98109, USA", else None."""
    words = text.replace(",", " ").split()
    for state, code in zip(words, words[1:]):
        code = code.split("-")[0]
        if len(state) == 2 and state.isalpha() and state == state.upper() and len(code) == 5 and code.isdigit():
            return code
    return None


def parse_box(text):
    """A box copied from the map page, tidied up as "top,bottom,left,right" in degrees, else None."""
    try:
        edges = [float(v) for v in text.split(",")]
    except ValueError:
        return None
    if len(edges) != 4:
        return None
    top, bottom, left, right = edges
    if not (-85 <= bottom < top <= 85 and -180 <= left < right <= 180 and top - bottom < 3 and right - left < 5):
        return None
    return "{:.4f},{:.4f},{:.4f},{:.4f}".format(top, bottom, left, right)


def make_box(lat, lon, miles, looking="any"):
    """The search box as "top,bottom,left,right". Looking one way, home is just inside the opposite edge."""
    up = miles / 69.0
    across = up / math.cos(math.radians(lat))
    behind = 0.1
    top = lat + up * (behind if looking == "south" else 1)
    bottom = lat - up * (behind if looking == "north" else 1)
    left = lon - across * (behind if looking == "east" else 1)
    right = lon + across * (behind if looking == "west" else 1)
    return ",".join("{:.4f}".format(v) for v in (top, bottom, left, right))


def url_encode(text):
    out = ""
    for b in text.encode("utf-8"):
        c = chr(b)
        out += c if b < 128 and (c.isalpha() or c.isdigit() or c in "-_.") else "%{:02X}".format(b)
    return out


def _search(query, get_json):
    """(lat, lon, name) or None."""
    if query.upper().endswith(", UK"):
        query = query[:-2] + "GB"  # the only name for it the town search knows
    if len(query) == 5 and query.isdigit():
        # A US ZIP code. This service knows where each one is; the one below only knows which city it's in.
        found = get_json("https://api.zippopotam.us/us/" + query)
        spots = found.get("places") if found else None
        if spots:
            spot = spots[0]
            return float(spot["latitude"]), float(spot["longitude"]), spot["place name"] + ", " + spot["state abbreviation"]
    found = get_json("https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&name=" + url_encode(query))
    spots = found.get("results") if found else None
    if not spots:
        return None
    spot = spots[0]
    return spot["latitude"], spot["longitude"], spot["name"] + ", " + (spot.get("admin1") or spot.get("country") or "")


def look_up(place, get_json):
    """Fill in place. False if there's no such place. get_json(url) returns None for a "not found" reply
    and raises OSError or RuntimeError if the service can't be reached."""
    query = place.query.strip()
    plus = split_plus_code(query)
    spot = parse_coordinates(query)
    box = parse_box(query)
    if box:
        top, bottom, left, right = (float(v) for v in box.split(","))
        spot = (top + bottom) / 2, (left + right) / 2, "Your flight zone"
    elif spot:
        spot = spot + ("Exact spot",)
    elif plus:
        code, town = plus
        near = _search(town, get_json) if town else None
        if near:
            spot = decode_plus_code(code, near) + ("Exact spot near " + near[2],)
        elif len(code.split("+")[0]) == 8:
            spot = decode_plus_code(code) + ("Exact spot",)
    else:
        spot = _search(zip_in_address(query) or query, get_json)
    if not spot:
        return False
    zone = get_json("https://api.open-meteo.com/v1/forecast?latitude={:.2f}&longitude={:.2f}&timezone=auto".format(spot[0], spot[1]))
    if not zone or "utc_offset_seconds" not in zone:
        raise RuntimeError("No time zone in the reply")
    place.lat, place.lon, place.name = spot
    place.offset = int(zone["utc_offset_seconds"])
    return True
