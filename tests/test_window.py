"""What the window says and remembers, without opening it."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import header_art, texts, ui, update  # noqa: E402
from app.tv import TVError  # noqa: E402


class Line(unittest.TestCase):
    def test_reason(self):
        tv = {"ip": "192.168.1.5", "passphrase": "AB12CD"}
        steps = [({}, "looking"), ({"searched": True}, "not_found"), ({"tv": "ready", **tv}, "ready"), ({"tv": "ready", "ip": "192.168.1.5"}, "need_pass"), (tv, "ready"),
                 ({"tv": "key_off", **tv}, "key_off"), ({"connected": True}, None), ({"connected": True, "last": "done"}, "done"),
                 ({"searched": True, "installed": False, "sharing": False}, "not_found"),  # the VPN is off, so nothing is said about it
                 ({"vpn": True, "installed": False}, "vpn_missing"), ({"vpn": True, "installed": True, "login": None, "vpn_connected": False}, "vpn_off"),
                 ({"vpn": True, "connected": True}, None), ({"vpn": True, "installed": True, "sharing": True, "gives": None, "searched": True}, "not_found_cable")]
        for facts, expected in steps:
            self.assertEqual(ui.reason(facts), expected, facts)

    def test_connects_by_itself_after_a_restart(self):
        pair = ("192.168.1.5", "AB12CD")
        for seen, keys, expected in (("ready", {}, 1), ("key_off", {pair: "key"}, 1), ("key_off", {}, 0), ("dev_off", {pair: "key"}, 0)):
            window = mock.Mock(seen=seen, addresses=[pair[0]], failed=None, tried=None, tv=None, busy=None, last="rebooted")
            window.ip.get.return_value, window.passphrase.get.return_value = pair
            with mock.patch.object(ui.TV, "keys", keys):
                ui.App.connect_by_itself(window)
            self.assertEqual(window.on_connect.call_count, expected, (seen, keys))

    def connect(self, failure=None, **state):
        window, seen = mock.Mock(**{"seen": "ready", "addresses": ["192.168.1.5"], "failed": None, "tried": None, "tv": None, "busy": None, "closing": None, "last": None,
                                    "result": None, "pending": {}, "facts": {}, "vpn_on": False, **state}), []
        window.ip.get.return_value, window.passphrase.get.return_value = "192.168.1.5", "AB12CD"
        window.on_connect = lambda: ui.App.on_connect(window)
        window.work = lambda _title, _job, done, failed: seen.append((done, failed))
        ui.App.connect_by_itself(window)
        return window, seen

    def test_a_short_failure_is_tried_again(self):
        for key, times in (("ssh_closed", 2), ("no_key_server", 2), ("bad_passphrase", 1), ("ssh_refused", 1)):
            window, seen = self.connect()
            window.last = key
            seen[0][1](key)
            ui.App.connect_by_itself(window)
            self.assertEqual(len(seen), times, key)

    def test_a_result_stays_with_its_tv(self):
        for of, kept in ((("A", "192.168.1.5"), True), (("B", "192.168.1.5"), False), (("A", "192.168.1.9"), False)):
            window, seen = self.connect(result=("done", 4971), result_of=of)
            seen[0][0]((mock.Mock(id="A"), 22282, {"code": 22282}, None))
            self.assertEqual(bool(window.result), kept, of)

    def test_errors_behind_buttons_and_a_full_console(self):
        window = mock.Mock(lines=[str(n) for n in range(ui.LINES)])
        ui.App.report_callback_exception(window, ValueError, ValueError("behind a button"), None)
        self.assertIn("behind a button", window.log.call_args[0][0])
        ui.App.show_log(window, "00:00:00", "last", "info")
        self.assertEqual((len(window.lines), window.lines[-1]), (ui.LINES, "00:00:00  last"))
        window.console.delete.assert_called_once_with("1.0", "2.0")

    def test_old_downloads_are_removed(self):
        import os
        folder = Path(tempfile.mkdtemp())
        for name, file, days in (("a", update.SETUP, 2), ("b", update.SETUP, 0), ("c", "mine.txt", 2)):
            (folder / (ui.DOWNLOADS + name)).mkdir()
            (folder / (ui.DOWNLOADS + name) / file).write_text("x")
            when = ui.time.time() - days * 86400
            os.utime(folder / (ui.DOWNLOADS + name), (when, when))
        ui.tidy(folder)
        self.assertEqual(sorted(p.name[-1] for p in folder.iterdir()), ["b", "c"])

    def test_log_hides_the_passphrase(self):
        log = ui.Log(Path(tempfile.mkdtemp()))
        log.secret = "AB12CD"
        log.write(log.clean("key ab12cd used"))
        text = next(log.folder.iterdir()).read_text(encoding="utf-8")
        self.assertEqual(text, "key •••••• used\n")

    def test_header(self):
        self.assertEqual(list(header_art.steps(False)), ["tv", "apply"])
        self.assertEqual(header_art.hero(1180, 164, "#EEF2FB", {"tv": True, "cable": False}, True, True).size, (1180, 164))
        for name in header_art.STEPS:
            self.assertIn("step_" + name, texts.TEXTS)


class Update(unittest.TestCase):
    def check(self, tag="v9.0.0", digest="sha256:" + "a" * 64, address="https://github.com/me/tool/releases/download/v9/Region-Changer-for-LG-TVs-Setup.exe"):
        release = {"tag_name": tag, "assets": [{"name": update.SETUP, "digest": digest, "browser_download_url": address}]}
        with mock.patch.object(update, "REPOSITORY", "me/tool"), mock.patch.object(update.requests, "get", return_value=mock.Mock(json=lambda: release)):
            return update.newer()

    def test_newer(self):
        self.assertEqual(self.check()["version"], "9.0.0")
        for wrong in ({"tag": "v1.0.0"}, {"tag": "test"}, {"digest": None}, {"address": "https://example.com/" + update.SETUP}):
            self.assertIsNone(self.check(**wrong), wrong)
        with mock.patch.object(update, "REPOSITORY", ""), mock.patch.object(update.requests, "get") as get:
            self.assertIsNone(update.newer())
            get.assert_not_called()

    def test_fetch(self):
        file = mock.MagicMock(iter_content=lambda _size: [b"setup"])
        file.__enter__.return_value = file
        folder = tempfile.mkdtemp()
        with mock.patch.object(update.requests, "get", return_value=file):
            self.assertEqual(update.fetch({"address": "", "digest": hashlib.sha256(b"setup").hexdigest()}, folder).read_bytes(), b"setup")
            self.assertRaises(TVError, update.fetch, {"address": "", "digest": "0" * 64}, folder)
        self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
