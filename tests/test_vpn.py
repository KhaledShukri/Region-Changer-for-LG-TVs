"""The VPN step, without Windscribe and without touching this computer's connections."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import sharing, vpn  # noqa: E402
from app.sharing import OFF, SOURCE, TARGET  # noqa: E402
from app.tv import Cancelled, TVError  # noqa: E402

STATUS = """Login:       Logged in
Connection:  Connected to Toronto
Protocol:    WireGuard:443
IP:          203.0.113.5 (VPN)
Firewall:    On"""
PLACES = """Best Location - Comfort Zone
Canada East - Toronto - The 6
Germany - Frankfurt - Castle (10 Gbps)
India - Mumbai - Mahim (Pro)
France - Paris - Seine (Disabled)"""


def adapter(name, about="", cable=False, internet=False, real=True):
    return {"name": name, "about": about, "guid": name.lower(), "real": real, "cable": cable, "internet": internet, "address": "192.168.137.1/24" if cable else ""}


WIFI, CABLE, TUNNEL = adapter("Wi-Fi", internet=True), adapter("Ethernet", cable=True), adapter("Windscribe", "Windscribe Wireguard", real=False)


class FakeWindows:
    """Connections and their sharing roles. It can refuse, or complain about a change that worked, as Windows does."""

    def __init__(self, roles, refuse=(), complain=False, addresses=(True,), unplug=()):
        self.gone, self.unplug = set(), unplug
        self.now, self.refuse, self.complain, self.addresses, self.changes, self.restarts = dict(roles), refuse, complain, list(addresses), [], 0

    def roles(self):
        return dict(self.now)

    def set(self, guid, role):
        self.changes.append((guid, role))
        if (guid, role) in self.refuse:
            raise RuntimeError("(-2147024891, 'Access is denied')")
        self.now[guid] = role
        if self.complain:
            raise RuntimeError("0x80040201")

    def live(self, *guids):
        return not self.gone & set(guids)

    def gives_addresses(self, _cable, _tries=8):
        self.gone = set(self.unplug)
        return self.addresses.pop(0) if len(self.addresses) > 1 else self.addresses[0]

    def restart_service(self):
        self.restarts += 1
        return ""


START = {"wi-fi": OFF, "ethernet": OFF, "windscribe": OFF}


def calm(_seconds):
    pass


class Reading(unittest.TestCase):
    def test_status(self):
        self.assertEqual(vpn.read_status(STATUS), {"login": True, "connected": True, "place": "Toronto"})
        self.assertEqual(vpn.read_status("Login:  Logged out"), {"login": False, "connected": None, "place": None})
        for text in ("Connecting to Toronto", "Disconnecting", "Disconnected", "Error: no network"):
            self.assertIsNone(vpn.read_status(f"Login: Logged in\nConnection:  {text}")["place"], text)
        self.assertIsNone(vpn.read_status("Something new")["login"])  # not knowing is not the same as signed out
        self.assertIs(vpn.read_status("Connection: Disconnected")["connected"], False)
        self.assertEqual(vpn.read_status("Login: Logged in\nConnection: Connected to New York (checking the connection)")["place"], "New York")

    def test_places_free_first(self):
        self.assertEqual(vpn.read_places(PLACES), [("Canada East - Toronto", "Toronto"), ("Germany - Frankfurt", "Frankfurt"), ("India - Mumbai (Pro)", "Mumbai")])

    def test_connect_tells_what_is_wrong(self):
        for answers, expected in (([("Error", 1), ("Login: Logged out", 0)], "vpn_login"), ([("Error", 1), ("Login: Logged in\nConnection: Disconnected", 0)], "vpn_failed")):
            app = vpn.Windscribe()
            app.cli = lambda: Path("windscribe-cli.exe")
            app.run = mock.Mock(side_effect=answers)
            with self.assertRaises(TVError) as caught:
                app.connect("Toronto")
            self.assertEqual(caught.exception.key, expected)


    def test_a_failed_status_is_not_signed_out(self):
        app = vpn.Windscribe()
        app.cli, app.run = lambda: Path("windscribe-cli.exe"), lambda *a: ("Error", 1)
        with self.assertRaises(TVError) as caught:
            app.state()
        self.assertEqual(caught.exception.key, "vpn_unverified")

    def test_a_stuck_command_ends(self):
        app = vpn.Windscribe()
        app.cli = lambda: Path(sys.executable)
        for stopped, expected in ((lambda: True, Cancelled), (lambda: False, TVError)):
            with self.assertRaises(expected):
                app.run("-c", "import time; time.sleep(60)", timeout=1, stopped=stopped)
        self.assertFalse(app.turn.locked())

    def test_country_by_majority(self):
        def broken():
            raise vpn.requests.ConnectionError
        for services, expected in (([lambda: "CA", lambda: "US", lambda: "CA"], "CA"), ([broken, lambda: "DE", lambda: "<html>"], "DE"), ([broken] * 3, "")):
            with mock.patch.object(vpn, "SERVICES", services):
                self.assertEqual(next(iter(vpn.countries()), ""), expected)

    def test_waits_until_the_country_has_settled(self):
        for answers, expected in (([["KW"], ["RU", "EE"], ["RU"]], ["RU"]), ([["CA"], ["CA"]], ["CA"]), ([[]] * 5, []), ([["KW"], ["RU"], ["KW"], ["RU"], ["KW"]], [])):
            with mock.patch.object(vpn, "countries", side_effect=answers):
                self.assertEqual(vpn.settled(sleep=calm), expected)

    def test_a_service_that_puts_russia_in_estonia(self):
        def broken():
            raise vpn.requests.ConnectionError
        ru, ee = lambda: "RU", lambda: "EE"
        for services, expected in (([ru, ru, ee], ["RU", "RU", "EE"]), ([broken, ru, ee], ["RU", "EE"]), ([broken, broken, ee], ["EE"])):
            with mock.patch.object(vpn, "SERVICES", services):
                self.assertEqual(vpn.countries(), expected)
                self.assertTrue(vpn.same_country(["RU", "EE"]))
                self.assertFalse(vpn.same_country(["KW"]))
        with mock.patch.object(vpn, "SERVICES", [broken]):
            self.assertFalse(vpn.same_country(["RU"]))


class Download(unittest.TestCase):
    def fetch(self, digest=None, company="Windscribe Limited", address="https://github.com/Windscribe/Desktop-App/releases/download/v1/Windscribe_2.1.0_amd64.exe"):
        body = b"installer"
        asset = {"name": "Windscribe_2.1.0_amd64.exe", "size": len(body), "digest": "sha256:" + (digest or hashlib.sha256(body).hexdigest()), "browser_download_url": address}
        release = mock.Mock(json=lambda: {"assets": [{"name": "Windscribe_2.1.0_arm64.exe"}, asset]})
        file = mock.MagicMock(iter_content=lambda _size: [body])
        file.__enter__.return_value = file
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(vpn.requests, "get", side_effect=[release, file]), mock.patch.object(vpn, "signer", return_value=company):
            try:
                return vpn.Windscribe().download(folder).name
            finally:
                self.left = [p.name for p in Path(folder).iterdir()]

    def test_original_file(self):
        self.assertEqual(self.fetch(), "Windscribe_2.1.0_amd64.exe")

    def test_wrong_files_are_deleted(self):
        for wrong in ({"digest": "0" * 64}, {"company": ""}, {"company": "Someone Else"}):
            with self.assertRaises(TVError) as caught:
                self.fetch(**wrong)
            self.assertEqual((caught.exception.key, self.left), ("vpn_signature", []))

    def test_other_address_is_refused(self):
        with self.assertRaises(TVError) as caught:
            self.fetch(address="https://example.com/Windscribe_2.1.0_amd64.exe")
        self.assertEqual((caught.exception.key, self.left), ("vpn_download", []))


class Sharing(unittest.TestCase):
    def problem(self, call, *arguments):
        with self.assertRaises(TVError) as caught:
            call(*arguments)
        return caught.exception.key

    def test_choice_of_connections(self):
        self.assertEqual(sharing.choose([WIFI, CABLE, TUNNEL]), (TUNNEL, CABLE))
        self.assertEqual(self.problem(sharing.choose, [WIFI, CABLE]), "share_no_vpn")
        self.assertEqual(self.problem(sharing.choose, [WIFI, TUNNEL]), "share_no_cable")
        self.assertEqual(self.problem(sharing.choose, [{**CABLE, "internet": True}, TUNNEL]), "share_cable_busy")
        two = [WIFI, CABLE, adapter("Ethernet 2", cable=True), TUNNEL]
        self.assertEqual(self.problem(sharing.choose, two), "share_many_cables")  # never guessed
        self.assertEqual(sharing.choose(two, ask_cable=lambda names: names[1])[1]["name"], "Ethernet 2")

    def test_on_and_off(self):
        for complain in (False, True):
            windows = FakeWindows(START, complain=complain)
            sharing.share(windows, "windscribe", "ethernet", calm)
            self.assertEqual(windows.now, {"wi-fi": OFF, "ethernet": TARGET, "windscribe": SOURCE})
            self.assertEqual(windows.changes, [("windscribe", SOURCE), ("ethernet", TARGET)])
            sharing.stop(windows, ["windscribe", "ethernet"], calm)
            self.assertEqual(windows.now, START)

    def test_again_changes_nothing(self):
        windows = FakeWindows({"wi-fi": OFF, "ethernet": TARGET, "windscribe": SOURCE})
        sharing.share(windows, "windscribe", "ethernet", calm)
        self.assertEqual(windows.changes, [])

    def test_failure_puts_everything_back(self):
        windows = FakeWindows(START, refuse=[("ethernet", TARGET)])
        self.assertEqual(self.problem(sharing.share, windows, "windscribe", "ethernet", calm), "share_admin")
        self.assertEqual(windows.now, START)

    def test_no_addresses_restarts_the_service_once(self):
        windows = FakeWindows(START, addresses=[False, True])
        self.assertEqual(sharing.share(windows, "windscribe", "ethernet", calm), [])
        self.assertEqual((windows.restarts, windows.now["ethernet"]), (1, TARGET))
        windows = FakeWindows(START, addresses=[False])
        self.assertEqual(self.problem(sharing.share, windows, "windscribe", "ethernet", calm), "share_no_address")
        self.assertEqual((windows.restarts, windows.now), (1, START))
        windows = FakeWindows(START, addresses=[None])  # not knowing changes nothing
        self.assertEqual((sharing.share(windows, "windscribe", "ethernet", calm), windows.restarts), (["addresses_unknown"], 0))

    def test_left_over_sharing_on_the_cable(self):
        class Stuck(FakeWindows):
            def set(self, guid, role):
                if (guid, role) == ("windscribe", SOURCE) and self.now["ethernet"] == TARGET:
                    raise RuntimeError("refused")
                super().set(guid, role)
        windows = Stuck({**START, "ethernet": TARGET})
        self.assertEqual(sharing.share(windows, "windscribe", "ethernet", calm), [])
        self.assertEqual((windows.now["windscribe"], windows.now["ethernet"]), (SOURCE, TARGET))
        windows = Stuck({**START, "ethernet": TARGET}, refuse=[("windscribe", SOURCE)])
        self.assertEqual(self.problem(sharing.share, windows, "windscribe", "ethernet", calm), "share_admin")
        self.assertEqual(windows.now, {**START, "ethernet": TARGET})

    def test_changes_in_the_meantime(self):
        for options, more in (({"unplug": ["ethernet"]}, {}), ({}, {"same_country": lambda: False})):
            windows = FakeWindows(START, **options)
            with self.assertRaises(TVError) as caught:
                sharing.share(windows, "windscribe", "ethernet", calm, **more)
            self.assertEqual((caught.exception.key, windows.now), ("share_changed", START))

    def test_cancel_puts_everything_back(self):
        windows = FakeWindows(START)
        with self.assertRaises(Cancelled):
            sharing.share(windows, "windscribe", "ethernet", calm, stopped=lambda: windows.now["windscribe"] == SOURCE)
        self.assertEqual(windows.now, START)

    def test_an_undo_that_fails_is_said(self):
        windows = FakeWindows(START, refuse=[("ethernet", TARGET), ("windscribe", OFF)])
        self.assertEqual(self.problem(sharing.share, windows, "windscribe", "ethernet", calm), "share_undo")

    def test_addresses_need_the_right_listener(self):
        answer = lambda address: mock.Mock(returncode=0, stdout=f"  UDP    {address}:67    *:*    4\n")
        find = lambda: "192.168.137.1/24"
        for listener, expected in (("192.168.137.1", True), ("0.0.0.0", True), ("10.0.0.1", False)):
            with mock.patch.object(sharing.subprocess, "run", return_value=answer(listener)):
                self.assertIs(sharing.gives_addresses(find, calm, 2), expected)
        self.assertIsNone(sharing.gives_addresses(lambda: "", calm))

    def test_the_setting_for_restarts_goes_back(self):
        value, mode = [None], [3]
        def keep(new):  # noqa: E306
            old, value[0] = value[0], new
            return old
        with mock.patch.object(sharing, "_set_keep", keep), mock.patch.object(sharing, "_start_mode", lambda: mode[0]), mock.patch.object(sharing, "_set_mode", lambda m: mode.__setitem__(0, m)):
            old = sharing.keep_after_restart()
            self.assertEqual((old, value, mode), ({"value": None, "mode": 3}, [1], [2]))
            self.assertTrue(sharing.forget_after_restart(old))
            self.assertEqual((value, mode), ([None], [3]))
            with mock.patch.object(sharing, "_set_mode", side_effect=OSError):
                self.assertIsNone(sharing.keep_after_restart())
            self.assertEqual(value, [None])

    def test_sharing_of_others_is_left_alone(self):
        for roles in ({**START, "wi-fi": SOURCE}, {**START, "windscribe": TARGET}):
            windows = FakeWindows(roles)
            self.assertEqual(self.problem(sharing.share, windows, "windscribe", "ethernet", calm), "share_other")
            self.assertEqual(windows.changes, [])


if __name__ == "__main__":
    unittest.main()
