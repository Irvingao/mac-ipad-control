"""Exercise actual installs and rollback using only a throw-away fake home."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import install as ins


class InstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.base = home / "Local iPad Control"
        self.codex = home / "codex"
        self.base.mkdir(mode=0o700)
        self.codex.mkdir(mode=0o700)
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)
        p = patch.multiple(
            ins, BASE=self.base, CODEX=self.codex, APP=home / "iPad Control for Codex.app"
        )
        p.start()
        self.addCleanup(p.stop)

    def test_existing_config_comments_preserved(self):
        before = b"# preamble\n[foo]\nenabled = true\n"
        new = ins.codex_config(before)
        self.assertTrue(new.startswith(before))
        self.assertEqual(new.count(b"[mcp_servers."), 2)
        self.assertEqual(ins.codex_config(new), new)
        self.assertEqual(ins.codex_config(None), ins.codex_config(b""))

    def test_legacy_opt_in(self):
        old = '[mcp_servers.ipad_wechat]\ncommand = "/usr/bin/python3"\nargs = ' + json.dumps(
            ["-I", "-B", str(ins.ch.LEGACY / "ipad_wechat.py")], ensure_ascii=False
        )
        data = ins.codex_config(old.encode())
        self.assertIn(old.encode(), data)
        updated = ins.codex_config(data, True)
        self.assertIn(b"--wechat-only", updated)
        self.assertEqual(updated, ins.codex_config(updated, True))
        self.assertRaises(ins.Stop, ins.codex_config, b"", True)
        self.assertRaises(
            ins.Stop, ins.codex_config, data + b'\n[mcp_servers.ipad_wechat]\ncommand = "x"\n', True
        )

    def test_conflict_does_not_change_config(self):
        good = ins.codex_config(None)
        for bad in (
            good + good,
            good.replace(b"/usr/bin/python3", b"local"),
            b"[mcp_servers.'deviceuse']\n",
            b'foo="""\nabc\n"""',
        ):
            self.assertRaises(ins.Stop, ins.codex_config, bad)

    def test_noncanonical_server_definitions_never_get_a_second_entry(self):
        for bad in (
            b'[mcp_servers]\ndeviceuse = {command="other"}\n',
            b'mcp_servers.ipad_control.command = "other"\n',
            b'mcp_servers = { deviceuse = {command="other"} }\n',
            ins.codex_config(None) + b"  [mcp_servers.'ipad_control']\n",
            ins.codex_config(None).replace(b'args = ["mcp"]', b'  [elsewhere]\nargs = ["mcp"]'),
        ):
            with self.subTest(bad=bad):
                self.assertRaises(ins.Stop, ins.codex_config, bad)

    def test_bootstrap_detects_missing_extra_or_changed_release_files(self):
        from scripts import bootstrap

        package = self.base / "package"
        package.mkdir(mode=0o700)
        files = {"__init__.py": b"", "server.py": b"code", "pixels.dylib": b"demo"}
        key = ins.release_id(files)
        for name, data in files.items():
            (package / name).write_bytes(data)
        bootstrap.verify_release(package, key)
        (package / "other.py").write_bytes(b"dummy")
        self.assertRaises(SystemExit, bootstrap.verify_release, package, key)
        (package / "other.py").unlink()
        (package / "pixels.dylib").write_bytes(b"different")
        self.assertRaises(SystemExit, bootstrap.verify_release, package, key)
        (package / "pixels.dylib").unlink()
        self.assertRaises(SystemExit, bootstrap.verify_release, package, key)

    def test_roundtrip_and_changed_backup(self):
        p = self.codex / "config.toml"
        p.write_bytes(b"# original\n")
        plan = {
            "config": ins.codex_config(p.read_bytes()),
            **ins.skill_files(),
            "release": b"active\n",
        }
        rows = ins.changes(plan)
        self.assertFalse((self.base / "backup").exists())
        snap = ins.commit(rows)
        self.assertEqual(ins.changes(plan), [])
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)
        ins.commit(ins.changes(ins.restore(snap)))
        self.assertEqual(p.read_bytes(), b"# original\n")
        self.assertFalse((self.base / "active-release").exists())
        self.assertFalse(ins.targets()["skill/SKILL.md"].exists())
        self.assertRaises(ins.Stop, ins.restore, snap)

    def test_restore_refuses_overwriting_later_edits(self):
        p = self.codex / "config.toml"
        snap = ins.commit(ins.changes({"config": b"v1"}))
        p.write_bytes(b"later edits")
        self.assertRaises(ins.Stop, ins.restore, snap)
        self.assertEqual(p.read_bytes(), b"later edits")
        self.assertRaises(ins.Stop, ins.restore, "../other")

    def test_partial_install_restores_the_original(self):
        p = self.codex / "config.toml"
        p.write_bytes(b"keep")
        real = ins.atomic

        def fail(path, before, after):
            if path.name == "binding.json":
                raise OSError("synthetic failure")
            return real(path, before, after)

        with patch.object(ins, "atomic", fail):
            self.assertRaises(
                OSError, ins.commit, ins.changes({"config": b"new", "binding": b"demo"})
            )
        self.assertEqual(p.read_bytes(), b"keep")

    def test_refuse_links_and_wrong_locations(self):
        (self.codex / "skills").symlink_to(self.base)
        self.assertRaises(ins.Stop, ins.changes, ins.skill_files())
        self.assertRaises(ins.Stop, ins.safe_parent, self.base / ".." / "other" / "file")
        self.assertRaises(ins.Stop, ins.safe_parent, self.base.parent / "other")
        (self.base / "binding.json").symlink_to(self.base / "missing")
        self.assertRaises(ins.Stop, ins.changes, {"binding": b"new"})

    def test_private_snapshot_must_be_unchanged(self):
        (self.base / "active-release").write_bytes(b"old")
        name = ins.commit(ins.changes({"release": b"new"}))
        (self.base / "backup" / name / "0").write_bytes(b"altered")
        self.assertRaises(ins.Stop, ins.restore, name)
