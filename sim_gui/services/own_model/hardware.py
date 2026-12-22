"""What this computer has for running a model: its system, graphics cards, memory and disks.

Only reading, and nothing is asked of a site. Where the system does not say, the value is 0 or "":
a guess would choose a build that does not start."""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ..model_servers import quiet

VENDORS = {"10de": "nvidia", "1002": "amd", "8086": "intel"}
# NVIDIA's generations by their compute capability: CUDA 13 left out everything before Turing, and
# CUDA 12.4 (the Windows build of llama.cpp for CUDA 12) came before Blackwell.
TURING, BLACKWELL = 7.5, 10.0
OLD_NVIDIA = re.compile(r"\b(GTX (?:[6-9]\d\d|10\d\d)|GT \d+|MX ?[1-3]\d\d|TITAN (?:X|XP|V|Z|BLACK)|QUADRO [KMPG]V?\d+|TESLA [KMPV]\d+)\b", re.IGNORECASE)


def run(*command, timeout=6) -> str:
    try:
        done = subprocess.run(list(command), capture_output=True, text=True, errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL, **quiet())
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def number(text) -> float:
    try:
        return float(str(text).strip())
    except ValueError:
        return 0.0


def system() -> dict:
    """windows, linux or macos, and x64 or arm64. A Python built for Intel under Rosetta says
    x86_64 on an Apple Silicon Mac: the system itself is asked."""
    name = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    machine = platform.machine().lower()
    arch = "arm64" if machine in {"arm64", "aarch64"} else "x64" if machine in {"amd64", "x86_64"} else machine
    if name == "macos" and run("sysctl", "-n", "hw.optional.arm64").strip() == "1":
        arch = "arm64"
    return {"os": name, "arch": arch}


def generation(name: str) -> float:
    """An NVIDIA card's compute capability by its name, when nothing says it."""
    return 6.1 if OLD_NVIDIA.search(name) else 12.0 if re.search(r"\bRTX (?:PRO )?(?:50\d\d|\d000 BLACKWELL)", name, re.IGNORECASE) else 8.0


def nvidia_smi() -> str:
    found = shutil.which("nvidia-smi")
    if found or os.name != "nt":
        return found or "nvidia-smi"
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe")


def nvidia_cards() -> list[dict]:
    """NVIDIA's cards with the driver's version and what decides the CUDA build: the card's
    compute capability (an older driver cannot say it; the name tells then)."""
    fields = ["name", "driver_version", "memory.total", "memory.used", "compute_cap"]
    # A card put to sleep takes seconds to wake.
    ask = lambda names: run(nvidia_smi(), "--query-gpu=" + ",".join(names), "--format=csv,noheader,nounits", timeout=20)
    cards = []
    for line in (ask(fields) or ask(fields[:4])).splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 4:
            continue
        capability = number(parts[4]) if len(parts) > 4 else 0.0
        cards.append({"vendor": "nvidia", "name": parts[0], "driver": parts[1], "memory": int(number(parts[2]) * 2 ** 20),
                      "used": int(number(parts[3]) * 2 ** 20), "compute": capability or generation(parts[0])})
    return cards


def windows_cards() -> list[dict]:
    """Every card the display drivers are installed for. Their own key holds the memory as a whole
    number; Windows' usual answer (AdapterRAM) stops at 4 GB."""
    import winreg
    cards = []
    root = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    for index in range(32):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{root}\\{index:04d}") as key:
                def value(name):
                    try:
                        return winreg.QueryValueEx(key, name)[0]
                    except OSError:
                        return ""
                vendor = VENDORS.get((re.search(r"ven_([0-9a-f]{4})", str(value("MatchingDeviceId")).lower()) or ["", ""])[1], "")
                memory = value("HardwareInformation.qwMemorySize")
                if vendor:
                    name, driver, more = str(value("DriverDesc")), str(value("DriverVersion")), {}
                    if vendor == "nvidia":  # Windows' 32.0.16.2140 is NVIDIA's 621.40
                        digits = driver.replace(".", "")[-5:]
                        driver, more = f"{digits[:3]}.{digits[3:]}", {"compute": generation(name)}
                    cards.append({"vendor": vendor, "name": name, "driver": driver, "memory": memory if isinstance(memory, int) else 0, "used": 0, **more})
        except OSError:
            continue
    # A card moved to another slot leaves its old key behind.
    return list({(card["name"], card["memory"]): card for card in cards}.values())


def linux_cards(root=Path("/sys/class/drm")) -> list[dict]:
    cards = []
    for device in sorted(root.glob("card[0-9]*/device")):
        read = lambda name: (device / name).read_text(encoding="ascii", errors="replace").strip() if (device / name).is_file() else ""
        vendor = VENDORS.get(read("vendor").removeprefix("0x"), "")
        if not vendor or "-" in device.parent.name:  # card0-HDMI-A-1 is a socket of card0
            continue
        cards.append({"vendor": vendor, "name": read("product_name") or f"{vendor.upper() if vendor == 'amd' else vendor.title()} {read('device')}",
                      "driver": "", "memory": int(number(read("mem_info_vram_total"))), "used": int(number(read("mem_info_vram_used")))})
    return cards


