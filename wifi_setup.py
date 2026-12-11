"""Set the WiFi from a phone, with no computer needed.

When the board can't get online, code.py restarts into run() below. The board starts its own
WiFi network, the panel shows how to join it, and a web page on the board asks for the home
network's name and password. They're saved with wifi_store and the board restarts.

This runs instead of the flight display, not alongside it, as there isn't enough memory for both.
Only run() needs the board; the rest is tested on a computer by tools/test_wifi_setup.py.
"""
import gc
import time

import wifi_store

AP_NAME = "FlightWiFi"  # At most 10 letters, to fit the panel. The network has no password.
PAGE_IN_USE = 120   # Go back to showing how to join this long (s) after the page was last opened
IDLE_RESTART = 300  # Nobody using setup for this long (s): restart and try the saved WiFi again
WATCHDOG = 16
MAX_REQUEST = 2048
MAX_CLIENTS = 5      # Phones open several connections at once, some of which they never use
CLIENT_TIMEOUT = 5
NO_CLIENT = 255
DEFAULT_ADDRESS = b"\xc0\xa8\x04\x01"  # 192.168.4.1, what the ESP32 uses on its own network

PAGE_TOP = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Flight Portal</title><style>
body{font:17px system-ui,sans-serif;background:#10151f;color:#eef;margin:0;padding:24px}
main{max-width:420px;margin:auto}h1{font-size:26px}label{display:block;margin:18px 0 6px}
input,select,button{font:inherit;width:100%;box-sizing:border-box;padding:12px;border-radius:8px;border:1px solid #567;background:#fff;color:#111}
button{margin-top:24px;background:#ffb52e;border:0;font-weight:600}
.s{width:auto;margin-right:8px}.e{background:#712;padding:12px;border-radius:8px}.n{color:#9ab;font-size:15px}
</style></head><body><main><h1>Flight Portal</h1>"""
PAGE_END = "</main></body></html>"
FORM_TOP = """<p>Choose the WiFi network this display should use.</p>
<form method="post" action="/save"><label for="n">Network</label>
<select id="n" name="n" onchange="o.hidden=!!this.value">"""
FORM_END = """<option value="">Other (type the name)</option></select>
<div id="o"><label for="t">Network name</label>
<input id="t" name="t" maxlength="32" autocapitalize="off" autocorrect="off" spellcheck="false"></div>
<label for="p">Password</label>
<input id="p" name="p" type="password" maxlength="63" autocapitalize="off" autocorrect="off" spellcheck="false">
<label><input class="s" type="checkbox" onclick="p.type=this.checked?'text':'password'">Show password</label>
<button>Connect</button></form>
<p class="n">Only 2.4 GHz networks work. If yours isn't listed, move the display closer to the router and restart it.</p>
<script>var o=document.getElementById("o"),p=document.getElementById("p");o.hidden=!!document.getElementById("n").value</script>"""


def escape(text):
    for a, b in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;"), ("'", "&#39;")):
        text = text.replace(a, b)
    return text


def url_decode(data):
    """Decode a form value (bytes) to text."""
    out = bytearray()
    i = 0
    while i < len(data):
        c = data[i]
        if c == 0x2B:  # +
            out.append(0x20)
        elif c == 0x25 and i + 2 < len(data):  # %XX
            try:
                out.append(int(str(data[i + 1:i + 3], "utf-8"), 16))
                i += 2
            except ValueError:
                out.append(c)
        else:
            out.append(c)
        i += 1
    return str(bytes(out), "utf-8")


def parse_form(body):
    """Form body (bytes) to a dict of text. Raises ValueError (UnicodeError) if it isn't valid UTF-8."""
    form = {}
    for pair in body.split(b"&"):
        key, _, value = pair.partition(b"=")
        form[url_decode(key)] = url_decode(value)
    return form


def check_details(form):
    """(name, password, None), or (None, None, problem to show)."""
    ssid = form.get("n") or form.get("t") or ""
    password = form.get("p") or ""
    if not ssid:
        return None, None, "Choose a network, or type its name."
    if len(ssid.encode("utf-8")) > 32:
        return None, None, "That network name is too long."
    size = len(password.encode("utf-8"))
    if size and not 8 <= size <= 63:
        return None, None, "WiFi passwords are 8 to 63 characters. Leave it empty if the network has none."
    return ssid, password, None


def content_length(head):
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.lower() == b"content-length":
            try:
                return int(value.strip())
            except ValueError:
                return 0
    return 0


def dns_reply(query, ip):
    """Answer any name lookup with our own address, which makes phones pop the page up by themselves."""
    if len(query) < 17 or query[2] & 0x80 or query[4:6] != b"\x00\x01":
        return None
    end = 12
    while end < len(query) and query[end]:
        end += query[end] + 1
    end += 5  # the closing zero, type and class
    if end > len(query):
        return None
    is_a = query[end - 4:end - 2] == b"\x00\x01"  # only IPv4 lookups get an address
    reply = query[:2] + b"\x81\x80\x00\x01" + (b"\x00\x01" if is_a else b"\x00\x00") + b"\x00\x00\x00\x00" + query[12:end]
    if is_a:
        reply += b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x05\x00\x04" + bytes(ip)
    return reply


class Portal:
    """The web page and name server, on an esp32spi radio that already has an address."""

    def __init__(self, esp, address, networks=(), problem=None, feed=lambda: None):
        self.esp = esp
        self.networks = networks
        self.problem = problem
        self.feed = feed
        self.saved = None
        self.last_used = time.monotonic()
        self.page_opened = None
        self.ip = address
        self.address = ".".join(str(b) for b in self.ip)
        self.clients = {}  # socket: [data so far, give up at]
        self.http = esp.get_socket()
        esp.start_server(80, self.http)
        self.dns = None
        try:
            self.dns = esp.get_socket()
            esp.start_server(53, self.dns, esp.UDP_MODE)
        except OSError as e:  # the page still works by typing the address
            print("No name server:", e)
            self.dns = None

    def poll(self):
        """Do whatever is ready, without waiting on any one connection."""
        self.poll_dns()
        if len(self.clients) < MAX_CLIENTS:
            client = self.esp.socket_available(self.http)
            if client != NO_CLIENT:
                self.clients[client] = [b"", time.monotonic() + CLIENT_TIMEOUT]
        for client in list(self.clients):
            try:
                done = self.poll_client(client)
            except (OSError, RuntimeError) as e:
                print("Page request failed:", e)
                done = True
            if done:
                del self.clients[client]
                self.esp.socket_close(client)
                gc.collect()

    def poll_client(self, client):
        """Read what has arrived, and answer once the request is complete. True when finished with."""
        state = self.clients[client]
        size = self.esp.socket_available(client)
        if size:
            state[0] += self.esp.socket_read(client, min(size, 512))
            data = state[0]
            split = data.find(b"\r\n\r\n")
            if split >= 0:
                end = split + 4 + content_length(data[:split])
                if len(data) >= end:
                    self.answer(client, data[:split], data[split + 4:end])
                    return True
            if len(data) >= MAX_REQUEST:
                return True
        return time.monotonic() > state[1]

    def poll_dns(self):
        if self.dns is None:
            return
        try:
            size = self.esp.socket_available(self.dns)
            if not size:
                return
            query = self.esp.socket_read(self.dns, min(size, 512))
            remote = self.esp.get_remote_data(self.dns)
            reply = dns_reply(query, self.ip)
            if reply:
                print("Lookup:", query[12:-5])
                port = remote["port"]
                port = (port & 0xFF) << 8 | port >> 8  # the library reads it in the wrong byte order
                self.esp.socket_open(self.dns, bytes(remote["ip_addr"]), port, self.esp.UDP_MODE)
                self.esp.socket_write(self.dns, reply, self.esp.UDP_MODE)
        except (OSError, RuntimeError) as e:
            print("Name lookup failed:", e)

    def send(self, client, text):
        self.feed()
        data = text.encode("utf-8")
        for i in range(0, len(data), 1024):
            self.esp.socket_write(client, data[i:i + 1024])

    def start_page(self, client, status="200 OK"):
        self.send(client, "HTTP/1.1 " + status + "\r\nContent-Type: text/html; charset=utf-8\r\n"
                          "Cache-Control: no-store\r\nConnection: close\r\n\r\n")
        self.send(client, PAGE_TOP)

    def answer(self, client, head, body):
        parts = head.split(b"\r\n")[0].split(b" ")
        method, path = parts[0], parts[1].split(b"?")[0] if len(parts) > 1 else b""
        print("Request:", method, path)
        self.last_used = time.monotonic()
        if method == b"POST" and path == b"/save":
            try:
                ssid, password, problem = check_details(parse_form(body))
            except (ValueError, UnicodeError):
                ssid, password, problem = None, None, "Those details couldn't be read. Please try again."
            if problem is None:
                self.start_page(client)
                self.send(client, "<p>Saved. The display is restarting and will join <b>" + escape(ssid) + "</b>.</p>"
                                  "<p>If it can't, setup will start again after about a minute, so you can check the password.</p>" + PAGE_END)
                self.saved = (ssid, password)
            else:
                self.form(client, problem)
        elif path == b"/":
            self.form(client, self.problem)
        elif path == b"/favicon.ico":
            self.send(client, "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        else:  # whatever a phone asks for to check for internet: send it to the page
            self.send(client, "HTTP/1.1 302 Found\r\nLocation: http://" + self.address + "/\r\n"
                              "Content-Length: 0\r\nConnection: close\r\n\r\n")

    def form(self, client, problem):
        self.page_opened = time.monotonic()
        self.start_page(client)
        if problem:
            self.send(client, '<p class="e">' + escape(problem) + "</p>")
        self.send(client, FORM_TOP)
        for name in self.networks:
            self.send(client, '<option value="' + escape(name) + '">' + escape(name) + "</option>")
        self.send(client, FORM_END)
        self.send(client, PAGE_END)


def find_networks(esp, feed):
    """Names of nearby networks, strongest first."""
    try:
        esp.start_scan_networks()
        for _ in range(5):
            time.sleep(2)
            feed()
            found = esp.get_scan_networks()
            if found:
                names = []
                for ap in sorted(found, key=lambda a: -a.rssi):
                    try:
                        name = ap.ssid
                    except UnicodeError:
                        continue
                    if name and name not in names and name != AP_NAME:
                        names.append(name)
                return names[:12]
    except (OSError, RuntimeError) as e:
        print("Network scan failed:", e)
    return []


def start_network(esp, name):
    """Start the board's own WiFi network and return its address.

    Not esp.create_AP(): that waits for a status which ESP32 firmware 3.x never reports, so it fails even
    though the network is up. It also asks for channel 0 instead of 1.
    """
    esp._wifi_set_ap_network(name.encode("utf-8"), b"\x01")
    time.sleep(2)  # let it come up
    address = bytes(esp.ip_address)
    return address if any(address) else DEFAULT_ADDRESS


class Screen:
    """Three lines of instructions on the panel."""

    def __init__(self):
        import os
        import displayio
        import terminalio
        from adafruit_display_text import label
        from adafruit_matrixportal.matrix import Matrix
        from orientation import Orientation
        self.orientation = Orientation(os.getenv("FLIP_DISPLAY"))
        self.display = Matrix(width=64, height=32, bit_depth=2, rotation=self.orientation.rotation).display
        group = displayio.Group()
        self.labels = []
        for y, color in ((5, 0x888888), (16, 0x886600), (26, 0x888888)):
            line = label.Label(terminalio.FONT, color=color, text="")
            line.y = y
            self.labels.append(line)
            group.append(line)
        self.display.root_group = group

    def show(self, *lines):
        for line, text in zip(self.labels, lines):
            line.x = -1 if len(text) > 10 else 1
            line.text = text

    def update(self):
        self.orientation.update(self.display)


def run(reason):
    """Run setup. Always ends by restarting the board."""
    import board
    import busio
    import microcontroller
    from adafruit_esp32spi import adafruit_esp32spi
    from digitalio import DigitalInOut
    from watchdog import WatchDogMode

    watchdog = microcontroller.watchdog
    watchdog.timeout = WATCHDOG
    watchdog.mode = WatchDogMode.RESET
    try:
        known = wifi_store.load()
        print("WiFi setup. Join", AP_NAME)
        screen = Screen()
        screen.show("WiFi setup", "Starting", "")
        watchdog.feed()

        esp = adafruit_esp32spi.ESP_SPIcontrol(
            busio.SPI(board.SCK, board.MOSI, board.MISO),
            DigitalInOut(board.ESP_CS), DigitalInOut(board.ESP_BUSY), DigitalInOut(board.ESP_RESET))
        networks = find_networks(esp, watchdog.feed)
        print("Networks found:", len(networks))
        esp.reset()
        time.sleep(1)
        watchdog.feed()
        address = start_network(esp, AP_NAME)
        watchdog.feed()

        problem = None
        if reason == wifi_store.SETUP_FAILED:
            problem = ("Couldn't connect to " + known[0] + ". Check the password, or choose another network."
                       if known else "Couldn't connect to the WiFi.")
        portal = Portal(esp, address, networks, problem, watchdog.feed)
        print("Setup page at http://" + portal.address + "/ mem_free:", gc.mem_free())

        steps = (
            (8, ("On a phone", "join WiFi", AP_NAME)),
            (4, ("Then open", portal.address, "")),
        )
        step = -1
        step_ends = 0
        while portal.saved is None:
            watchdog.feed()
            portal.poll()
            screen.update()
            now = time.monotonic()
            if portal.page_opened is not None and now - portal.page_opened < PAGE_IN_USE:
                if step != -1 or not step_ends:
                    step = -1
                    step_ends = now
                    screen.show("Pick your", "WiFi on", "your phone")
            elif now >= step_ends:
                step = (step + 1) % len(steps)
                seconds, lines = steps[step]
                screen.show(*lines)
                step_ends = now + seconds
            if reason == wifi_store.SETUP_FAILED and now - portal.last_used > IDLE_RESTART:
                print("Nobody is using setup, trying the WiFi again")
                break
            time.sleep(0.02)

        if portal.saved:
            wifi_store.save(*portal.saved)
            print("WiFi details saved")
            screen.show("Saved!", "Connecting", "")
            time.sleep(2)  # let the phone finish loading the page
    except Exception as e:  # never get stuck here: a restart tries the WiFi, then setup, again
        print("WiFi setup failed:", e.__class__.__name__, e)
        time.sleep(5)
    microcontroller.reset()
