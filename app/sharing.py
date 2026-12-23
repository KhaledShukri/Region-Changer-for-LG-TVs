"""Shares the VPN with the TV over a network cable, with Windows' own Internet Connection Sharing.

It is the same switch as: Network Connections > the VPN > Properties > Sharing. Windows allows it only for administrators, so this part
runs as a second, short copy of the program after Windows has asked the person. It changes two connections and remembers which.
"""
import ipaddress
import json
import re
import subprocess
import sys
import time
import winreg
from pathlib import Path

import pythoncom
import pywintypes
import win32com.client
import win32event
import win32process
from win32com.shell import shell, shellcon

from . import vpn as vpns
from .tv import HIDDEN, Cancelled, TVError, data_folder, neighbours, never, powershell, wake

SOURCE, TARGET, OFF = 0, 1, -1  # what Windows calls "public" and "private"
GUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
ADAPTERS = """$gate=@(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue).InterfaceIndex
$ip=@(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '169.254.*' })
ConvertTo-Json -Compress -InputObject @(Get-NetAdapter -ErrorAction Stop | Where-Object Status -eq 'Up' | ForEach-Object { $i=$_.ifIndex; @{
 name=$_.Name; about=[string]$_.InterfaceDescription; guid=([string]$_.InterfaceGuid).Trim('{}').ToLower(); real=[bool]$_.HardwareInterface; cable=($_.PhysicalMediaType -eq '802.3'); internet=($gate -contains $i)
 address=[string](@($ip | Where-Object InterfaceIndex -eq $i | Sort-Object SkipAsSource | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" })[0]) } })"""


def adapters():
    try:
        result = powershell(ADAPTERS, 90)
        if result.returncode:
            raise TVError("share_failed", result.stderr.strip()[-200:])
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise TVError("share_failed", exc) from exc


def cables(found):
    return [a for a in found if a["real"] and a["cable"]]


def pick(options, ask):
    """One option is taken. With more, the person chooses; nothing is guessed."""
    if len(options) < 2:
        return options[0] if options else None
    name = ask([a["name"] for a in options])
    return next((a for a in options if a["name"] == name), None)


def choose(found, ask_vpn=lambda names: None, ask_cable=lambda names: None):
    """(VPN connection, cable to the TV)."""
    words = lambda a: (a["name"] + " " + a["about"]).lower()
    tunnels = [a for a in found if "windscribe" in words(a)] or [a for a in found if not a["cable"] and any(w in words(a) for w in ("wireguard", "wintun"))]
    tunnel = pick(tunnels, ask_vpn)
    if not tunnel:
        raise TVError("share_no_vpn", [a["name"] for a in tunnels])
    wired = [a for a in cables(found) if a["guid"] != tunnel["guid"]]
    free = [a for a in wired if not a["internet"]]
    cable = pick(free, ask_cable)
    if not cable:
        raise TVError("share_no_cable" if not wired else "share_cable_busy" if not free else "share_many_cables", [a["name"] for a in wired])
    return tunnel, cable


def remote_control():
    """What looks like someone controlling this computer from far away, or ''. Sharing can cut that connection."""
    ports = {"3389": "Remote Desktop", "5985": "WinRM", "5986": "WinRM", "22": "SSH", "5900": "VNC"}
    try:
        text = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, errors="replace", timeout=10, creationflags=HIDDEN).stdout
        for parts in map(str.split, text.splitlines()):
            if len(parts) >= 5 and parts[-1] != "0" and parts[1].rpartition(":")[2] in ports and parts[2].rpartition(":")[2] != "0":
                return ports[parts[1].rpartition(":")[2]]
        text = powershell("(Get-Process | Where-Object ProcessName -match '^(AnyDesk|TeamViewer|RustDesk|QuickAssist)').ProcessName | Sort-Object -Unique", 10).stdout
        return " / ".join(text.split())
    except (OSError, subprocess.SubprocessError):
        return "?"


