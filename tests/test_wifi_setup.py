"""Tests for wifi_setup.py and wifi_store.py, run on a computer: python3 tests/test_wifi_setup.py

Uses a fake ESP32 radio, so the whole page (form, save, phone internet checks, name server) is exercised.
"""
import os
import random
import struct
import sys
from urllib.parse import quote_plus, urlencode

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "circuitpy"))
import place as places  # noqa: E402
import wifi_setup as ws  # noqa: E402
import wifi_store as store  # noqa: E402


class FakeEsp:
    UDP_MODE = 1

    def __init__(self):
        self.sockets = 0
        self.waiting = []  # requests, each a list of packets
        self.open = {}
        self.out = b""
        self.closed = 0
        self.dns_in = b""
        self.dns_out = None

    def get_socket(self):
        self.sockets += 1
        return self.sockets - 1

    def start_server(self, port, sock, mode=0):
        pass

    def socket_available(self, sock):
        if sock == 0:
            if not self.waiting:
                return 255
            self.next = getattr(self, "next", 4) + 1
            self.open[self.next] = self.waiting.pop(0)
            return self.next
        if sock == 1:
            return len(self.dns_in)
        return len(self.open[sock][0]) if self.open[sock] else 0

    def socket_read(self, sock, size):
        if sock == 1:
            data, self.dns_in = self.dns_in, b""
            return data
        packets = self.open[sock]
        data, packets[0] = packets[0][:size], packets[0][size:]
        if not packets[0]:
            packets.pop(0)
        return data

    def socket_write(self, sock, data, mode=0):
        if sock == 1:
            self.dns_out = bytes(data)
        else:
            self.out += data

    def socket_open(self, sock, ip, port, mode):
        self.dns_to = (ip, port)

    def get_remote_data(self, sock):
        return {"ip_addr": b"\xc0\xa8\x04\x02", "port": struct.unpack("<H", struct.pack(">H", 50123))[0]}

    def socket_close(self, sock):
        self.closed += 1


def ask(portal, *packets):
    portal.esp.out = b""
    portal.esp.waiting.append(list(packets))
    for _ in range(5):
        portal.poll()
    return portal.esp.out.decode("utf-8")


def post(portal, fields, split=None):
    body = urlencode(fields).encode()
    head = b"POST /save HTTP/1.1\r\nHost: x\r\nContent-length: %d\r\n\r\n" % len(body)
    return ask(portal, head, body) if split else ask(portal, head + body)


def test_store():
    nvm = bytearray(b"\xff" * 256)  # erased flash
    nvm[0:6] = b"\xf1\x1c\x50\x00\x00\x07"  # code.py's plane counter, which must survive everything below
    assert store.load(nvm) is None and store.take_setup_request(nvm) == 0
    store.request_setup(store.SETUP_NO_WIFI, nvm)
    assert store.load(nvm) is None
    assert store.take_setup_request(nvm) == store.SETUP_NO_WIFI and store.take_setup_request(nvm) == 0
    store.save("Café ✈", "p" * 63, nvm)
    store.save("Home", "secret-pass", nvm)
    assert store.load(nvm) == ("Home", "secret-pass") and b"ppp" not in nvm
    store.request_setup(store.SETUP_FAILED, nvm)
    assert store.load(nvm) == ("Home", "secret-pass")  # asking for setup keeps the saved network
    assert store.take_setup_request(nvm) == store.SETUP_FAILED
    store.save("Open", "", nvm)
    assert store.load(nvm) == ("Open", "")
    store.clear(nvm)
    assert store.load(nvm) is None and b"Open" not in nvm
    assert nvm[0:6] == b"\xf1\x1c\x50\x00\x00\x07"


def test_form():
    rng = random.Random(1)
    chars = "abc XYZ09&=+%#\"'<>/\\?é✈\U0001f600"
    for _ in range(3000):
        fields = {k: "".join(rng.choice(chars) for _ in range(rng.randint(0, 20))) for k in "ntp"}
        assert ws.parse_form(urlencode(fields).encode()) == fields
    assert ws.url_decode(b"100%") == "100%" and ws.url_decode(b"%zz") == "%zz"
    assert ws.url_decode(b"%41") == "A" and ws.url_decode(quote_plus("a b").encode()) == "a b"
    assert ws.check_wifi({"n": "A", "t": "B", "p": "12345678"}) == (("A", "12345678"), None)
    assert ws.check_wifi({"n": "", "t": "B", "p": ""}) == (("B", ""), None)
    assert ws.check_wifi({"n": ws.KEEP, "p": ""}) == (None, None)
    for bad in ({}, {"n": "A", "p": "short"}, {"n": "A", "p": "x" * 64}, {"t": "x" * 33}):
        assert ws.check_wifi(bad)[1], bad
    assert ws.check_place({"w": " "}, None, True)[1] and ws.check_place({"w": " "}, None, False) == (None, None)
    new, problem = ws.check_place({"w": " 98109 ", "m": "8", "d": "south"}, None, True)
    assert (new.query, new.miles, new.looking, new.found, problem) == ("98109", 8, "south", False, None)
    new = ws.check_place({"w": "x", "m": "99", "d": "up"}, None, True)[0]
    assert (new.miles, new.looking) == (4, "any")
    now = places.Place("98109", 4, "any", 42.3, -71.0, -18000, "Seattle, WA")
    assert ws.check_place({"w": "98109", "m": "4", "d": "any"}, now, False) == (None, None)
    new = ws.check_place({"w": "98109", "m": "2", "d": "any"}, now, False)[0]
    assert new.found and new.miles == 2 and new.name == "Seattle, WA"  # no second lookup
    assert not ws.check_place({"w": "02128", "m": "4", "d": "any"}, now, False)[0].found


