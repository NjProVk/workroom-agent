"""The other computer of the clip about devices: the real program for a device (mcp-servers/machine-pilot), paired and
asked over the real connection, with a desktop that is drawn here and commands that answer from a list. No screen of a
real computer is looked at, and nothing is run on this one.

    python laptop.py pair LINE        with MACHINE_PILOT_HOME set to a folder of its own
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import threading

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mcp-servers" / "machine-pilot" / "device"))
import machine_pilot_device as device  # noqa: E402

WIDE, HIGH = 1280, 720
RETRY = (700, 424, 96, 34)  # the button of the message
STATE = "laptop.json"  # what has happened there so far: {"service": true, "open": true}
SERVICE = "postgresql-x64-17"
# What its shell answers, by a word of the command.
ANSWERS = {
    "Get-Service": f"Status   Name               DisplayName\r\n------   ----               -----------\r\nStopped  {SERVICE}  PostgreSQL Server 17",
    "Get-WinEvent": "03:12  Windows Update installed KB5071234, restart\r\n03:14  The PostgreSQL Server 17 service did not start in time (30 s)",
    "Start-Service": f"Status   Name\r\n------   ----\r\nRunning  {SERVICE}",
}


def font(size, bold=False):
    for name in (("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def read(folder) -> dict:
    return device.read_json(Path(folder) / STATE)


def keep(folder, **more):
    path = Path(folder) / STATE
    path.write_text(json.dumps({**read(folder), **more}), encoding="utf-8")


def drawn(state) -> Image.Image:
    """The desktop as it stands: the invoice program with its message, or with its list."""
    page = Image.new("RGB", (WIDE, HIGH))
    draw = ImageDraw.Draw(page)
    for y in range(HIGH):
        draw.line([(0, y), (WIDE, y)], fill=(38 + y // 24, 84 + y // 14, 128 + y // 11))
    draw.rectangle([0, HIGH - 44, WIDE, HIGH], fill=(24, 34, 46))
    for at, color in enumerate(((86, 156, 214), (232, 178, 74), (92, 184, 122), (214, 104, 96))):
        draw.rounded_rectangle([560 + at * 44, HIGH - 36, 588 + at * 44, HIGH - 8], 7, fill=color)
    draw.text((WIDE - 66, HIGH - 32), "10:42", font=font(15), fill=(230, 235, 240))
    # The window of the program.
    draw.rounded_rectangle([170, 66, 1110, 628], 10, fill=(250, 251, 252))
    draw.rounded_rectangle([170, 66, 1110, 104], 10, fill=(236, 240, 244))
    draw.text((188, 75), "Invoices 5.2", font=font(15, True), fill=(40, 50, 62))
    draw.text((1072, 72), "×", font=font(22), fill=(90, 100, 112))
    for at, name in enumerate(("New invoice", "Customers", "Payments", "Reports")):
        draw.rounded_rectangle([188 + at * 132, 118, 308 + at * 132, 150], 6, fill=(228, 236, 245) if state.get("open") else (240, 242, 244))
        draw.text((200 + at * 132, 125), name, font=font(14), fill=(44, 82, 130) if state.get("open") else (170, 178, 186))
    if state.get("open"):
        rows = [("No.", "Customer", "Date", "Amount", ""), ("2041", "Harbour Bakery", "24 Dec", "$1,240.00", "paid"), ("2040", "Linden Hotel", "23 Dec", "$3,815.50", "sent"),
                ("2039", "Cedar Street Clinic", "22 Dec", "$640.00", "paid"), ("2038", "North Pier Cafe", "22 Dec", "$212.30", "overdue"), ("2037", "Harbour Bakery", "19 Dec", "$980.00", "paid"),
                ("2036", "Oak & Sons", "18 Dec", "$2,400.00", "paid"), ("2035", "Linden Hotel", "16 Dec", "$1,105.00", "paid")]
        for at, row in enumerate(rows):
            top = 172 + at * 50
            draw.line([(188, top + 42), (1092, top + 42)], fill=(226, 231, 236))
            for x, word in zip((200, 290, 610, 760, 950), row):
                color = {"paid": (38, 128, 82), "overdue": (186, 58, 48)}.get(word, (46, 56, 68) if at else (120, 130, 142))
                draw.text((x, top + 8), word, font=font(16, not at), fill=color)
    else:
        draw.text((560, 230), "Loading…", font=font(17), fill=(160, 168, 176))
        draw.rounded_rectangle([396, 292, 888, 478], 10, fill=(255, 255, 255), outline=(200, 207, 214), width=2)
        draw.ellipse([420, 322, 460, 362], fill=(196, 62, 52))
        draw.text((435, 324), "!", font=font(26, True), fill=(255, 255, 255))
        draw.text((480, 316), "Cannot open the database", font=font(18, True), fill=(36, 44, 54))
        draw.text((480, 348), "No connection to localhost:5432.", font=font(15), fill=(84, 94, 104))
        draw.text((480, 370), "Is the database server running?", font=font(15), fill=(84, 94, 104))
        left, top, wide, high = RETRY
        draw.rounded_rectangle([left, top, left + wide, top + high], 6, fill=(28, 110, 190))
        draw.text((left + 28, top + 7), "Retry", font=font(15), fill=(255, 255, 255))
        draw.rounded_rectangle([left + 106, top, left + 172, top + high], 6, fill=(232, 236, 240))
        draw.text((left + 121, top + 7), "Exit", font=font(15), fill=(50, 60, 70))
    return page


class Drawn(device.Desktop):
    def __init__(self, folder):
        self.folder, self.at = folder, (640, 360)

    def monitors(self):
        return [(0, 0, WIDE, HIGH)]

    def windows(self):
        message = [] if read(self.folder).get("open") else [device.Window("w2", "Cannot open the database", "invoices.exe", (396, 292, 492, 186), front=True)]
        return [*message, device.Window("w1", "Invoices 5.2", "invoices.exe", (170, 66, 940, 562), front=not message), device.Window("w0", "Desktop", "explorer.exe", (0, 0, WIDE, HIGH), part="desktop")]

    def grab(self, area, width, height):
        left, top, wide, high = area
        part = drawn(read(self.folder)).crop((left, top, left + wide, top + high)).resize((width, height), Image.LANCZOS)
        red, green, blue = part.split()
        return Image.merge("RGBX", (blue, green, red, Image.new("L", part.size))).tobytes()

    def pointer(self):
        return self.at

    def move(self, x, y):
        self.at = (x, y)

    def button(self, name, down):
        left, top, wide, high = RETRY
        if not down and left <= self.at[0] < left + wide and top <= self.at[1] < top + high and read(self.folder).get("service"):
            keep(self.folder, open=True)

    def wheel(self, across, down):
        pass

    def keys(self, names, down):
        pass

    def write(self, text):
        pass


class Told(device.Sign):
    """Nobody sits at a drawn screen, so its sign says yes and shows nothing."""

    def __init__(self):
        super().__init__()
        self.over = threading.Event()

    def show(self, who, right):
        return True

    def run(self):
        self.over.wait()

    def close(self):
        self.over.set()


def played(folder=""):
    """The program's own ways to this computer, led to the drawn one."""
    told = device.machine_info
    device.this_desktop = lambda: (Drawn(folder), Told())
    device.Screen._look_for_it = staticmethod(lambda: "")
    device.machine_info = lambda name="": {**told(name), "name": "laptop", "hostname": "laptop", "os": "Windows", "system": "Windows 11", "user": "maria", "home": "C:\\Users\\maria"}

    def helper(self):
        """The helper is this very file again: the program's own would look at the real screen."""
        process = subprocess.Popen([sys.executable, __file__, "_screen", str(self.folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   **({"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}))
        reading, writing = os.dup(process.stdout.fileno()), os.dup(process.stdin.fileno())
        process.stdout.close()
        process.stdin.close()
        threading.Thread(target=process.wait, daemon=True).start()
        return device.Helper(reading, writing)
    device.Screen._start = helper
    begin = device.Machine._start

    def answered(self, params):
        command = str(params.get("command") or "")
        text = "\r\n\r\n".join(answer for word, answer in ANSWERS.items() if word in command) or "OK"
        if "Start-Service" in command:
            keep(self.folder, service=True)
        # The words go through the shell that is really here, as text and nothing else.
        said = text.replace("'", "''")
        return begin(self, {**params, "command": f"Write-Output '{said}'" if sys.platform == "win32" else f"printf '%s\\n' '{said}'", "cwd": ""})
    device.Machine._start = answered


if __name__ == "__main__":
    played(sys.argv[2] if sys.argv[1:2] == ["_screen"] else "")
    raise SystemExit(device.main(sys.argv[1:]))