def gives_addresses(find, sleep=time.sleep, tries=8):
    """Does Windows hand out addresses on the cable? True, False, or None when that cannot be told.
    find() gives the cable's own address, which Windows changes while sharing starts; an old address must not count."""
    address, moved = find(), False
    for attempt in range(tries):
        if not address:
            return None
        ip = address.partition("/")[0]
        try:
            result = subprocess.run(["netstat", "-ano", "-p", "udp"], capture_output=True, text=True, errors="replace", timeout=15, creationflags=HIDDEN)
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode:
            return None
        listening = any(line.split()[1:2] and line.split()[1] in ("0.0.0.0:67", ip + ":67") for line in result.stdout.splitlines())
        now = find()
        if listening and now == address:
            return True
        moved, address = moved or now != address, now
        if attempt + 1 < tries:
            sleep(1)
    return None if moved else False


class Windows:
    """The Windows object behind the Sharing tab, and what belongs to it."""

    def __init__(self, sleep=time.sleep):
        self.manager, self.sleep = win32com.client.Dispatch("HNetCfg.HNetShare"), sleep

    def roles(self):
        self.rows = {}
        for connection in self.manager.EnumEveryConnection:
            guid, settings = (self.manager.NetConnectionProps(connection).Guid or "").strip("{}").lower(), self.manager.INetSharingConfigurationForINetConnection(connection)
            role = int(settings.SharingConnectionType) if settings.SharingEnabled else OFF
            if not guid or guid in self.rows or role not in (SOURCE, TARGET, OFF):
                raise TVError("share_failed", "Windows gave an incomplete list of connections")
            self.rows[guid] = (role, settings)
        return {guid: role for guid, (role, _settings) in self.rows.items()}

    def set(self, guid, role):
        self.roles()
        settings = self.rows[guid][1]
        settings.DisableSharing() if role == OFF else settings.EnableSharing(role)

    def live(self, *guids):
        """Are these connections still plugged in and on?"""
        return set(guids) <= {a["guid"] for a in adapters()}

    def gives_addresses(self, cable, tries=8):
        return gives_addresses(lambda: next((a["address"] for a in adapters() if a["guid"] == cable), ""), self.sleep, tries)

    @staticmethod
    def restart_service():
        """Returns what went wrong, or ''."""
        result = powershell("Restart-Service SharedAccess -Force -ErrorAction Stop", 60)
        return "" if result.returncode == 0 else "the sharing service did not restart: " + result.stderr.strip()[-200:]


def put(windows, guid, role, sleep):
    """Windows sometimes reports an error for a change that worked, so the real state decides."""
    if windows.roles()[guid] == role:
        return
    problem = ""
    try:
        windows.set(guid, role)
    except Exception as exc:  # noqa: BLE001 - COM errors have no common base
        problem = str(exc)
    for _attempt in range(4):
        sleep(1)
        if windows.roles().get(guid) == role:
            return
    raise TVError("share_admin" if "80070005" in problem or "-2147024891" in problem else "share_failed", problem)


def share(windows, vpn, cable, sleep=time.sleep, stopped=never, same_country=lambda: True):
    """Turns sharing on. On failure or Cancel both connections are put back as they were. Returns what could not be confirmed."""
    before = windows.roles()
    if vpn not in before or cable not in before or vpn == cable:
        raise TVError("share_failed", "connection not listed by Windows")
    if any(role != OFF for guid, role in before.items() if guid not in (vpn, cable)) or before[vpn] == TARGET or before[cable] == SOURCE:
        raise TVError("share_other")

    def step(guid, role):
        if stopped():
            raise Cancelled()
        put(windows, guid, role, sleep)

    def still(source, target):
        """The slow steps give people time to pull a cable or change a setting."""
        now = windows.roles()
        if now.get(vpn) != source or now.get(cable) != target or any(r != OFF for g, r in now.items() if g not in (vpn, cable)) or not windows.live(vpn, cable):
            raise TVError("share_changed")
        if stopped():
            raise Cancelled()
    try:
        try:
            step(vpn, SOURCE)
        except TVError as exc:
            if exc.key != "share_failed" or windows.roles().get(cable) != TARGET:
                raise
            step(cable, OFF)  # left over from before: Windows can refuse a new source until it is off
            step(vpn, SOURCE)
        step(cable, TARGET)
        given = windows.gives_addresses(cable)
        if given is False:  # only a certain no is a reason to disturb the connection again
            still(SOURCE, TARGET)
            step(cable, OFF)
            step(vpn, OFF)
            still(OFF, OFF)
            trouble = windows.restart_service()
            step(vpn, SOURCE)
            step(cable, TARGET)
            if windows.gives_addresses(cable) is False:
                raise TVError("share_no_address", trouble or "")
        if not same_country():
            raise TVError("share_changed", "the VPN's country changed or is not known")
        given = windows.gives_addresses(cable, 3)  # it can stop again meanwhile
        still(SOURCE, TARGET)
        if given is False:
            raise TVError("share_no_address")
        return [] if given else ["addresses_unknown"]
    except Exception:
        undo(windows, before, vpn, cable, sleep)
        raise


