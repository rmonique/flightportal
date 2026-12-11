"""Tests for flights.py with a fake network, run on a computer: python3 tests/test_flights.py"""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "circuitpy"))


class Response:
    def __init__(self, status=200, data=None, body=b"", headers=None):
        self.status_code = status
        self.data = data
        self.body = body
        self.headers = headers or {}
        self.closed = False

    def json(self):
        if self.data is None:
            raise ValueError("syntax error in JSON")
        return self.data

    def iter_content(self, chunk_size):
        for i in range(0, len(self.body), chunk_size):
            yield self.body[i:i + chunk_size]

    def close(self):
        self.closed = True


reply = None
reconnects = []


def get(url, headers):
    if isinstance(reply, Exception):
        raise reply
    return reply


def get_header(response, name):
    return response.headers.get(name)


def fake(name, **contents):
    sys.modules[name] = module = types.ModuleType(name)
    module.__dict__.update(contents)
    return module


# flights.py only uses these parts of the modules that need the board
fake("device", feed=lambda: None)
fake("now", set_from_response=lambda response: None)
fake("network", get=get, get_header=get_header, ERRORS=(RuntimeError, OSError, MemoryError),
     connect=lambda: reconnects.append(1), print_body_preview=lambda response: None)
settings = fake("settings", BOUNDS_BOX="1,2,3,4", MAX_ALTITUDE=0)
import gc  # noqa: E402

gc.mem_free = lambda: 0
import flights  # noqa: E402

flights.AIRCRAFT_FILE = os.path.join(HERE, "..", "circuitpy", "ICAO.csv")


def plane(altitude, heading=90):
    return ["hex", 1.0, 2.0, heading, altitude, 300, "", "", "B738", "", 0, "BOS", "JFK", "B61"]


# Searching
extras = {"version": 4, "full_count": 9000, "short": ["not", "a", "flight"]}
reply = Response(data=extras)
assert flights.search() is False and reply.closed
reply = Response(data=dict(extras, high=plane(9000), low=plane(700, 270), middle=plane(4000)))
assert flights.search() == ("low", 270)
settings.MAX_ALTITUDE = 5000
reply = Response(data={"high": plane(9000)})
assert flights.search() is False
reply = Response(data={"high": plane(9000), "ok": plane(4000, None)})
assert flights.search() == ("ok", None)
settings.MAX_ALTITUDE = 0

# Searches that fail
for reply in (Response(status=500), Response(data=None)):
    assert flights.search() is None and reply.closed and not reconnects
for wait, want in (("120", 120), ("Wed, 21 Oct 2015 07:28:00 GMT", 0)):
    reply = Response(status=429, headers={"Retry-After": wait})
    assert flights.search() is None and flights.retry_after == want
for reply in (OSError("gone"), MemoryError()):
    reconnects.clear()
    assert flights.search() is None and reconnects and flights.retry_after == 0

# Details
DETAILS = b'''{"identification":{"number":{"default":"B61070"},"callsign":"JBU1070"},
"aircraft":{"model":{"code":"B738","text":"Boeing 737-8H4(WL)"}},"airline":{"name":"JetBlue"},
"airport":{"origin":{"name":"Boston Logan International Airport","code":{"iata":"BOS"}},
"destination":{"name":"New York JFK Airport","code":{"iata":"JFK"}}},"trail":[1,2,3]}'''
reply = Response(body=DETAILS)
assert flights.load("x") == (("B61070", "JetBlue"), ("BOS-JFK", "Boston Logan International-New York JFK"),
                             ("B738", "Boeing 737-800")), flights.load("x")
reply = Response(body=DETAILS.replace(b'"B61070"', b"null").replace(b'"B738"', b'"ZZZZ"'))
rows = flights.load("x")
assert rows[0][0] == "JBU1070" and rows[2] == ("ZZZZ", "Boeing 737-8H4(WL)")
reply = Response(body=b'{"identification":null,"aircraft":null,"airline":null,"airport":{"origin":null,"destination":{"code":{"iata":"JFK"}}},"trail":[]}')
assert flights.load("x") == (("", ""), ("-JFK", ""), ("", ""))
for reply in (Response(status=404), Response(body=b"[]"), Response(body=DETAILS[:200]), Response(body=b"")):
    assert flights.load("x") is None and reply.closed
reconnects.clear()
reply = OSError("gone")
assert flights.load("x") is None and reconnects
print("ALL TESTS PASSED")
