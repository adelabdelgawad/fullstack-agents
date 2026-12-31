"""The plugin manifest lists files that exist and counts them correctly."""
import json
import re
import unittest

from dispatch_support import SCRIPTS

PLUGIN = SCRIPTS.parent
MANIFEST = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())
MARKET = json.loads((PLUGIN.parents[1] / ".claude-plugin/marketplace.json").read_text())["plugins"][0]


class PluginManifestTests(unittest.TestCase):
    def test_every_lead_agent_file_is_listed_and_exists(self):
        listed = {(PLUGIN / path).resolve() for path in MANIFEST["agents"]}
        self.assertEqual(listed, {path.resolve() for path in (PLUGIN / "agents/lead").glob("*.md")})

    def test_descriptions_count_the_shipped_files(self):
        agents = len(list((PLUGIN / "agents").rglob("*.md"))) - 1
        commands = len(list((PLUGIN / "commands").glob("*.md")))
        for text in (MANIFEST["description"], MARKET["description"]):
            self.assertEqual(re.search(r"(\d+) worker and review agents, (\d+) commands", text).groups(),
                             (str(agents), str(commands)))

    def test_every_hook_script_exists(self):
        commands = re.findall(r'run-hook\.cmd\\" ([a-z0-9-]+)', (PLUGIN / "hooks/hooks.json").read_text())
        self.assertIn("command-guard", commands)
        for name in commands:
            self.assertTrue((PLUGIN / "hooks" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
