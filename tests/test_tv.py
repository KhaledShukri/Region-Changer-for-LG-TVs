"""The connection, the script and the saved original code, against the pretend TV."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import paramiko

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from app import regions, tv as tvs  # noqa: E402
from fake_tv import BASH, PASSPHRASE, FakeTV  # noqa: E402


@unittest.skipUnless(BASH, "needs bash and node")
class TvTest(unittest.TestCase):
    def start(self, **options):
        fake = FakeTV(**options)
        self.addCleanup(fake.close)
        for name, port in (("KEY_PORT", fake.key_port), ("SSH_PORT", fake.ssh_port)):
            patch = mock.patch.object(tvs, name, port)
            patch.start()
            self.addCleanup(patch.stop)
        self.log, self.stop = [], False
        tvs.TV.keys.clear()
        tv = tvs.TV("127.0.0.1", PASSPHRASE, lambda text, _kind="info": self.log.append(text), lambda: self.stop)
        self.addCleanup(tv.close)
        return fake, tv

    def test_whole_change(self):
        fake, tv = self.start(code=22282)
        tv.connect()
        self.assertEqual(tv.remote, "/media/developer/temp/change_region.sh")
        self.assertEqual(tv.read(), 22282)
        self.assertEqual(tv.write(4971), ("done", 4971))
        self.assertEqual((fake.state["code"], fake.state["settings"]["country"]), (4971, "ZAF"))
        self.assertEqual(fake.state["calls"].count("setData"), 1)
        self.assertEqual(tv.check(4971), ("done", 4971))  # the look after a restart
        self.assertEqual(tv.write(22282), ("done", 22282))  # and back to the original
        self.assertEqual(fake.state["settings"]["country"], "USA")
        tv.reboot()
        self.assertTrue(fake.state["rebooted"])
        self.assertIsNone(tv.ssh)

    def test_older_tv_uses_tmp(self):
        _fake, tv = self.start(old_paths=True)
        tv.connect()
        self.assertEqual(tv.remote, "/tmp/change_region.sh")

    def test_refused_and_ignored(self):
        fake, tv = self.start(mode="refuse")
        tv.connect()
        self.assertEqual(tv.write(4971), ("refused", 22282))
        fake.set(mode="ignore")
        self.assertEqual(tv.write(4971), ("same", 22282))
        self.assertEqual(fake.state["code"], 22282)

    def test_a_dropped_line_is_never_written_twice(self):
        fake, tv = self.start()
        tv.connect()
        tv.id, fake.drop_after_write = "card-1", True
        self.assertEqual(tv.write(4971), ("unclear", 4971))  # the code is there, but nobody heard the answer to the change
        self.assertEqual(tv.id, "card-1")  # still the name the window knows it by
        self.assertEqual(sum("Script copied" in line for line in self.log), 1)  # not again while the change may still run
        self.assertEqual(fake.state["calls"].count("setData"), 1)

    def test_silent_tv(self):
        fake, tv = self.start(mode="silent")
        tv.connect()
        with mock.patch.object(tvs, "GRACE", 0):
            self.assertIn(tv.write(4971)[0], ("unclear", "refused"))
        self.assertEqual(fake.state["calls"].count("setData"), 1)

    def test_cancel(self):
        fake, tv = self.start()
        tv.connect()
        self.stop = True
        for call in (tv.read, lambda: tv.write(4971)):
            self.assertRaises(tvs.Cancelled, call)
        self.assertNotIn("setData", fake.state["calls"])  # cancelled before it was sent
        self.stop, run = False, tv.run

        def cancel_after_the_change(argument, *rest):
            answer = run(argument, *rest)
            self.stop = True
            return answer
        tv.run = cancel_after_the_change
        self.assertEqual(tv.write(4971), ("unread", None))
        self.assertEqual(fake.state["code"], 4971)

    def test_key_is_kept_in_memory(self):
        fake, tv = self.start()
        tv.connect()
        tv.close()
        fake.web.shutdown()
        fake.web.server_close()
        tv.connect()
        self.assertEqual(tv.read(), 22282)

    def test_passphrase(self):
        _fake, tv = self.start()
        tv.passphrase = PASSPHRASE.lower()
        tv.connect()  # small letters are accepted
        tv.passphrase = "WRONG1"
        with self.assertRaises(tvs.TVError) as caught:
            tv.connect()
        self.assertEqual(caught.exception.key, "bad_passphrase")
        self.assertNotIn("WRONG1", "".join(self.log))
        self.assertNotIn(PASSPHRASE, "".join(self.log))

    def test_no_key_server(self):
        fake, tv = self.start()
        fake.web.shutdown()
        fake.web.server_close()
        with self.assertRaises(tvs.TVError) as caught:
            tv.connect()
        self.assertEqual(caught.exception.key, "no_key_server")

    def test_another_tv_on_the_same_address(self):
        fake, tv = self.start()
        tv.connect()
        fake.host_key = paramiko.RSAKey.generate(2048)
        tv.close()
        with self.assertRaises(tvs.TVError) as caught:
            tv.write(4971)
        self.assertEqual(caught.exception.key, "other_tv")
        self.assertEqual(fake.state["code"], 22282)

    def test_find(self):
        import ipaddress
        self.start()
        self.assertEqual(tvs.find_tvs([ipaddress.ip_network("127.0.0.1/32")]), ("ready", ["127.0.0.1"]))

    def test_library_still_speaks_to_older_tvs(self):
        # paramiko 5 removed ssh-rsa; many TVs offer nothing else and answer "no acceptable host key"
        self.assertIn("ssh-rsa", paramiko.Transport._preferred_keys, "install the version in requirements.txt")


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "original-codes.json"

    def test_original_is_written_once(self):
        store = tvs.Backups(self.path)
        self.assertEqual(store.keep("tv1", 22282, "192.168.1.5")["code"], 22282)
        self.assertEqual((store.keep("tv1", 4971, "192.168.1.9")["code"], store.keep("tv1", 1, "")["ip"]), (22282, "192.168.1.5"))
        self.assertEqual(store.keep("tv2", 3640, "192.168.1.9")["code"], 3640)
        self.assertEqual(tvs.Backups(self.path).load()["tv1"]["code"], 22282)

    def test_a_factory_reset_and_twins(self):
        store = tvs.Backups(self.path)
        self.assertEqual(store.keep("key1", 3637, "", "card-a")["id"], "card-a")
        self.assertEqual(store.keep("key2", 4971, "", "card-a")["code"], 3637)  # a new key after a factory reset: still the same TV
        self.assertEqual(store.keep("key1", 22282, "", "card-b")["code"], 22282)  # another TV with the same key keeps its own code
        self.assertEqual(store.keep("key1", 4971, "", "card-a")["code"], 3637)

    def test_without_the_network_card(self):
        store = tvs.Backups(self.path)
        store.keep("key1", 3637, "", "card-a")
        self.assertEqual(store.keep("key1", 4971, "")["code"], 3637)
        store.keep("key1", 22282, "", "card-b")
        self.assertEqual(store.keep("key1", 4971, "")["code"], 4971)  # two TVs fit: nothing is guessed

    def test_a_file_of_an_older_version(self):
        self.path.write_text(json.dumps({"key1": {"code": 3637, "ip": "192.168.1.5", "saved": "2026-12-23 20:00"}}))
        store = tvs.Backups(self.path)
        self.assertEqual(store.keep("key1", 4971, "", "card-a")["code"], 3637)
        self.assertEqual(list(store.load()), ["card-a"])

    def test_network_card(self):
        row = "Interface: 192.168.137.1 --- 0xf\n  192.168.137.5         A4-AE-12-20-5B-AF     dynamic\n  192.168.137.55        a4-ae-12-20-5b-aa     dynamic\n"
        with mock.patch.object(tvs.subprocess, "run", return_value=mock.Mock(stdout=row)):
            card = tvs.network_card("192.168.137.5")
            self.assertRegex(card, r"^card-[0-9a-f]{16}$")
            self.assertNotEqual(card, tvs.network_card("192.168.137.55"))
            self.assertEqual(tvs.network_card("192.168.137.9"), "")

    def test_a_broken_file_stops_everything(self):
        self.path.write_text("{broken")
        with self.assertRaises(tvs.TVError) as caught:
            tvs.Backups(self.path).keep("tv1", 4971, "")
        self.assertEqual(caught.exception.key, "backup")
        self.assertEqual(self.path.read_text(), "{broken")


class ReplyTest(unittest.TestCase):
    def test_read(self):
        self.assertEqual(tvs.parse_read("Current area option: 4971\n  continentIdx: 107"), 4971)
        for bad in ("", "Current area option: 99999", "Current area option: x", "Current area option: 1\nCurrent area option: 2"):
            self.assertIsNone(tvs.parse_read(bad))

    def test_verify(self):
        line = lambda value, ok=True: "NVRAM: " + json.dumps({"returnValue": ok, "dbgroups": [{"items": {"contiArea2All": value}}]})
        self.assertEqual(tvs.parse_verify(line("4971") + "\nconfigd: {}"), 4971)
        for bad in ("", line("4971", False), line("abc"), line("70000"), "NVRAM: {", line("1") + "\n" + line("1"), 'NVRAM: {"returnValue":true,"returnValue":true}'):
            self.assertIsNone(tvs.parse_verify(bad))
        self.assertEqual(tvs.parse_verify(line(1).replace(": 1}", ": 4971.0}")), 4971)
        self.assertIsNone(tvs.parse_verify(line(1).replace(": 1}", ": 4971.4}")))

    def test_judge(self):
        wanted = regions.expected(4971)
        def text(factory={"returnValue": True, "contiArea2All": 4971}, settings=None, drop=""):  # noqa: E306
            rows = {"NVRAM": {"returnValue": True, "dbgroups": [{"dbid": "factory", "items": {"contiArea2All": "4971"}}]}, "factorymanager": factory,
                    **{label: {"returnValue": True, field: values} for label, (field, values) in wanted.items()}}
            if settings:
                rows["settings"] = settings
            return "\n".join(f"{label}: {json.dumps(row)}" for label, row in rows.items() if label != drop)
        self.assertEqual(tvs.judge(text(), 4971), "done")
        self.assertEqual(tvs.judge(text({"returnValue": True, "contiArea2All": 22282}), 4971), "restart")
        self.assertEqual(tvs.judge(text(settings={"returnValue": False, "errorText": "Access denied"}), 4971), "restart")
        for bad in (text(drop="configd"), text(settings={"returnValue": True, "settings": {"country": "USA"}}), text() + "\n" + text().splitlines()[-1], text({"returnValue": False})):
            self.assertEqual(tvs.judge(bad, 4971), "partial")
        self.assertEqual(tvs.judge(text(), 22282), "partial")


if __name__ == "__main__":
    unittest.main()
