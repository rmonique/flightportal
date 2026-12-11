"""What's true right now: the time, the outside temperature, and how many planes have been shown today."""
import gc
import time

import microcontroller

import clock
import network
import settings

_SECOND = 1000000000  # time.monotonic_ns() is used throughout, as time.monotonic() gets coarse after some days

# ---- Time ----
# Taken from the Date header of FlightRadar24's replies, as esp.get_time() fails with ESP32 firmware 3.x,
# then counted forward from there
_RESYNC = 3 * 3600 * _SECOND
_utc = None    # UTC time in seconds at the last sync
_synced = 0    # when that was


def set_from_response(response):
    global _utc, _synced
    if settings.UTC_OFFSET is None:
        return
    if _utc is not None and time.monotonic_ns() - _synced < _RESYNC:
        return
    utc = clock.parse_http_date(network.get_header(response, "Date"))
    if utc is None:
        return
    first = _utc is None
    _utc = utc
    _synced = time.monotonic_ns()
    if first:
        t = local()
        print("Time set:", clock.format_date(t[1], t[2], t[6]), clock.format_time(t[3], t[4], True))


def local():
    """(year, month, day, hour, minute, second, weekday), or None if the time isn't known yet."""
    if _utc is None:
        return None
    return clock.local_time(_utc + (time.monotonic_ns() - _synced) // _SECOND, settings.UTC_OFFSET, settings.DST_RULE)


def ns_into_minute():
    """Nanoseconds since the minute started. The time must be known."""
    return (_utc % 60 * _SECOND + time.monotonic_ns() - _synced) % (60 * _SECOND)


def is_night():
    t = local()
    return settings.NIGHT_START is not None and t is not None and clock.is_night(t[3], settings.NIGHT_START, settings.NIGHT_END)


# ---- Planes shown today ----
# Starts again at local midnight. Kept in the first 6 bytes of non-volatile memory, so it survives restarts:
# 2 magic bytes, 2 bytes local day number, 2 bytes count. (wifi_store.py and place.py use later bytes.)
_MAGIC = b"\xf1\x1c"
_nvm = microcontroller.nvm
_count_day = -1
_count = 0
if _nvm[0:2] == _MAGIC:
    _count_day = _nvm[2] << 8 | _nvm[3]
    _count = _nvm[4] << 8 | _nvm[5]


def _today():
    t = local()
    return clock.days_from_civil(t[0], t[1], t[2]) if t else None


def planes_today():
    return _count if _today() == _count_day else 0


def count_plane():
    global _count_day, _count
    today = _today()
    if today is None:
        return
    _count = min(planes_today() + 1, 0xFFFF)
    _count_day = today
    _nvm[0:6] = _MAGIC + bytes((today >> 8 & 0xFF, today & 0xFF, _count >> 8, _count & 0xFF))
    print("Planes today:", _count)


# ---- Outside temperature ----
# From Open-Meteo (free, no key) for the middle of the search box, to 2 decimal places (about 1 km)
_REFRESH = 30 * 60 * _SECOND
_RETRY = 5 * 60 * _SECOND
_STALE = 2 * 3600 * _SECOND  # stop showing a temperature older than this
_temperature = None
_measured = 0
_next_weather = 0


def update_weather():
    """Refresh the temperature if it's due and, for a place set by phone, its offset from UTC, so the clock
    keeps up with daylight saving."""
    global _temperature, _measured, _next_weather
    if not (settings.SHOW_TEMP or settings.PLACE) or time.monotonic_ns() < _next_weather:
        return
    _next_weather = time.monotonic_ns() + _RETRY
    try:
        top, bottom, left, right = (float(v) for v in settings.BOUNDS_BOX.split(","))
        weather = network.get_json(
            "https://api.open-meteo.com/v1/forecast?latitude={:.2f}&longitude={:.2f}&current=temperature_2m&timezone=auto"
            "&temperature_unit={}".format((top + bottom) / 2, (left + right) / 2,
                                          "fahrenheit" if settings.TEMP_UNIT == "F" else "celsius"))
        if settings.PLACE:
            settings.UTC_OFFSET = int(weather["utc_offset_seconds"])
        _temperature = round(weather["current"]["temperature_2m"])
    except network.ERRORS + (ValueError, KeyError, TypeError) as e:
        print("Weather error:", e.__class__.__name__, e)
        return
    finally:
        gc.collect()
    _measured = time.monotonic_ns()
    _next_weather = _measured + _REFRESH
    print("Temperature:", str(_temperature) + settings.TEMP_UNIT)


def temperature():
    """In the unit from the settings, or None if it isn't wanted or known."""
    if not settings.SHOW_TEMP or _temperature is None or time.monotonic_ns() - _measured > _STALE:
        return None
    return _temperature
