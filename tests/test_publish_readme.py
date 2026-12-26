import base64
import subprocess
import unittest
from unittest.mock import patch

from scripts import publish_readme as downloads


class ReadmeCommitTests(unittest.TestCase):
    def setUp(self):
        for name in ("gh", "git", "head"):
            patcher = patch.object(downloads, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.head.side_effect = ["base", None]
        self.gh.return_value = ""
        env = patch.dict("os.environ", GITHUB_REPOSITORY="owner/repo")
        env.start()
        self.addCleanup(env.stop)

    def test_unchanged(self):
        self.git.return_value = ""
        downloads.main()
        self.gh.assert_not_called()

    def test_signed_readme_only(self):
        self.gh.return_value = '{"data":{"createCommitOnBranch":{"commit":{"oid":"new","signature":{"isValid":true}}}}}'
        downloads.publish("base", b"README\r\n", False)
        self.gh.assert_called_once()
        payload = self.gh.call_args.kwargs["payload"]
        self.assertIn("createCommitOnBranch", payload["query"])
        request = payload["variables"]["input"]
        self.assertEqual(request["expectedHeadOid"], "base")
        self.assertEqual(request["branch"], {"branchName": "main", "repositoryNameWithOwner": "owner/repo"})
        self.assertEqual(request["fileChanges"], {"additions": [
            {"path": "README.md", "contents": base64.b64encode(b"README\r\n").decode()}]})
        self.assertNotIn("author", request)
        self.head.assert_not_called()

    def test_missing_signature_stops_without_fallback(self):
        self.gh.return_value = '{"data":{"createCommitOnBranch":{"commit":{"oid":"new","signature":null}}}}'
        with self.assertRaisesRegex(RuntimeError, "did not verify"):
            downloads.publish("base", b"text", False)
        self.head.assert_not_called()

    @patch.object(downloads, "commit_readme")
    def test_protected_main(self, commit):
        commit.side_effect = [subprocess.CalledProcessError(1, "gh"), None]
        downloads.publish("base", b"text", False)
        branch = f"release-downloads/v{downloads.__version__}"
        self.assertEqual([c.args[0] for c in commit.call_args_list], ["main", branch])
        self.assertEqual(self.gh.call_args_list[1].kwargs["payload"],
                         {"ref": f"refs/heads/{branch}", "sha": "base"})
        self.assertEqual(self.gh.call_args.args[:2], ("pr", "create"))

    @patch.object(downloads, "commit_readme")
    def test_main_advanced(self, commit):
        commit.side_effect = subprocess.CalledProcessError(1, "gh")
        self.head.side_effect = ["advanced"]
        with self.assertRaisesRegex(RuntimeError, "main changed"):
            downloads.publish("base", b"text", False)
        self.gh.assert_not_called()

    @patch.object(downloads, "commit_readme")
    def test_retry_empty_branch(self, commit):
        self.head.side_effect = ["base", "base"]
        downloads.publish("base", b"text", True)
        self.assertEqual(commit.call_args.args[0], f"release-downloads/v{downloads.__version__}")
        self.assertEqual(self.gh.call_count, 2)

    @patch.object(downloads, "commit_readme")
    def test_existing_pr(self, commit):
        self.gh.return_value = "existing PR"
        downloads.publish("base", b"text", True)
        commit.assert_not_called()
        self.gh.assert_called_once()

    @patch.object(downloads, "commit_readme")
    def test_retry_completed_branch(self, commit):
        self.head.side_effect = ["base", "tip"]
        self.git.side_effect = ["", "tip", "base", ""]
        self.gh.side_effect = ["", "true", ""]
        downloads.publish("base", b"text", True)
        commit.assert_not_called()
        self.assertEqual(self.gh.call_args.args[:2], ("pr", "create"))

    def test_refuse_different_or_unverified_branch(self):
        for difference in ("README.md", ""):
            with self.subTest(difference=difference):
                self.head.side_effect = ["base", "tip"]
                self.git.side_effect = ["", "tip", "base", difference]
                self.gh.side_effect = ["", "false"]
                with self.assertRaisesRegex(RuntimeError, "differs or is unverified"):
                    downloads.publish("base", b"text", True)
