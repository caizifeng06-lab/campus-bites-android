"""Linux-only isolated control-plane regression. Never contacts systemd or the live database."""
import io
import os
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

class TestRelease(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().with_name("campus-api")
        cwd = Path.cwd()
        self.addCleanup(os.chdir, cwd)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(os.umask, os.umask(0o077))
        api = runpy.run_path(str(source))
        self.g = api["switch"].__globals__
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for name in ("root", "data", "vault", "conf"):
            path = self.home/name
            path.mkdir()
            self.g[name] = path
        self.db = self.g["data"]/"sync.sqlite3"
        self.db.write_bytes(b"latest writes")
        self.controls = []
        self.g.update(control=lambda *args:self.controls.append(args), sandbox=self.migration,
                      probe=lambda:None, snapshot=self.snapshot, log=lambda event:None)
        self.one = self.g["root"]/"one"
        self.two = self.g["root"]/"two"
        self.one.mkdir()
        self.two.mkdir()
        self.g["link"]("current", self.one)
        self.g["write"](self.g["root"]/"approved", "two")

    def snapshot(self, tmp, save=False):
        folder = tmp/("snapshot" if save else "trial")
        folder.mkdir()
        shutil.copyfile(self.db, folder/self.db.name)
        return folder

    def migration(self, action, job, release):
        if action == "migrate":
            (job/self.db.name).write_bytes(b"after migration")

    def test_failed_probe_restores_old_program_and_database(self):
        def fail():
            raise ValueError("bootstrap")
        self.g["probe"] = fail
        with self.assertRaises(ValueError):
            self.g["switch"](self.home,self.two,"deploy")
        self.assertEqual(self.db.read_bytes(),b"latest writes")
        self.assertEqual(self.g["current"](), self.one)
        self.assertFalse((self.g["conf"]/"updating").exists())

    def test_rollback_preserves_new_writes(self):
        self.g["switch"](self.home,self.two,"deploy")
        self.assertEqual(self.db.read_bytes(),b"after migration")
        self.db.write_bytes(b"user activity after release")
        sub = self.home/"second"
        sub.mkdir()
        self.g["switch"](sub,self.g["current"]("previous"),"rollback")
        self.assertEqual(self.db.read_bytes(),b"user activity after release")
        self.assertEqual(self.g["current"](), self.one)

    def test_unchecked_release_cannot_freeze(self):
        self.g["write"](self.g["root"]/"approved", "another")
        with self.assertRaises(ValueError):
            self.g["switch"](self.home,self.two,"deploy")
        self.assertFalse(self.controls)

    def test_no_previous_release_cannot_freeze(self):
        with self.assertRaises(ValueError):
            self.g["switch"](self.home,None,"rollback")
        self.assertFalse(self.controls)

    def test_reject_invalid_ai_config_without_writing(self):
        self.g["action"] = "ai-config"
        cfg = self.g["conf"]/"assistant.json"
        cfg.write_text("{}")
        key = self.g["conf"]/"assistant.key"
        key.touch()
        for value in (b'{"enabled":true,"timeout":5,"limit":1}',
                      b'{"enabled":false,"timeout":21,"limit":1}',
                      b'{"enabled":false,"timeout":5,"limit":-1}'):
            with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(value))), self.assertRaises(ValueError):
                self.g["ai"]()
            self.assertEqual(cfg.read_text(),"{}")

if __name__ == "__main__":
    unittest.main()
