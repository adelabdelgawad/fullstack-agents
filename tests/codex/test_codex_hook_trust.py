"""A release must not cost the user his Codex hook approval unless the Codex content itself changed."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "integrations/codex/scripts"))
import build
import install

BUNDLE = REPO / "plugins/fullstack-agents-codex"


def codex_fingerprint(root):
    """What Codex 0.180.0 compares with the approval (codex-rs/hooks/src/engine/plugin_fingerprint.rs)."""
    digest = hashlib.sha256(b"codex-plugin-bundle-v1")

    def add(path, relative):
        if relative.name in ("__pycache__", ".venv") or relative.name.endswith((".pyc", ".egg-info")):
            return
        name = os.fsencode(relative) if relative.parts else b""
        digest.update(struct.pack("<Q", len(name)) + name)
        if path.is_dir():
            digest.update(b"directory")
            for child in sorted(path.iterdir(), key=lambda entry: os.fsencode(entry.name)):
                add(child, relative / child.name)
        else:
            content = path.read_bytes()
            digest.update(b"file" + struct.pack("<Q", len(content)) + content)

    add(Path(root), Path())
    return "sha256:" + digest.hexdigest()


class ReleaseTrustTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="fsa-hook-trust-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.source = self.root / "source"
        shutil.copytree(build.SOURCE, self.source, ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"))
        for name, value in (("SOURCE", self.source), ("RELEASE", self.root / "release.json")):
            change = patch.object(build, name, value)
            change.start()
            self.addCleanup(change.stop)

    def release(self, version):
        manifest = self.source / ".claude-plugin/plugin.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "version": version}))
        output = self.root / version
        build.render(output)
        build.record_release(output)
        return output, json.loads((output / ".codex-plugin/plugin.json").read_text())["version"]

    def append(self, name):
        with (self.source / name).open("a") as stream:
            stream.write("\n# changed\n")

    def test_a_release_without_codex_changes_keeps_every_trusted_byte(self):
        first, _ = self.release("9.0.0")
        for name in ("hooks/session-start", "scripts/codex-task.sh", "agents/lead/fullstack-agent.md"):
            self.append(name)
        second, version = self.release("9.1.0")
        self.assertEqual(version, "9.0.0")
        self.assertEqual(codex_fingerprint(first), codex_fingerprint(second))

    def test_changed_hook_code_gets_a_new_version_and_needs_a_new_approval(self):
        first, _ = self.release("9.0.0")
        self.append("scripts/lib/stop_guard.py")
        second, version = self.release("9.1.0")
        self.assertEqual(version, "9.1.0")
        self.assertNotEqual(codex_fingerprint(first), codex_fingerprint(second))
        self.assertEqual((first / "hooks/hooks.json").read_bytes(), (second / "hooks/hooks.json").read_bytes())

    def test_the_hook_definitions_name_no_version_and_no_build_path(self):
        output, _ = self.release("9.0.0")
        text = (output / "hooks/hooks.json").read_text()
        self.assertNotIn("9.0.0", text)
        self.assertNotIn(str(self.root), text)


class ShippedBundleTests(unittest.TestCase):
    def test_release_json_describes_the_shipped_bundle(self):
        recorded = json.loads(build.RELEASE.read_text())
        shipped = {"version": json.loads((BUNDLE / ".codex-plugin/plugin.json").read_text())["version"],
                   "content": build.content_digest(BUNDLE)}
        self.assertEqual(recorded, shipped, "release build: rm -rf plugins/fullstack-agents-codex && "
                                            "python3 integrations/codex/scripts/build.py plugins/fullstack-agents-codex --record")


class ProjectInstallTests(unittest.TestCase):
    def test_the_same_hooks_are_registered_and_stale_ones_removed(self):
        with tempfile.TemporaryDirectory(prefix="fsa-hook-install-") as scratch:
            path = Path(scratch) / ".codex/hooks.json"
            path.parent.mkdir()
            mine, stale = {"hooks": [{"type": "command", "command": "echo mine"}]}, build.hook_group("post", "^apply_patch$", 30, "old")
            path.write_text(json.dumps({"hooks": {"PostToolUse": [stale], "Stop": [mine]}}))
            with contextlib.redirect_stdout(io.StringIO()):
                install.install(Path(scratch))
            hooks = json.loads(path.read_text())["hooks"]
        self.assertEqual(set(hooks), {event for event, *_ in build.HOOKS})
        self.assertEqual(hooks["Stop"][0], mine)
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "^Bash$")


if __name__ == "__main__":
    unittest.main()
