"""Flight Portal: shows the flight overhead on a 64x32 LED matrix, and a clock when there isn't one.

CircuitPython runs this file when the board starts. The rest of the program:
  settings.py                  settings.toml, and what was set from the phone page
  device.py                    the display, motion sensor and watchdog
  network.py                   WiFi and requests
  flights.py, json_filter.py   finding flights
  screen.py, idle.py           what's on the display with and without a flight
  now.py, clock.py             time, temperature and planes counted today
  themes.py                    colours and decorations
  wifi_setup.py                the phone setup page, with wifi_store.py and place.py
"""
# First, while memory is still free: if the last run asked for the phone setup page, show that instead.
# It ends by restarting the board.
import wifi_store

_reason = wifi_store.take_setup_request()
if _reason:
    import wifi_setup
    wifi_setup.run(_reason)

# ruff: noqa: E402
import gc

import microcontroller

import settings
import device
import network
import flights
import idle
import now
import place
import screen
import themes

SEARCH_EVERY = 30         # seconds
# After failed searches, wait SEARCH_EVERY * 2^failures seconds, up to this
MAX_BACKOFF = 600
MAX_RETRY_AFTER = 1800    # the longest we'll wait when the server asks us to
MAX_DETAIL_ATTEMPTS = 3   # tries at loading the same flight

_theme_name = None


def update_theme():
    """Apply the theme, or with THEME = "auto" the one for today's date, if it isn't already."""
    global _theme_name
    today = now.local()
    if settings.THEME != "auto":
        name = settings.THEME
    elif today:
        name = themes.auto_theme(today[1], today[2])
    else:
        name = "classic"  # until the first search tells us the date
    if name != _theme_name:
        _theme_name = name
        screen.apply_theme(themes.THEMES[name])
        idle.apply_theme(themes.THEMES[name])
        gc.collect()
        print("Theme:", name)


def look_up_place():
    """Look up the place typed into the phone setup page, show what was found, and restart to use it."""
    screen.message("Looking up", "your place")
    for _ in range(3):
        gc.collect()
        try:
            found = place.look_up(settings.PLACE, network.get_json)
        except network.ERRORS + (ValueError, KeyError) as e:
            print("Place lookup error:", e.__class__.__name__, e)
            device.pause(5)
            continue
        if found:
            print("Place found")
            place.save(settings.PLACE)
            screen.message("Found:")
            screen.scroll(1, settings.PLACE.name)
            screen.scroll(1, settings.PLACE.name)
            device.restart()
        print("No such place")
        screen.message("Can't find", "your place")
        device.pause(3)
        device.open_setup(wifi_store.SETUP_PLACE)
    print("Couldn't reach the place lookup, restarting to try again")
    screen.message("No reply,", "retrying")
    device.pause(30)
    device.restart()


def show(flight_id, heading):
    """Load and show a flight. False if its details couldn't be loaded."""
    screen.clear()
    rows = flights.load(flight_id)
    if rows is None:
        return False
    screen.fly_plane(heading)
    screen.show_flight(rows)
    now.count_plane()
    return True


def run():
    shown = None          # ID of the flight on the display, or given up on
    attempts = {}         # tries at loading the latest flight, by its ID
    failed_searches = 0
    while True:
        gc.collect()
        update_theme()
        if now.is_night():
            shown = None
            screen.clear()
            idle.wait(60, night=True)
            continue

        now.update_weather()
        flight = flights.search()
        if flight is None:
            failed_searches += 1
            wait = max(min(SEARCH_EVERY * 2 ** failed_searches, MAX_BACKOFF), min(flights.retry_after, MAX_RETRY_AFTER))
            print("Search failed,", failed_searches, "in a row. Waiting", wait, "s")
            device.pause(wait)
            continue
        failed_searches = 0

        if not flight:
            screen.clear()
            idle.wait(SEARCH_EVERY)
            continue

        flight_id, heading = flight
        if flight_id == shown:
            print("Same flight found, so keep showing it")
        else:
            print("New flight", flight_id)
            attempts = {flight_id: attempts.get(flight_id, 0) + 1}
            # A flight that never loads is given up on, rather than asked for over and over
            if show(flight_id, heading) or attempts[flight_id] >= MAX_DETAIL_ATTEMPTS:
                shown = flight_id
        device.pause(SEARCH_EVERY)


print("Started. Reset reason:", microcontroller.cpu.reset_reason)
if not settings.WIFI_NETWORKS:
    print("No WiFi set, opening the setup page")
    device.open_setup(wifi_store.SETUP_NO_WIFI)
if not settings.PLACE and not settings.BOUNDS_BOX:
    print("No place set, opening the setup page")
    device.open_setup(wifi_store.SETUP_PLACE)
network.connect()
if settings.PLACE and not settings.PLACE.found:
    look_up_place()
run()
