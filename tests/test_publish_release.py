import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import publish_release as release


class PublicationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.names = release.expected_assets(release.__version__)
        self.assertEqual(len(self.names), 9)
        for name in self.names:
            (self.folder / name).write_bytes(b"fixture")
        self.published = {
            "tag_name": release.TAG, "draft": False, "prerelease": False,
            "assets": [{"name": n, "state": "uploaded", "size": 7} for n in self.names],
        }
        self.env = {"GITHUB_SHA": "tested", "GITHUB_EVENT_NAME": "push"}
        self.start(patch.object(release.os, "environ", self.env))
        self.start(patch.object(release, "FILES", self.folder))
        self.git = self.start(patch.object(release, "git", return_value="tested"))
        self.version = self.start(patch.object(release, "version_at", return_value=release.__version__))
        self.tag = self.start(patch.object(release, "check_tags", return_value=None))
        self.api = self.start(patch.object(release, "existing_release", return_value=None))
        self.run_gh = self.start(patch.object(release.subprocess, "run"))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def assert_no_changes(self):
        self.assertFalse(any(c.args[0] == "push" for c in self.git.call_args_list))
        self.run_gh.assert_not_called()

    def test_create_tag_and_named_release_for_tested_commit(self):
        self.api.side_effect = [None, self.published]
        release.publish()
        self.git.assert_any_call("push", "origin", f"tested:refs/tags/{release.TAG}")
        command = self.run_gh.call_args.args[0]
        self.assertEqual(command[:8], ["gh", "release", "create", release.TAG, "--verify-tag",
                                      "--title", f"Calendar Curator {release.__version__}", "--generate-notes"])
        self.assertEqual({Path(p).name for p in command[8:]}, self.names)
        self.assertEqual(self.api.call_count, 2)

    def test_missing_package_blocks_tag(self):
        (self.folder / "SHA256SUMS.txt").unlink()
        with self.assertRaises(ValueError):
            release.publish()
        self.assert_no_changes()

    def test_newer_main_or_conflicting_tag_blocks_publication(self):
        self.version.return_value = "newer"
        with self.assertRaises(ValueError):
            release.publish()
        self.version.return_value = release.__version__
        self.tag.return_value = "different"
        with self.assertRaises(ValueError):
            release.publish()
        self.assert_no_changes()

    def test_retry_after_tag_creation_does_not_push_again(self):
        self.tag.return_value = "tested"
        self.api.side_effect = [None, self.published]
        release.publish()
        self.assertFalse(any(c.args[0] == "push" for c in self.git.call_args_list))
        self.run_gh.assert_called_once()

    def test_published_release_never_replaced_on_retry_or_readme_repair(self):
        self.tag.return_value = "tested"
        self.api.return_value = self.published
        release.publish()
        self.env["GITHUB_EVENT_NAME"] = "workflow_dispatch"
        self.tag.return_value = "prior-main-commit"
        release.publish()
        self.assert_no_changes()

    def test_draft_or_incomplete_upload_blocks_downloads(self):
        self.tag.return_value = "tested"
        for change in ({"draft": True}, {"prerelease": True}, {"assets": self.published["assets"][1:]}):
            self.api.return_value = self.published | change
            with self.assertRaises(ValueError):
                release.publish()
        self.assert_no_changes()

    def test_missing_asset_after_publish_fails_job(self):
        self.api.side_effect = [None, self.published | {"assets": []}]
        with self.assertRaisesRegex(ValueError, "missing uploaded assets"):
            release.publish()

    def test_preflight_attests_only_unpublished_candidates(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        output = Path(temp.name) / "outputs"
        self.env["GITHUB_OUTPUT"] = str(output)
        release.publish(preflight=True)
        self.assertEqual(output.read_text(), "attest=true\n")
        output.write_text("")
        self.tag.return_value = "tested"
        self.api.return_value = self.published
        release.publish(preflight=True)
        self.assertEqual(output.read_text(), "")
        self.assert_no_changes()

    def test_unexpected_or_empty_artifact_blocks_attestation(self):
        extra = self.folder / "unexpected.txt"
        extra.write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            release.publish(preflight=True)
        extra.unlink()
        (self.folder / "SHA256SUMS.txt").write_bytes(b"")
        with self.assertRaises(ValueError):
            release.publish(preflight=True)
        self.assert_no_changes()
