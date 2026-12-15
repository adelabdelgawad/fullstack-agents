"""A peer committing during a run: files it commits unchanged are not the run's, files it changed still surface."""
import unittest

from dispatch_support import DispatchCase, write


class PeerCommitScopeTests(unittest.TestCase):
    def setUp(self):
        self.case = DispatchCase("codex")
        self.addCleanup(self.case.cleanup)
        write(self.case.root / "peer.md", "peer draft\n")
        write(self.case.root / "edited.md", "peer draft\n")

    def dispatch(self, **env):
        return self.case.dispatch(env={"FSA_FAKE_MODE": "touch,commit", "FSA_FAKE_TOUCH": "app.py", **env})

    def test_a_dirty_file_a_peer_commits_unchanged_is_in_scope(self):
        result = self.dispatch(FSA_FAKE_COMMIT="peer.md")
        self.assertNotIn("STATUS=OUT_OF_SCOPE", result.stdout, result.stdout)
        self.assertNotIn("peer.md", result.stdout.split("touched_by_this_run:")[1])

    def test_a_file_changed_during_the_run_still_surfaces_after_the_commit(self):
        result = self.dispatch(FSA_FAKE_COMMIT="peer.md:edited.md", FSA_FAKE_COMMIT_EDIT="edited.md")
        self.assertIn("STATUS=OUT_OF_SCOPE", result.stdout)
        out_of_scope = result.stdout.split("STATUS=OUT_OF_SCOPE")[1]
        self.assertIn("edited.md", out_of_scope)
        self.assertNotIn("peer.md", out_of_scope)


if __name__ == "__main__":
    unittest.main()
