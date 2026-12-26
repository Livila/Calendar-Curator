import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import release_plan as plan


class ReleasePlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        # Never inherit a developer's Git directory, index or signing configuration.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

        def local_git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, env=env,
                                           text=True, encoding="utf-8").strip()

        git = patch.object(plan, "git", local_git)
        git.start()
        self.addCleanup(git.stop)
        plan.git("init", "-q", "-b", "main")
        plan.git("config", "user.name", "Offline test")
        plan.git("config", "user.email", "test@example.invalid")
        plan.git("config", "commit.gpgsign", "false")
        plan.git("config", "tag.gpgsign", "false")
        self.before = self.commit("1.0.9")

    def commit(self, version):
        (self.root / "app_version.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
        plan.git("add", "app_version.py")
        plan.git("commit", "-qm", "test", "--allow-empty")
        return plan.git("rev-parse", "HEAD")

    def test_compare_push_base_even_after_multiple_commits(self):
        self.commit("1.0.10")
        self.commit("1.0.10")
        env = dict(GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main",
                   BEFORE=self.before, GITHUB_OUTPUT=str(self.root / "outputs"))
        with patch.object(plan.os, "environ", env), patch.object(plan, "__version__", "1.0.10"):
            plan.main()
        self.assertEqual((self.root / "outputs").read_text().splitlines(), ["release=true", "version=1.0.10"])

    def test_ordinary_push_and_branch_creation_do_not_publish(self):
        for ref, before in (("refs/heads/main", self.before), ("refs/heads/main", "0"*40),
                            ("refs/heads/feature", self.before)):
            self.assertFalse(plan.release_requested("push", ref, before, "1.0.9"))

    def test_invalid_or_lower_version_is_refused(self):
        for version in ("1.0.8", "1.0.9.0", "1.00.10"):
            with self.assertRaises(ValueError):
                plan.release_requested("push", "refs/heads/main", self.before, version)

    def test_manual_runs_and_tags(self):
        self.assertTrue(plan.release_requested("workflow_dispatch", "refs/heads/main", None, "1.0.9"))
        self.assertTrue(plan.release_requested("push", "refs/tags/v1.0.9", None, "1.0.9"))
        with self.assertRaises(ValueError):
            plan.release_requested("workflow_dispatch", "refs/heads/work", None, "1.0.9")
        with self.assertRaises(ValueError):
            plan.release_requested("push", "refs/tags/v1.0.8", None, "1.0.9")

    def test_newer_and_annotated_tags(self):
        plan.git("tag", "-a", "v1.0.9", "-m", "annotated")
        plan.git("tag", "v2.0.0-beta")
        self.assertEqual(plan.check_tags("1.0.9"), self.before)
        self.assertIsNone(plan.check_tags("1.0.10"))
        with self.assertRaises(ValueError):
            plan.check_tags("1.0.8")
