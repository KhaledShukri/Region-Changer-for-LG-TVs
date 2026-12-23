"""Talks to the TV: find it, open its developer SSH, run change_region.sh, keep the original code safe."""
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import paramiko
import requests

from . import regions

KEY_PORT, SSH_PORT, USER = 9991, 9922, "prisoner"
REMOTE = ("/media/developer/temp/change_region.sh", "/tmp/change_region.sh")  # webOS 26 has no writable /tmp, older ones have no first folder
TIMEOUT, GRACE = 10, 10  # GRACE: extra seconds for a command that is still answering
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def data_folder():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    folder = Path(base) / "Region Changer for LG TVs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def resource(filename):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / filename


class TVError(Exception):
    """key: one of the messages in texts.py. detail: the technical reason, for the log."""

    def __init__(self, key, detail=""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, str(detail)


class Cancelled(Exception):
    """The person pressed Cancel."""


def never():
    return False


def powershell(command, timeout=30, **variables):
    """Values go in through the environment, never inside the command text."""
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=HIDDEN, env={**os.environ, **variables})


def bounded(call, abort, seconds=TIMEOUT):
    """Some paramiko requests wait for the TV without any limit of their own. This one gives up, and closes the line."""
    done, result, problem = threading.Event(), [], []

    def work():
        try:
            result.append(call())
        except Exception as exc:  # noqa: BLE001 - handed to the caller below
            problem.append(exc)
        done.set()
    threading.Thread(target=work, daemon=True).start()
    if not done.wait(seconds):
        threading.Thread(target=abort, daemon=True).start()
        raise socket.timeout("no acknowledgement from the TV")
    if problem:
        raise problem[0]
    return result[0]


# ---------------------------------------------------------------- finding the TV
def port_open(ip, port, timeout=0.35):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def has_key_server(ip, timeout=0.35):
    if not port_open(ip, KEY_PORT, timeout):
        return False
    try:
        reply = requests.get(f"http://{ip}:{KEY_PORT}/webos_rsa", timeout=5)
        return reply.status_code == 200 and "PRIVATE KEY" in reply.text
    except requests.RequestException:
        return False


SHARED = "192.168.137."  # the network Windows makes when it shares a connection over a cable


def local_networks():
    """The /24 around every private IPv4 address of this computer, the shared cable first."""
    addresses = []
    try:
        addresses += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 80))  # UDP: nothing is sent, Windows only picks the route
        addresses.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()
    networks = []
    for text in addresses:
        address = ipaddress.ip_address(text)
        network = ipaddress.ip_network(f"{text}/24", strict=False)
        if address.is_private and not address.is_loopback and not address.is_link_local and network not in networks:
            networks.append(network)
    return sorted(networks, key=lambda n: not str(n).startswith(SHARED))


