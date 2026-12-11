"""Finding flights overhead, from FlightRadar24. This isn't an official API, so it may change any time."""
import gc
import json

import device
import network
import now
import settings
from json_filter import JsonFilter

SEARCH_URL = (
    "https://data-cloud.flightradar24.com/zones/fcgi/feed.js?bounds=" + settings.BOUNDS_BOX +
    "&faa=1&satellite=1&mlat=1&flarm=1&adsb=1&gnd=0&air=1&vehicles=0&estimated=0&maxage=14400&gliders=0&stats=0&ems=1"
    "&limit=5")  # the lowest of these is shown
# To see what else is available, open this in a browser with a flight ID from a search
DETAILS_URL = "https://data-live.flightradar24.com/clickhandler/?flight="
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:106.0) Gecko/20100101 Firefox/106.0",
    "Accept": "application/json",
    "Referer": "https://www.flightradar24.com/",
    "Origin": "https://www.flightradar24.com",
    "Accept-Language": "en-US,en;q=0.5",
    "Connection": "keep-alive",
    "Accept-Encoding": "identity",
}

# The parts of a flight's details to keep. Add a dotted path here to use another one in _read_details(), e.g.
# airport.destination.position.region.city or time.scheduled.departure. (Lists like "trail" can only be kept
# whole, which is too big, so altitude and speed aren't available.)
DETAIL_FIELDS = (
    "identification.number.default",
    "identification.callsign",
    "aircraft.model.code",
    "aircraft.model.text",
    "airline.name",
    "airport.origin.name",
    "airport.origin.code.iata",
    "airport.destination.name",
    "airport.destination.code.iata",
)
AIRCRAFT_FILE = "/ICAO.csv"

# The details are too big for the board's memory, so they're filtered as they stream in, into one buffer
# that's made at startup and used for every flight
_buffer = bytearray(2048)
_filter = JsonFilter(_buffer, DETAIL_FIELDS, stop_key="trail")

# How long the server asked us to wait before searching again, in seconds
retry_after = 0


def search():
    """(ID, heading) of the lowest flight overhead, False if there isn't one, or None if the search failed."""
    global retry_after
    retry_after = 0
    response = None
    try:
        response = network.get(SEARCH_URL, HEADERS)
        if response.status_code != 200:
            print("Search HTTP status:", response.status_code)
            wait = network.get_header(response, "Retry-After")
            if wait:
                print("Retry-After:", wait)
                if wait.isdigit():
                    retry_after = int(wait)
            network.print_body_preview(response)
            return None
        now.set_from_response(response)
        found = response.json()
    except ValueError as e:
        # 200 but not JSON, so most likely an HTML challenge or block page
        print("Search returned non-JSON (possible block page):", e)
        return None
    except network.ERRORS as e:
        print("Search error:", e.__class__.__name__, e)
        network.connect()
        return None
    finally:
        if response is not None:
            response.close()
        device.feed()
    return _lowest(found)


def _lowest(found):
    # Besides "version" and "full_count", each key is a flight ID and each value a list:
    # [icao24, lat, lon, heading, altitude_ft, speed_kt, squawk, radar, type, reg, time, origin, dest, flight, ...]
    best = None
    count = too_high = 0
    for flight_id, info in found.items():
        if not isinstance(info, list) or len(info) <= 13:
            continue
        count += 1
        altitude = info[4] if isinstance(info[4], int) else 0
        if settings.MAX_ALTITUDE and altitude > settings.MAX_ALTITUDE:
            too_high += 1
        elif best is None or altitude < best[0]:
            best = altitude, flight_id, info[3] if isinstance(info[3], int) else None
    if best:
        if count > 1:
            print("Search 200:", count, "flights, lowest is", best[1], "at", best[0], "ft")
        return best[1], best[2]
    print("Search 200,", str(too_high) + " above MAX_ALTITUDE." if too_high else "no flight.", "mem_free:", gc.mem_free())
    return False


def load(flight_id):
    """A flight's text for the panel, as (short, long) for each of the three rows, or None if it couldn't be read."""
    gc.collect()
    if not _fetch_details(flight_id):
        return None
    gc.collect()
    try:
        return _read_details(json.loads(bytes(_buffer[:_filter.length])))
    except (KeyError, ValueError, TypeError) as e:
        print("Couldn't read the details:", e.__class__.__name__, e)
        return None


def _fetch_details(flight_id):
    """Fetch details into _buffer. True if they're complete."""
    _filter.reset()
    size = 0
    response = None
    try:
        response = network.get(DETAILS_URL + flight_id, HEADERS)
        print("Detail fetch status:", response.status_code)
        if response.status_code != 200:
            network.print_body_preview(response)
            return False
        for chunk in response.iter_content(chunk_size=256):
            device.feed()
            size += len(chunk)
            _filter.feed(chunk)
            if _filter.error or _filter.done:
                break
    except network.ERRORS as e:
        print("Details error:", e.__class__.__name__, e)
        gc.collect()
        network.connect()
        return False
    finally:
        if response is not None:
            response.close()
        device.feed()
        gc.collect()
    if _filter.done:
        print("Details lookup read", size, "bytes, kept", _filter.length)
        return True
    print("Details filter error:" if _filter.error else "Details response ended early", _filter.error or "", "after", size, "bytes")
    print("Kept so far:", bytes(_buffer[:min(_filter.length, 180)]))
    return False


def _dig(value, *keys):
    """Look inside nested dicts, giving "" if any level is missing or empty."""
    for key in keys:
        if not isinstance(value, dict):
            return ""
        value = value.get(key)
    return value or ""


def _read_details(details):
    number = _dig(details, "identification", "number", "default")
    callsign = _dig(details, "identification", "callsign")
    code = _dig(details, "aircraft", "model", "code")
    origin = _dig(details, "airport", "origin")
    destination = _dig(details, "airport", "destination")
    if number:
        print("Flight is called", number)
    else:
        print("No flight number, callsign is", callsign or "missing too")
    # Each row shows the short text, then the long one scrolls past. The callsign stands in for flights
    # without a number (private, cargo, etc.)
    return (
        (number or callsign, _dig(details, "airline", "name")),
        (_route(_dig(origin, "code", "iata"), _dig(destination, "code", "iata")),
         _route(_dig(origin, "name").replace(" Airport", ""), _dig(destination, "name").replace(" Airport", ""))),
        (code, _aircraft_name(code) or _dig(details, "aircraft", "model", "text")),
    )


def _route(start, end):
    return start + "-" + end if start or end else ""


def _aircraft_name(code):
    """A friendly name for an aircraft type code: "Boeing 737-800" for "B738", or None if it isn't in ICAO.csv.
    Reads the file each time rather than keeping it in memory."""
    if not code:
        return None
    try:
        with open(AIRCRAFT_FILE) as f:
            for line in f:
                if line.startswith(code + ","):
                    parts = line.strip().split(",")
                    return parts[1] + " " + parts[2] if len(parts) >= 3 else None
    except OSError:
        pass
    return None