def undo(windows, before, vpn, cable, sleep):
    """Turned off: the TV's side first. Turned on again: the source first. Settings changed by someone else meanwhile are left alone."""
    try:
        for guid in sorted((vpn, cable), key=lambda g: (before[g] != OFF, before[g] == TARGET, g == vpn)):
            now = windows.roles()
            if any(role != OFF for other, role in now.items() if other not in (vpn, cable)):
                raise TVError("share_undo", "another connection is shared now")
            put(windows, guid, before[guid], sleep)
        if any(windows.roles().get(g) != before[g] for g in (vpn, cable)):
            raise TVError("share_undo")
    except Exception as exc:
        raise TVError("share_undo", exc) from exc


def stop(windows, pair, sleep=time.sleep):
    now = windows.roles()
    for guid in sorted((g for g in pair if g in now), key=lambda g: now[g] != TARGET):  # the cable first
        put(windows, guid, OFF, sleep)


# ---------------------------------------------------------------- after a restart of the computer
KEEP, SERVICE, VALUE = r"SOFTWARE\Microsoft\Windows\CurrentVersion\SharedAccess", r"SYSTEM\CurrentControlSet\Services\SharedAccess", "EnableRebootPersistConnection"
MODES = {2: "Automatic", 3: "Manual", 4: "Disabled"}


def _start_mode():
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SERVICE) as key:
        return winreg.QueryValueEx(key, "Start")[0]


def _set_keep(value):
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, KEEP, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
        try:
            old = winreg.QueryValueEx(key, VALUE)[0]
        except FileNotFoundError:
            old = None
        if value is not None:
            winreg.SetValueEx(key, VALUE, 0, winreg.REG_DWORD, value)
        elif old is not None:
            winreg.DeleteValue(key, VALUE)
        return old


def _set_mode(mode):
    if _start_mode() != mode:
        powershell(f"Set-Service SharedAccess -StartupType {MODES[mode]} -ErrorAction Stop", 30)
    if _start_mode() != mode:
        raise OSError("the start mode of the sharing service did not change")


def keep_after_restart():
    """Windows forgets a shared connection after a restart unless it is told to keep it (Microsoft KB4055559). Returns the old settings, or None if it failed."""
    try:
        mode = _start_mode()
        if mode not in MODES:
            return None
        value = _set_keep(1)
        try:
            _set_mode(2)
        except (OSError, subprocess.SubprocessError):
            _set_keep(value)
            raise
        return {"value": value, "mode": mode}
    except (OSError, subprocess.SubprocessError):
        return None


def forget_after_restart(old):
    try:
        _set_keep(old["value"])
        _set_mode(old["mode"])
        return True
    except (OSError, KeyError, subprocess.SubprocessError):
        return False


# ---------------------------------------------------------------- the administrator copy
MEMORY, ANSWER, STOP = "sharing.json", "sharing-answer.json", "sharing-stop"