def test_page():
    portal = ws.Portal(FakeEsp(), ws.DEFAULT_ADDRESS, ["Home", '<script>"&'], "Couldn't connect to <b>")
    page = ask(portal, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
    assert page.startswith("HTTP/1.1 200 OK\r\n") and page.endswith("</html>")
    assert '<option value="Home">Home</option>' in page
    assert "&lt;script&gt;&quot;&amp;" in page and '<script>"&' not in page
    assert "Couldn&#39;t connect to &lt;b&gt;" in page
    for path in (b"/generate_204", b"/hotspot-detect.html", b"/connecttest.txt?x=1"):
        assert "302 Found\r\nLocation: http://192.168.4.1/\r\n" in ask(portal, b"GET " + path + b" HTTP/1.1\r\n\r\n")
    assert "404" in ask(portal, b"GET /favicon.ico HTTP/1.1\r\n\r\n")
    for junk in (b"\r\n\r\n", b"GET\r\n\r\n", b"\xff\xfe \x00\r\n\r\n"):
        ask(portal, junk)
    assert "8 to 63" in post(portal, {"n": "Home", "p": "short"}) and portal.saved is None
    ask(portal, b"POST /save HTTP/1.1\r\nContent-Length: 5\r\n\r\nn=%ff")
    assert portal.saved is None
    assert "Saved" in post(portal, {"n": "", "t": "My & Net", "p": "p+a=s s%1"}, split=True)
    assert portal.saved == (("My & Net", "p+a=s s%1"), None)
    assert portal.esp.closed == 11 and not portal.clients
    # Connections a phone opens but never uses mustn't hold up the others, and are dropped in the end
    portal.esp.waiting += [[], []]
    portal.poll()
    portal.poll()
    assert "302" in ask(portal, b"GET /generate_204 HT", b"TP/1.1\r\n\r\n") and len(portal.clients) == 2
    for state in portal.clients.values():
        state[1] = 0
    portal.poll()
    assert not portal.clients


def test_page_again():
    """Coming back to change things: the current WiFi can be kept, and the place is filled in."""
    place = places.Place('O"Fallon', 8, "west", 38.6, -89.9, -21600, "O'Fallon, IL")
    portal = ws.Portal(FakeEsp(), ws.DEFAULT_ADDRESS, ["Home", "Other net"], None, keep="Home", place=place)
    page = ask(portal, b"GET / HTTP/1.1\r\n\r\n")
    assert '<option value="*keep">Keep using Home</option><option value="Other net">' in page
    assert 'value="O&quot;Fallon"' in page and '"8" selected' in page and '"west" selected' in page
    assert page.count(" selected") == 2
    page = post(portal, {"n": ws.KEEP, "t": "", "p": "", "w": "Quincy, MA", "m": "2", "d": "north"})
    assert "join <b>Home</b>" in page and "looks up <b>Quincy, MA</b>" in page
    wifi, new = portal.saved
    assert wifi is None and (new.query, new.miles, new.looking) == ("Quincy, MA", 2, "north")
    portal = ws.Portal(FakeEsp(), ws.DEFAULT_ADDRESS, ["Home"], place_needed=True)
    assert "Type your ZIP" in post(portal, {"n": "Home", "p": "12345678", "w": ""}) and portal.saved is None


def test_dns():
    def query(kind):
        return b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07captive\x05apple\x03com\x00" + struct.pack(">HH", kind, 1)
    reply = ws.dns_reply(query(1), b"\xc0\xa8\x04\x01")
    assert reply[:8] == b"\x12\x34\x81\x80\x00\x01\x00\x01" and reply.endswith(b"\x00\x04\xc0\xa8\x04\x01")
    assert ws.dns_reply(query(28), b"\xc0\xa8\x04\x01")[6:8] == b"\x00\x00"
    for bad in (b"", b"x" * 12, query(1)[:-6], reply):
        assert ws.dns_reply(bad, b"\xc0\xa8\x04\x01") is None
    portal = ws.Portal(FakeEsp(), ws.DEFAULT_ADDRESS)
    portal.esp.dns_in = query(1)
    portal.poll()
    assert portal.esp.dns_out == reply and portal.esp.dns_to == (b"\xc0\xa8\x04\x02", 50123)


def test_panel_text():
    assert len(ws.AP_NAME) <= 10


for name, test in sorted(globals().copy().items()):
    if name.startswith("test_"):
        test()
        print(name[5:] + ": OK")
print("ALL TESTS PASSED")
