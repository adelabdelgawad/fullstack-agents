"""Check the shipped Codex bundle against a clean build."""
import subprocess
import sys
import tempfile
import unittest
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "plugins/fullstack-agents-codex"
BUILD = ROOT / "integrations/codex/scripts/build.py"


def files(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*")
            if path.is_file() and not {"__pycache__", ".ruff_cache"}.intersection(path.parts)}


class BundleCurrentTests(unittest.TestCase):
    def test_the_bundled_session_search_has_its_libraries(self):
        result = subprocess.run([sys.executable, str(BUNDLE / "scripts/fsa-sessions"), "--help"], capture_output=True,
                                text=True, check=False, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_bundle_matches_clean_build(self):
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run([sys.executable, str(BUILD), directory], check=True, stdout=subprocess.PIPE)
            expected = files(Path(directory))
        actual = files(BUNDLE)
        differences = sorted(str(path) for path in expected.keys() | actual.keys()
                             if expected.get(path) != actual.get(path))
        if differences:
            self.fail("Bundle differs. Run from the repository root\n"
                      "rm -rf plugins/fullstack-agents-codex && "
                      "python3 integrations/codex/scripts/build.py plugins/fullstack-agents-codex\n"
                      + "\n".join(differences))

    def test_scripts_import_in_isolation(self):
        scripts = BUNDLE / "scripts"
        # Keep the standard library and exclude site packages, PYTHONPATH and the working directory.
        code = "import sys; sys.path.insert(0, sys.argv[1]); __import__(sys.argv[2])"
        for path in sorted(scripts.glob("*.py")):
            with self.subTest(script=path.name):
                result = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", "-c", code, str(scripts), path.stem],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
