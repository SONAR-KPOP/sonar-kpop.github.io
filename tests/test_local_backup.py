import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from scripts.local_backup import backup, git, KST

class LocalBackupTests(unittest.TestCase):
    def test_tags_and_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'; repo.mkdir()
            out = Path(tmp) / 'backups'
            git(repo, 'init', '-b', 'main')
            git(repo, 'config', 'user.name', 'Test')
            git(repo, 'config', 'user.email', 'test@example.invalid')
            (repo / 'source.txt').write_text('first')
            git(repo, 'add', 'source.txt'); git(repo, 'commit', '-m', 'first')
            now = datetime(2026, 12, 12, 23, 30, tzinfo=KST)
            backup(repo, out, now=now)
            bundles = list(out.glob('*.bundle')); self.assertEqual(len(bundles), 1)
            original = bundles[0].read_bytes()
            backup(repo, out, now=now)
            self.assertEqual(original, bundles[0].read_bytes())
            clone = Path(tmp) / 'restore'; clone.mkdir()
            git(clone, 'init'); git(clone, 'fetch', str(bundles[0]), 'refs/heads/main:refs/heads/restored')
            self.assertEqual(git(clone, 'rev-parse', 'restored'), git(repo, 'rev-parse', 'HEAD'))
            self.assertEqual(git(clone, 'fsck', '--full'), '')
            (repo / 'source.txt').write_text('second')
            with self.assertRaises(ValueError): backup(repo, out, now=now)
            git(repo, 'add', 'source.txt'); git(repo, 'commit', '-m', 'second')
            backup(repo, out, now=now+timedelta(days=1))
            self.assertEqual(len(list(out.glob('*.bundle'))), 1)
            self.assertEqual(len(git(repo, 'tag', '--list', 'daily/*').splitlines()), 2)
            backup(repo, out, version='v0.1.0', now=now)
            self.assertEqual(len(list(out.glob('*.bundle'))), 2)
            with self.assertRaises(ValueError): backup(repo, repo / 'nested', now=now)

if __name__ == '__main__': unittest.main()