def wake(network):
    """An empty packet to every address of the cable, so Windows learns which ones exist. A sleepy TV misses the first short knock."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        for host in network.hosts():
            try:
                sender.sendto(b"", (str(host), 9))
            except OSError:
                pass
    time.sleep(1)


def neighbours(networks):
    """Addresses Windows has just heard from. Only a hint: each one is still checked."""
    try:
        text = powershell("Get-NetNeighbor -AddressFamily IPv4 -State Reachable -ErrorAction SilentlyContinue | Select-Object -ExpandProperty IPAddress", 10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in text.split():
        try:
            host = ipaddress.IPv4Address(line)
        except ValueError:
            continue
        if any(host in n and host not in (n.network_address, n.broadcast_address, n.network_address + 1) for n in networks):
            found.append(str(host))
    return list(dict.fromkeys(found))


def find_tvs(networks=None, stopped=never, progress=lambda done, total: None, shared=""):
    """(state, addresses). The TV on the shared cable is looked for first. shared: the cable's own address, when it is known.
    'ready': the key server answers. 'choose': something on the cable is unsure, but a TV answers on another network.
    'key_off': only the developer SSH is open. 'dev_off': it looks like an LG TV without Developer Mode. None: nothing."""
    networks = local_networks() if networks is None else networks
    own = shared.partition("/")[0]
    cable = [n for n in networks if str(n).startswith(SHARED) or own and ipaddress.ip_address(own) in n]
    unsure = None

    def scan(hosts, test, show=True):
        found = []
        with ThreadPoolExecutor(64) as pool:
            for start in range(0, len(hosts), 64):
                if stopped():
                    raise Cancelled()
                part = hosts[start:start + 64]
                found += [ip for ip, ok in zip(part, pool.map(test, part)) if ok]
                if show:
                    progress(min(start + 64, len(hosts)), len(hosts))
        return found
    for group in (cable, [n for n in networks if n not in cable]):
        if not group:
            continue
        for network in group if group is cable else []:
            wake(network)
        known = neighbours(group) if any(n.num_addresses > 1 for n in group) else []
        hosts = [str(host) for network in group for host in network.hosts()]
        found = scan(known, lambda ip: has_key_server(ip, 1.5), False) or scan(hosts, has_key_server)
        if found:
            return "choose" if unsure else "ready", found
        if unsure:
            break
        found = scan(hosts, lambda ip: port_open(ip, SSH_PORT))
        if found:
            unsure = ("key_off", found)
        elif group is cable:
            found = scan(list(dict.fromkeys(known + neighbours(group))), lambda ip: port_open(ip, 3000, 1), False)
            unsure = ("dev_off", found) if found else None
    return unsure or (None, [])


# ---------------------------------------------------------------- reading the answers of the script
def _unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate field")
    return fields


def parse_read(text):
    """The code printed by 'change_region.sh read', or None."""
    values = [line.partition(":")[2].strip() for line in text.splitlines() if line.strip().startswith("Current area option:")]
    return int(values[0]) if len(values) == 1 and re.fullmatch(r"\d{1,5}", values[0]) and int(values[0]) <= 0xFFFF else None


def _whole(token):
    """Some versions print 4971.0. That is accepted; 4971.4 is not."""
    return int(token.partition(".")[0]) if re.fullmatch(r"\d{1,5}\.0+", token) else None


def _json(text):
    return json.loads(text, object_pairs_hook=_unique, parse_float=_whole)


def _number(value):
    return int(value) if re.fullmatch(r"\d{1,5}", str(value), re.ASCII) and int(value) <= 0xFFFF else None


def parse_verify(text):
    """The stored code in the output of 'change_region.sh verify', or None."""
    try:
        line, = [row.strip() for row in text.splitlines() if row.strip().startswith("NVRAM:")]
        data = _json(line.partition(":")[2])
        group, = data["dbgroups"]
        if data["returnValue"] is not True or group.get("dbid", "factory") != "factory":
            return None
        return _number(group["items"]["contiArea2All"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def judge(text, code):
    """How complete a change is, once the stored code is right.
    'done': every service agrees. 'restart': only values the TV renews when it starts are still old. 'partial': anything else."""
    wanted = regions.expected(code)
    waiting, old = {"factorymanager", *wanted}, False
    if parse_verify(text) != code:
        return "partial"
    for line in text.splitlines():
        label, _colon, raw = line.strip().partition(":")
        if label != "factorymanager" and label not in wanted:
            continue
        try:
            reply = _json(raw)
            waiting.remove(label)  # the same service twice: not clear, so not accepted
            if reply["returnValue"] is not True:
                if label == "factorymanager" or "denied" not in str(reply.get("errorText", "")).lower():
                    return "partial"
                old = True
            elif label == "factorymanager":
                if "factoryOpt" in reply and "contiArea2All" in reply:
                    return "partial"
                value = _number(reply.get("factoryOpt", reply)["contiArea2All"])
                if value is None:
                    return "partial"
                old = old or value != code
            else:
                field, values = wanted[label]
                if any(str(reply[field][name]) != str(value) for name, value in values.items()):
                    return "partial"
        except (ValueError, KeyError, TypeError, AttributeError):
            return "partial"
    return "partial" if waiting else "restart" if old else "done"


# ---------------------------------------------------------------- the original code of every TV
def network_card(ip):
    """A fingerprint of the TV's network card, or ''. A factory reset can give the TV a new key, but its network card stays the same."""
    try:
        text = subprocess.run(["arp", "-a", ip], capture_output=True, text=True, errors="replace", timeout=10, creationflags=HIDDEN).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    found = {card.lower() for card in re.findall(rf"^\s*{re.escape(ip)}\s+((?:[0-9a-f]{{2}}-){{5}}[0-9a-f]{{2}})\b", text, re.IGNORECASE | re.MULTILINE)}
    found -= {"00-00-00-00-00-00", "ff-ff-ff-ff-ff-ff"}
    return "card-" + hashlib.sha256(found.pop().encode()).hexdigest()[:16] if len(found) == 1 else ""


