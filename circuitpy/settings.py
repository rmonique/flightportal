"""Everything from settings.toml, with a place set from the phone setup page taking over from it."""
import os

import clock
import place
import themes
import wifi_store


# settings.toml only supports strings and integers, so accept "True"/"False" or 1/0
def _bool(name, default):
    value = os.getenv(name)
    if value is None:
        return default
    return str(value).strip().lower() in ("true", "1", "yes", "on")


def _int(name, default):
    value = os.getenv(name)
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (ValueError, TypeError):
        print("Ignoring invalid", name, "in settings.toml:", value)
        return default


def _wifi_networks():
    """(name, password) of each WiFi to try, in order: the one saved from the phone setup page, then the
    one in settings.toml, if it's been changed from the example."""
    networks = []
    saved = wifi_store.load()
    if saved:
        networks.append(saved)
    typed = (os.getenv("CIRCUITPY_WIFI_SSID") or "", os.getenv("CIRCUITPY_WIFI_PASSWORD") or "")
    if typed[0] and typed[0] != "wifi network" and typed != saved:
        networks.append(typed)
    return networks


WIFI_NETWORKS = _wifi_networks()
STATUS_LEDS = _bool("STATUS_LEDS", True)

MAX_ALTITUDE = _int("MAX_ALTITUDE", 0)  # feet, 0 = no limit
BOUNDS_BOX = os.getenv("BOUNDS_BOX") or ""

FLIP_DISPLAY = os.getenv("FLIP_DISPLAY")
FLIP_PLANE_DIRECTION = _bool("FLIP_PLANE_DIRECTION", False)
THEME = str(os.getenv("THEME") or "classic").strip().lower()
if THEME != "auto" and THEME not in themes.THEMES:
    print("Unknown THEME", THEME, "- using classic")
    THEME = "classic"

UTC_OFFSET = clock.parse_offset(os.getenv("UTC_OFFSET"))  # seconds, or None. Updated by now.py for a PLACE.
DST_RULE = str(os.getenv("DST_RULE") or "none").strip().upper()
SHOW_CLOCK = _bool("SHOW_CLOCK", True)
CLOCK_24H = _bool("CLOCK_24H", False)
SECONDS_RING = _bool("SECONDS_RING", False)
SHOW_COUNT = _bool("SHOW_COUNT", True)
SHOW_TEMP = _bool("SHOW_TEMP", True)
TEMP_UNIT = "F" if str(os.getenv("TEMP_UNIT") or "C").strip().upper().startswith("F") else "C"

NIGHT_START = _int("NIGHT_START", -1)
NIGHT_END = _int("NIGHT_END", -1)
if NIGHT_START < 0 or NIGHT_END < 0:
    NIGHT_START = NIGHT_END = None
NIGHT_CLOCK = _bool("NIGHT_CLOCK", True)

# A place set from the phone setup page is used instead of BOUNDS_BOX, UTC_OFFSET and DST_RULE
PLACE = place.load()
if PLACE and PLACE.found:
    BOUNDS_BOX = place.make_box(PLACE.lat, PLACE.lon, PLACE.miles, PLACE.looking)
    UTC_OFFSET = PLACE.offset  # includes daylight saving
    DST_RULE = "NONE"
    if PLACE.looking in ("north", "south"):
        FLIP_PLANE_DIRECTION = PLACE.looking == "south"  # looking south, east is on your left

if UTC_OFFSET is None and (SHOW_CLOCK or NIGHT_START is not None):
    print("Clock and night mode need UTC_OFFSET in settings.toml")
