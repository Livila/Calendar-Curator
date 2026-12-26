"""Publish only the tested commit and verify the complete GitHub release."""
import json
import os
from pathlib import Path
import subprocess

from app_version import __version__
from scripts.release_plan import check_tags, git, version_at
from scripts.update_readme import native_archives

TAG = f"v{__version__}"
TITLE = f"Calendar Curator {__version__}"
FILES = Path("release-files")


def expected_assets(version):
    return {
        *native_archives(version),
        f"calendar_curator-{version}-py3-none-any.whl",
        f"calendar_curator-{version}.tar.gz",
        "SHA256SUMS.txt",
    }


def check_files(folder, version):
    files = sorted(folder.iterdir())
    if {p.name for p in files} != expected_assets(version):
        raise ValueError(f"Expected all native and Python archives and checksums for {version}")
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in files):
        raise ValueError("Empty or invalid release artifact")
    return files


def existing_release():
    # Include drafts and propagate API failures rather than treating them as absence.
    pages = json.loads(subprocess.check_output([
        "gh", "api", "--paginate", "--slurp", "repos/{owner}/{repo}/releases?per_page=100"
    ]))
    return next((r for page in pages for r in page if r["tag_name"] == TAG), None)


def verify_release(release):
    if not release or release["tag_name"] != TAG:
        raise ValueError(f"Cannot confirm publication of {TAG}")
    if release["draft"] or release["prerelease"]:
        raise ValueError(f"Inspect the existing draft or prerelease for {TAG} before retrying")
    uploaded = {a["name"] for a in release["assets"] if a["state"] == "uploaded" and a["size"] > 0}
    missing = expected_assets(__version__) - uploaded
    if missing:
        raise ValueError(f"Release is missing uploaded assets: {sorted(missing)}")


def publish(*, preflight=False):
    files = check_files(FILES, __version__)
    head = git("rev-parse", "HEAD")
    if head != os.environ["GITHUB_SHA"]:
        raise ValueError("The checked-out commit differs from the build")
    git("merge-base", "--is-ancestor", head, "origin/main")
    if version_at("origin/main") != __version__:
        raise ValueError("The version on main changed during the build")
    tagged = check_tags(__version__)
    release = existing_release()
    if release:
        verify_release(release)
        if not tagged:
            raise ValueError("Published release has no matching tag")
        # A manual run can repair the README after further commits on main.
        if tagged != head:
            if os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch":
                raise ValueError("Release tag points to another commit")
            git("merge-base", "--is-ancestor", tagged, head)
            if version_at(tagged) != __version__:
                raise ValueError("Released version differs from its tag")
        print(f"{TAG} already published and verified. Leaving it unchanged.")
        return
    if tagged and tagged != head:
        raise ValueError("Tag points to another commit. Retry the original workflow.")
    if preflight:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            print("attest=true", file=output)
        return
    if not tagged:
        # Never force an existing tag. A retry may reuse this exact commit.
        git("push", "origin", f"{head}:refs/tags/{TAG}")
    subprocess.run(["gh", "release", "create", TAG, "--verify-tag", "--title", TITLE,
                    "--generate-notes", *map(str, files)], check=True)
    verify_release(existing_release())


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", action="store_true", help="Validate the candidate without publishing.")
    publish(preflight=parser.parse_args().preflight)