def cards(where: dict) -> list[dict]:
    if where["os"] == "macos":
        return []  # the memory is the computer's own there: see detect()
    found = nvidia_cards()
    others = windows_cards() if where["os"] == "windows" else linux_cards()
    # NVIDIA's own tool knows more of its cards; without it the driver's name is all there is.
    return found + [card for card in others if card["vendor"] != "nvidia" or not found]


def memory() -> dict:
    try:
        import psutil
        state = psutil.virtual_memory()
        return {"total": state.total, "free": state.available}
    except Exception:  # noqa: BLE001 - without it the choice goes by the graphics card alone
        return {"total": 0, "free": 0}


def detect() -> dict:
    where = system()
    found = cards(where)
    return {**where, "cards": found, "memory": memory(), "processor": platform.processor() or platform.machine(),
            # Apple Silicon: one memory for the processor and the graphics.
            "unified": where["os"] == "macos" and where["arch"] == "arm64"}


def main_card(computer: dict) -> dict | None:
    """The card a model would run on: the one with the most memory. A card built into the processor
    borrows the computer's own memory and is not one."""
    real = [card for card in computer["cards"] if card["memory"] >= 3 * 2 ** 30 or (card["vendor"] == "nvidia" and card["memory"])]
    return max(real, key=lambda card: card["memory"], default=None)


# -- Disks ------------------------------------------------------------------------------------------
def free_space(folder) -> int:
    """What is free where a folder is, or would be."""
    path = Path(folder).absolute()
    while not path.exists() and path != path.parent:
        path = path.parent
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return 0


def places() -> list[dict]:
    """Where the app may keep engines and models, the roomiest first: the user's own folder, and on
    Windows a folder on each other fixed disk (elsewhere other disks are somebody's to name)."""
    folders = [Path.home() / "Workroom Agent"]
    if os.name == "nt":
        try:
            import psutil
            drives = [Path(row.mountpoint) for row in psutil.disk_partitions() if "fixed" in row.opts and "rw" in row.opts]
        except Exception:  # noqa: BLE001 - the user's own disk is enough to begin with
            drives = []
        folders += [drive / "Workroom Agent" for drive in drives if drive.drive.lower() != Path.home().drive.lower()]
    rows = [{"folder": str(folder), "free": free_space(folder)} for folder in folders]
    return sorted(rows, key=lambda row: -row["free"])


# -- Who holds the graphics memory --------------------------------------------------------------------
def holders(at_least=500 * 2 ** 20) -> list[dict]:
    """The programs that hold much of the graphics memory: {"pid", "name", "memory"}, most first. They
    are named to the user, and never stopped by the app."""
    if os.name == "nt":
        held = windows_holders()
    else:
        held = {}
        for line in run(nvidia_smi(), "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits").splitlines():
            pid, _, used = line.partition(",")
            if pid.strip().isdigit():
                held[int(pid)] = held.get(int(pid), 0) + int(number(used) * 2 ** 20)
    rows = []
    for pid, used in held.items():
        if used >= at_least:
            try:
                import psutil
                name = psutil.Process(pid).name()
            except Exception:  # noqa: BLE001 - it ended meanwhile, or is the system's
                continue
            rows.append({"pid": pid, "name": name, "memory": used})
    return sorted(rows, key=lambda row: -row["memory"])


def free_on(computer: dict) -> int:
    """Free memory of the card a model would run on, as it is at this moment."""
    card = main_card(computer)
    if not card:
        return 0
    now = next((row for row in nvidia_cards() if row["name"] == card["name"]), card) if card["vendor"] == "nvidia" else card
    used = now["used"] or sum(row["memory"] for row in holders(0))
    return max(0, card["memory"] - used)


def windows_holders() -> dict:
    """Windows' own counter of each program's memory on the cards, any maker's (nvidia-smi has no
    numbers there). Asked by its English name, which works in every language of Windows."""
    import ctypes
    from ctypes import wintypes

    class Item(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_longlong)]
    held: dict = {}
    try:
        pdh = ctypes.WinDLL("pdh")
        query, counter = ctypes.c_void_p(), ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, None, ctypes.byref(query)):
            return held
        try:
            if pdh.PdhAddEnglishCounterW(query, "\\GPU Process Memory(*)\\Dedicated Usage", None, ctypes.byref(counter)) or pdh.PdhCollectQueryData(query):
                return held
            size, count = wintypes.DWORD(), wintypes.DWORD()
            large = 0x00000400
            pdh.PdhGetFormattedCounterArrayW(counter, large, ctypes.byref(size), ctypes.byref(count), None)
            if not size.value:
                return held
            buffer = ctypes.create_string_buffer(size.value)
            if pdh.PdhGetFormattedCounterArrayW(counter, large, ctypes.byref(size), ctypes.byref(count), buffer):
                return held
            for row in ctypes.cast(buffer, ctypes.POINTER(Item))[:count.value]:
                pid = re.match(r"pid_(\d+)_", row.name or "")
                if pid and row.status in (0, 1):
                    held[int(pid[1])] = held.get(int(pid[1]), 0) + int(row.value)
        finally:
            pdh.PdhCloseQuery(query)
    except (OSError, AttributeError):
        return {}
    return held
