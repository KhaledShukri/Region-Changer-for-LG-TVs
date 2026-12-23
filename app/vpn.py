"""The optional VPN step: get Windscribe from its makers, connect, and see its state.

Windscribe is a separate company and program. Nothing of it is stored here, and this tool never asks for its user name or password:
the person signs in inside Windscribe itself.
"""
import hashlib
import os
import re
import subprocess
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

from .tv import HIDDEN, Cancelled, TVError, never, powershell

RELEASE = "https://api.github.com/repos/Windscribe/Desktop-App/releases/latest"  # the makers' own releases
START = {"Best location": "best", **{place: place for place in ("United States", "Canada", "United Kingdom", "Germany", "France", "Netherlands", "Hong Kong")}}  # shown until Windscribe gives its own list


def signer(path):
    """The company that signed a file, or '' when the signature is missing or broken."""
    result = powershell("$s=Get-AuthenticodeSignature -LiteralPath $env:CHECK_FILE; if($s.Status -eq 'Valid'){$s.SignerCertificate.GetNameInfo('SimpleName',$false)}", 60, CHECK_FILE=str(path))
    return result.stdout.strip() if result.returncode == 0 else ""


class Windscribe:
    def __init__(self, log=lambda text, kind="info": None, stopped=never):
        self.log, self.stopped, self.turn = log, stopped, threading.Lock()  # Windscribe takes one command at a time

    def cli(self):
        for variable in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            path = Path(os.environ.get(variable) or r"C:\Program Files") / "Windscribe" / "windscribe-cli.exe"
            if path.is_file():
                return path
        return None

    def run(self, *arguments, timeout=20, stopped=never):
        path = self.cli()
        if not path:
            raise TVError("vpn_missing")
        if arguments[0] != "status":
            self.log("$ windscribe-cli " + " ".join(arguments))
        try:
            with self.turn, subprocess.Popen([str(path), *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, errors="replace", creationflags=HIDDEN) as process:
                end = time.monotonic() + timeout
                while True:
                    try:
                        return process.communicate(timeout=0.5)[0].strip(), process.returncode
                    except subprocess.TimeoutExpired:
                        if stopped() or time.monotonic() > end:
                            process.kill()  # leaving the block waits until it has really ended, before another command may start
                            if stopped():
                                raise Cancelled() from None
                            raise TVError("vpn_unverified" if arguments[0] == "status" else "vpn_failed", "no answer in time") from None
        except OSError as exc:
            raise TVError("vpn_failed", type(exc).__name__) from exc

    def state(self):
        """{'installed', 'login', 'connected', 'place'}. login and connected are None when Windscribe's answer does not say."""
        if not self.cli():
            return {"installed": False, "login": False, "connected": False, "place": None}
        text, status = self.run("status")
        if status != 0:  # an error text is not the same as "signed out"
            raise TVError("vpn_unverified", text[-200:])
        return {"installed": True, **read_status(text)}

    def places(self):
        text, status = self.run("locations", timeout=30)
        return read_places(text) if status == 0 else []

    def connect(self, place):
        text, status = self.run("connect", place, timeout=75, stopped=self.stopped)
        self.log("  " + text[-400:])
        state = self.state()
        if status != 0 or not state["connected"]:
            raise TVError("vpn_login" if state["login"] is False else "vpn_failed", text[-200:])
        return state

    def disconnect(self):
        self.run("disconnect", timeout=40)
        return self.state()

    # ------------------------------------------------------------ the official installer
    def download(self, folder, progress=lambda share: None):
        """Fetches the newest stable installer from Windscribe's own releases. Its published checksum and its signature must both be right."""
        try:
            release = requests.get(RELEASE, timeout=20, headers={"Accept": "application/vnd.github+json"})
            release.raise_for_status()
            wanted = [a for a in release.json()["assets"] if re.fullmatch(r"Windscribe_[\d.]+_amd64\.exe", a["name"])]
            asset, = wanted
            digest = re.fullmatch(r"sha256:([0-9a-f]{64})", asset["digest"])[1]
            address = asset["browser_download_url"]
            if not address.startswith("https://github.com/Windscribe/Desktop-App/releases/download/"):
                raise ValueError("unexpected address")
            self.log(f"Downloading {address}")
            path, seen, done = Path(folder) / asset["name"], hashlib.sha256(), 0
            with requests.get(address, stream=True, timeout=30) as reply, open(path, "wb") as file:
                reply.raise_for_status()
                for block in reply.iter_content(1 << 18):
                    if self.stopped():
                        raise Cancelled()
                    file.write(block)
                    seen.update(block)
                    done += len(block)
                    progress(done / max(1, asset["size"]))
            company = signer(path) if seen.hexdigest() == digest else ""
        except (requests.RequestException, subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as exc:
            raise TVError("vpn_download", exc) from exc
        self.log(f"Signed by: {company or 'not valid'}")
        if company != "Windscribe Limited":
            path.unlink(missing_ok=True)
            raise TVError("vpn_signature")
        return path


def _trace():
    return re.search(r"^loc=([A-Z]{2})$", _get("https://www.cloudflare.com/cdn-cgi/trace").text, re.MULTILINE)[1]


def _get(address):
    reply = requests.get(address, timeout=6)
    reply.raise_for_status()
    return reply


# The first ones win when they disagree equally. ipinfo is last: it puts some Russian servers in Estonia.
SERVICES = [_trace, lambda: _get("https://ipwho.is/").json()["country_code"], lambda: _get("https://api.country.is/").json()["country"],
            lambda: _get("https://ipinfo.io/json").json()["country"]]


def countries(log=lambda text, kind="info": None, tries=1, stopped=never):
    """The country websites see now, as every service answers it: ['RU', 'RU', 'EE']. The most likely one is first.
    Several services are asked at once, because one list alone is sometimes wrong or slow."""
    for attempt in range(tries):
        if stopped():
            raise Cancelled()
        if attempt:
            time.sleep(1)
        answers, pool = {}, ThreadPoolExecutor(len(SERVICES))
        try:
            order = {pool.submit(service): place for place, service in enumerate(SERVICES)}
            for answer in as_completed(order, timeout=8):
                try:
                    code = answer.result()
                except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
                    continue
                if re.fullmatch(r"[A-Z]{2}", str(code)):
                    answers[order[answer]] = code
        except TimeoutError:
            pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        seen = [answers[place] for place in sorted(answers)]
        if len(set(seen)) > 1:
            log(f"The country services do not agree: {', '.join(seen)}", "hint")
        if seen:
            return sorted(seen, key=lambda code: -Counter(seen)[code])  # equal ones stay in the order of SERVICES
    return []


def settled(log=lambda text, kind="info": None, stopped=never, sleep=time.sleep):
    """countries(), once two looks in a row agree. Right after connecting, the first one can still see the way without the VPN."""
    seen = countries(log, 3, stopped)
    for _attempt in range(4):
        sleep(2)
        before, seen = seen, countries(log, 3, stopped)
        if set(before) & set(seen):
            return seen
    return []


def same_country(before, tries=3):
    """Does at least one service still name a country it named before? One that is missing or wrong must not stop the sharing."""
    return any(set(before) & set(countries()) for _attempt in range(tries))


def read_status(text):
    fields = {name.strip().lower(): value.strip() for name, _colon, value in (line.partition(":") for line in text.splitlines()) if value.strip()}
    login = {"logged in": True, "logged out": False, "not logged in": False}.get(fields.get("login", "").lower())
    line = fields.get("connection", "")
    place = re.match(r"Connected to ([^(]+)", line)
    connected = True if re.match(r"Connected\b", line) else False if re.match(r"(Disconnected|Not connected)\b", line, re.I) else None
    return {"login": login, "connected": connected, "place": place[1].strip() if place else None}


def read_places(text):
    """'Region - City - Nickname (Pro)' lines as cities, the free ones first."""
    free, paid = [], []
    for line in text.splitlines():
        marks, parts = re.findall(r"\((Pro|Disabled|\d+ Gbps)\)", line), re.sub(r"\s*\((?:Pro|Disabled|\d+ Gbps)\)", "", line).strip().split(" - ")
        if len(parts) == 3 and "Disabled" not in marks:
            (paid if "Pro" in marks else free).append((f"{parts[0]} - {parts[1]}" + (" (Pro)" if "Pro" in marks else ""), parts[1]))
    return list(dict.fromkeys(free + paid))