def main(action, folder, *details):
    """Runs as administrator: 'on' <vpn> <cable> <countries, with commas>, 'off', or 'restart' <cable>. The answer file tells the window how it went."""
    folder = Path(folder)
    memory, result = folder / MEMORY, {"ok": True, "notes": []}
    try:
        pythoncom.CoInitialize()
        if action == "on":
            tunnel, cable, seen = details
            found = adapters()
            if not any(a["guid"] == cable and not a["internet"] for a in cables(found)) or not any(a["guid"] == tunnel for a in found):
                raise TVError("share_changed")
            result["notes"] = share(Windows(), tunnel, cable, stopped=(folder / STOP).exists, same_country=lambda: vpns.same_country(seen.split(",")))
            old = json.loads(memory.read_text(encoding="utf-8")).get("keep") if memory.exists() else None
            keep = keep_after_restart()
            if not keep:
                result["notes"].append("not_kept")
            memory.write_text(json.dumps({"pair": [tunnel, cable], "keep": old or keep}), encoding="utf-8")
        elif action == "off" and memory.exists():
            data = json.loads(memory.read_text(encoding="utf-8"))
            stop(Windows(), data["pair"])
            if data.get("keep") and not forget_after_restart(data["keep"]):
                result["notes"].append("not_kept")
            memory.unlink()
        elif action == "restart":
            cable, = details
            if not re.fullmatch(GUID, cable) or not any(a["guid"] == cable for a in cables(adapters())):
                raise TVError("lan_missing")
            if powershell("$n=@(Get-NetAdapter -Physical | Where-Object { ([string]$_.InterfaceGuid).Trim('{}') -eq $env:CABLE }); if($n.Count -ne 1){exit 1}; "
                          "Restart-NetAdapter -InputObject $n[0] -Confirm:$false -ErrorAction Stop", 60, CABLE=cable).returncode:
                raise TVError("lan_failed")
    except Cancelled:
        result = {"ok": False, "key": "cancelled"}
    except TVError as exc:
        result = {"ok": False, "key": exc.key, "detail": exc.detail}
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "key": "share_failed", "detail": f"{type(exc).__name__}: {exc}"}
    (folder / ANSWER).write_text(json.dumps(result), encoding="utf-8")


def ask_windows(action, *details, stopped=never):
    """Starts the administrator copy (Windows shows its own question first) and waits for the answer. Returns its notes."""
    folder = data_folder()
    answer, halt = folder / ANSWER, folder / STOP
    answer.unlink(missing_ok=True)
    halt.unlink(missing_ok=True)
    pythoncom.CoInitialize()
    program = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve().parents[1] / "main.py")]
    try:
        started = shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_NOCLOSEPROCESS, lpVerb="runas", lpFile=program[0],
                                       lpParameters=subprocess.list2cmdline([*program[1:], "--share", action, str(folder), *details]), nShow=0)
    except pywintypes.error as exc:
        raise TVError("share_declined", exc) from exc
    end = time.monotonic() + 300
    while win32event.WaitForSingleObject(started["hProcess"], 300) != win32event.WAIT_OBJECT_0:
        if stopped():
            halt.touch()  # it stops between two changes and puts everything back
        if time.monotonic() > end:
            raise TVError("share_failed", "no answer in time")
    halt.unlink(missing_ok=True)
    try:
        result = json.loads(answer.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TVError("share_failed", f"exit {win32process.GetExitCodeProcess(started['hProcess'])}") from exc
    if not result["ok"]:
        if result["key"] == "cancelled":
            raise Cancelled()
        raise TVError(result["key"], result.get("detail", ""))
    return result["notes"]


# ---------------------------------------------------------------- looking, without any permission
def shared():
    return (data_folder() / MEMORY).exists()


def look():
    """{'cable', 'sharing', 'gives', 'route', 'address'}: a read-only look. None means it could not be told."""
    try:
        found = adapters()
    except TVError:
        return {"cable": None, "sharing": None, "gives": None, "route": None, "address": ""}
    state = {"cable": bool(cables(found)), "sharing": False, "gives": None, "address": "", "route": sorted((a["guid"], a["internet"], a["address"]) for a in found)}
    if shared():
        try:
            tunnel, cable = json.loads((data_folder() / MEMORY).read_text(encoding="utf-8"))["pair"]
        except (OSError, ValueError, KeyError):
            return {**state, "sharing": None}
        up = {a["guid"]: a for a in found}
        state["sharing"] = tunnel in up and cable in up
        if state["sharing"]:
            state["address"] = up[cable]["address"]
            state["gives"] = gives_addresses(lambda: state["address"], tries=3)
    return state


def devices(address, seconds=20, stopped=never):
    """Addresses that answer on the cable. Information only: silence is never a reason to change something."""
    try:
        own = ipaddress.ip_interface(address)
    except ValueError:
        return None
    end = time.monotonic() + seconds
    while True:
        if stopped():
            raise Cancelled()
        if own.network.prefixlen >= 24:
            wake(own.network)
        found = [ip for ip in neighbours([own.network]) if ip != str(own.ip)]
        if found or time.monotonic() > end:
            return found
        time.sleep(2)