class Backups:
    """The first code ever read from a TV is its original. It is written once and never replaced."""

    def __init__(self, path=None):
        self.path = Path(path) if path else data_folder() / "original-codes.json"

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise TVError("backup", exc) from exc  # never start again on top of a file that cannot be read

    @staticmethod
    def find(data, key, card):
        """The name of this TV in the file. The network card decides; the key only when the card is not known."""
        if card:
            return card
        same = [name for name, entry in data.items() if entry.get("key") == key]
        return same[0] if key not in data and len(same) == 1 else key

    def keep(self, key, code, ip, card=""):
        """The saved entry of this TV, with its name in the file as 'id'."""
        data = self.load()
        name = self.find(data, key, card)
        if name not in data:
            old = data.pop(key, None) if card else None  # saved without the card, for example by version 1.0.2
            data[name] = {**(old or {"code": code, "ip": ip, "saved": time.strftime("%Y-%m-%d %H:%M")}), "key": key}
            spare = self.path.with_suffix(".tmp")
            try:
                spare.write_text(json.dumps(data, indent=1), encoding="utf-8")
                os.replace(spare, self.path)
            except OSError as exc:
                raise TVError("backup", exc) from exc
        return {**data[name], "id": name}


# ---------------------------------------------------------------- one TV
class TV:
    keys = {}  # (address, passphrase) -> key, in memory and only until the program closes. After a restart the TV's key server is off.

    def __init__(self, ip, passphrase, log=lambda text, kind="info": None, stopped=never):
        self.ip, self.passphrase, self.log, self.stopped = ip.strip(), passphrase.strip(), log, stopped
        self.ssh = self.id = self.identity = self.remote = self.key = self.card = None

    def _check_stop(self):
        if self.stopped():
            raise Cancelled()

    def _fetch_key(self):
        url = f"http://{self.ip}:{KEY_PORT}/webos_rsa"
        self.log(f"Getting the developer key: {url}")
        try:
            reply = requests.get(url, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise TVError("no_key_server", exc) from exc
        if reply.status_code != 200 or "PRIVATE KEY" not in reply.text:
            raise TVError("no_key_server", f"HTTP {reply.status_code}")
        for word in dict.fromkeys((self.passphrase, self.passphrase.upper())):  # the TV shows capitals; small letters are a common slip
            try:
                return paramiko.RSAKey.from_private_key(io.StringIO(reply.text), password=word or None)  # memory only, never on disk
            except (paramiko.SSHException, ValueError):
                continue
        raise TVError("bad_passphrase")

    def _open(self, disabled):
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(self.ip, SSH_PORT, USER, pkey=self.key, timeout=TIMEOUT, banner_timeout=TIMEOUT, auth_timeout=TIMEOUT,
                           channel_timeout=TIMEOUT, look_for_keys=False, allow_agent=False, disabled_algorithms={"pubkeys": disabled})
        except Exception:
            client.close()
            raise
        return client

    def connect(self, copy=True):
        """Signs in, checks that it is still the same TV, and copies the script (copy=False: the copy that is already there is used)."""
        for attempt in range(2):
            self._check_stop()
            try:
                return self._connect(copy)
            except TVError as exc:
                if exc.key not in ("ssh_closed", "no_key_server") or attempt:
                    raise
                self.log(f"{exc}. Trying once more", "fix")
                time.sleep(2)

    def _connect(self, copy):
        self.close()
        pair = (self.ip, self.passphrase)
        kept = self.keys.get(pair)
        self.key = kept or self._fetch_key()
        self.log(f"Connecting to {self.ip}:{SSH_PORT}")
        try:
            try:
                self.ssh = self._open([])
            except paramiko.AuthenticationException:  # old TVs only know ssh-rsa
                self.log("Trying the older ssh-rsa signature", "fix")
                self.ssh = self._open(["rsa-sha2-512", "rsa-sha2-256"])
        except paramiko.AuthenticationException as exc:
            if self.keys.pop(pair, None):  # the TV made a new key since
                return self._connect(copy)
            raise TVError("ssh_refused", exc) from exc
        except (paramiko.SSHException, OSError, EOFError) as exc:
            raise TVError("ssh_closed", exc) from exc
        server = self.ssh.get_transport().get_remote_server_key().asbytes()
        identity = (server, self.key.asbytes())
        if self.identity and identity != self.identity:  # another TV took this address in the meantime
            self.close()
            raise TVError("other_tv")
        self.identity, self.id = identity, self.id or hashlib.sha256(server).hexdigest()[:16]  # the window may have given it a better name
        self.keys[pair] = self.key
        if self.card is None:
            self.card = network_card(self.ip)
        self.ssh.get_transport().set_keepalive(15)
        if copy or not self.remote:
            self._upload()

    def _upload(self):
        source, last = resource("change_region.sh").read_bytes().replace(b"\r\n", b"\n"), None
        try:
            sftp = bounded(self.ssh.open_sftp, self.ssh.close)
            sftp.get_channel().settimeout(TIMEOUT)
            for path in REMOTE:
                try:
                    sftp.putfo(io.BytesIO(source), path)
                    self.remote = path
                    self.log(f"Script copied to {path}")
                    sftp.close()
                    return
                except OSError as exc:
                    last = exc
            sftp.close()
        except (paramiko.SSHException, OSError, EOFError) as exc:
            last = exc
        if not self.alive():
            raise TVError("ssh_closed", last)
        raise TVError("upload", last)

    def alive(self):
        transport = self.ssh.get_transport() if self.ssh else None
        return bool(transport and transport.is_active() and transport.is_authenticated())

    def answers(self):
        """The line can look alive after a TV was unplugged, so its door is knocked on too."""
        return self.alive() and (port_open(self.ip, SSH_PORT, 2) or port_open(self.ip, SSH_PORT, 3)) and self.alive()

    def run(self, argument, seconds=25, command=None):
        """(output, exit status). Status None: the line dropped, so nobody knows whether the command ran."""
        self.log(f"$ change_region.sh {argument}")
        reading = argument in ("read", "verify", "country")  # these may be cut by Cancel; a change or a restart may not
        try:
            channel = self.ssh.get_transport().open_session(timeout=TIMEOUT)
        except (paramiko.SSHException, OSError, EOFError, AttributeError) as exc:
            raise TVError("ssh_closed", exc) from exc
        output, start = b"", time.monotonic()
        last = start
        try:
            channel.settimeout(0.5)
            channel.set_combine_stderr(True)
            self._check_stop()  # the last moment at which nothing has been sent
            bounded(lambda: channel.exec_command(command or f"sh {self.remote} {argument}"), channel.close)
            while (now := time.monotonic()) < start + seconds + (GRACE if now - last < GRACE and last > start else 0):
                if reading:
                    self._check_stop()
                try:
                    block = channel.recv(4096)
                except socket.timeout:
                    if self.alive():
                        continue
                    break
                if not block:
                    break
                output, last = output + block, time.monotonic()
            text = output.decode("utf-8", "replace")
            for line in filter(None, map(str.strip, text.splitlines())):
                self.log("  " + line[:600])
            finished = channel.status_event.wait(3)
            status = channel.recv_exit_status() if finished else -1
            return text, None if status == -1 else status
        except (paramiko.SSHException, OSError, EOFError) as exc:
            self.log(f"The line dropped: {exc}", "warning")
            return output.decode("utf-8", "replace"), None
        finally:
            threading.Thread(target=channel.close, daemon=True).start()

    def _look(self, argument, seconds, copy=True):
        """A harmless question may be asked again when the line dropped."""
        for attempt in range(2):
            if not self.alive():
                self.connect(copy)
            text, status = self.run(argument, seconds)
            if status is not None:
                break
        return text, status

    def read(self):
        text, status = self._look("read", 12)
        code = parse_read(text)
        if status != 0 or code is None:
            raise TVError("read", f"status {status}")
        return code

    def write(self, code):
        """Sends the new code once, then reads it back. Returns (result, stored code).
        'done', 'restart' and 'partial' as in judge(). 'refused': the TV said no. 'same': another code is stored.
        'unread': accepted, but not read back. 'unclear': no answer to the change, so nothing is claimed about it."""
        if not self.alive():
            self.connect()  # same TV only, checked by its keys; nothing has been sent yet
        code = int(code)
        text, status = self.run(str(code), 35)
        refused = status == 1 and any(line.startswith("[-] Failed:") for line in text.splitlines())
        stored, checks = None, ""
        try:
            for attempt in range(2):  # reading twice is harmless, writing twice is not
                checks, _status = self._look("verify", 15, copy=False)  # the change may still be running from that file
                stored = parse_verify(checks)
                if stored is not None:
                    break
                time.sleep(1.5)
        except TVError as exc:
            self.log(str(exc), "warning")
        except Cancelled:
            self.log("Stopped while checking. This does not undo the change.", "warning")
        self.log(f"Write status {status}, the TV now stores {stored}")
        if refused:  # even when the code was already right before this attempt
            return "refused", stored
        if f"[+] NVRAM contiArea2All set to {code}" not in text.splitlines():  # what is stored may be older than this attempt
            return "unclear", stored
        if stored is None:
            return "unread", None
        return judge(checks, code) if stored == code else "same", stored

    def check(self, code):
        """After a restart: (result, stored code). Two readings that disagree get one more look."""
        first, stored, checks = self.read(), None, ""
        for attempt in range(2):
            checks, _status = self._look("verify", 15)
            stored = parse_verify(checks)
            if stored == code or (stored is not None and stored == first and attempt):
                break
            self.log("The readings are not settled. Looking once more", "fix")
            time.sleep(2)
        if stored is None:
            return "unread", first
        return judge(checks, code) if stored == code else "same", stored

    def country(self):
        """The country websites see for the TV itself, or ''. Runs only after the person agreed: the TV asks ipinfo.io."""
        if not self.alive():
            return ""
        text, status = self.run("country", 12, "curl -q -fsS --max-time 8 https://ipinfo.io/country")
        return text.strip() if status == 0 and re.fullmatch(r"[A-Z]{2}", text.strip()) else ""

    def reboot(self):
        if not self.alive():
            self.connect()
        text, status = self.run("reboot", 12)
        lines = [line.strip() for line in text.splitlines()]
        if any(line.startswith("[-] Reboot failed") for line in lines):
            raise TVError("reboot_refused", text.strip()[-200:])
        if "[+] Reboot accepted." not in lines:
            raise TVError("reboot_unclear", f"status {status}")
        self.close()

    def close(self):
        if self.ssh:
            threading.Thread(target=self.ssh.close, daemon=True).start()
        self.ssh = None
