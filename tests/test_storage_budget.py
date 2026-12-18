import importlib.util
import pathlib
import subprocess
import tempfile
import unittest
script = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "check-storage-budget.py"
spec = importlib.util.spec_from_file_location("guard", script)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

class StorageGuardTests(unittest.TestCase):
    def test_paths(self):
        for path in ("public/data/latest.json", "data/c.json", "database/archive.sqlite", "reports/run.json", "dump.tar.gz", "x/.env.local", "assets/clip.mp4"):
            self.assertTrue(guard.blocked(path), path)
        for path in (".env.example", "config/groups/sonar.json", "src/app.jsx", "google45916f455aaeec2c.html", "SONAR_OAuth_Logo_120x120.png"):
            self.assertFalse(guard.blocked(path), path)
    def test_real_git(self):
        with tempfile.TemporaryDirectory() as directory:
            def run(*args):
                return subprocess.run(args, cwd=directory, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            run("git", "init", "-q")
            run("git", "config", "user.email", "test@example.invalid")
            run("git", "config", "user.name", "Test")
            root = pathlib.Path(directory)
            (root / "code.js").write_text("const x=1;")
            run("git", "add", ".")
            run("git", "commit", "-qm", "good")
            run("python3", str(script))
            (root / "data").mkdir()
            (root / "data" / "x.json").write_text("{}")
            run("git", "add", ".")
            run("git", "commit", "-qm", "bad")
            result = subprocess.run(["python3", str(script)], cwd=directory, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"Prohibited data", result.stderr)

if __name__ == "__main__":
    unittest.main()
