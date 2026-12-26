"""Decide whether a main push, manual run or version tag is a release."""
import ast
import os
from pathlib import Path
import subprocess

from app_version import __version__, version_key


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").strip()


def version_at(ref):
    # Read historical code as data, without importing it.
    tree = ast.parse(git("show", f"{ref}:app_version.py"))
    values = [node.value for node in tree.body if isinstance(node, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)]
    if len(values) != 1 or not isinstance(values[0], ast.Constant) or not isinstance(values[0].value, str):
        raise ValueError(f"Expected a single literal __version__ at {ref}")
    version = values[0].value
    version_key(version)
    return version


def check_tags(version):
    """Return the matching tag's commit, never moving a pre-existing tag."""
    tags = git("tag", "--list", "v*").splitlines()
    for tag in tags:
        try:
            key = version_key(tag[1:])
        except ValueError:
            continue  # Ignore unrelated tags and prereleases.
        if key > version_key(version):
            raise ValueError(f"Cannot release {version} after {tag}")
    if "v" + version in tags:
        return git("rev-parse", f"refs/tags/v{version}^{{commit}}")
    return None


def published_version():
    """A rewritten push base may be absent or contain an unreleased bump."""
    try:
        tag = subprocess.check_output([
            "gh", "api", "repos/{owner}/{repo}/releases/latest", "--jq", ".tag_name"
        ], text=True, encoding="utf-8").strip()
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("Cannot confirm the latest release. Check GitHub access and retry.") from exc
    if not tag.startswith("v"):
        raise ValueError(f"Unexpected release tag: {tag!r}")
    version_key(tag[1:])
    return tag[1:]


def release_requested(event, ref, before, version, *, forced=False):
    current = version_key(version)
    if event == "workflow_dispatch":
        if ref != "refs/heads/main":
            raise ValueError("Select main for manual releases")
        return True
    if event != "push":
        return False
    if ref.startswith("refs/tags/"):
        if ref != f"refs/tags/v{version}":
            raise ValueError(f"Tag must match v{version}")
        return True
    if ref != "refs/heads/main" or before == "0" * 40:
        return False
    if forced:
        baseline = published_version()
        print(f"Force-push to main. Comparing {version} with published v{baseline}.")
    else:
        baseline = version_at(before)
    previous = version_key(baseline)
    if current < previous:
        raise ValueError("The application version cannot decrease")
    return current > previous


def main():
    event = os.environ["GITHUB_EVENT_NAME"]
    requested = release_requested(
        event, os.environ["GITHUB_REF"], os.environ.get("BEFORE"), __version__,
        forced=os.environ.get("FORCED") == "true",
    )
    if requested:
        existing = check_tags(__version__)
        if existing and existing != git("rev-parse", "HEAD") and event != "workflow_dispatch":
            raise ValueError(f"Tag v{__version__} already points to another commit")
    print(f"Version {__version__}, release requested: {requested}")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"release={str(requested).lower()}", file=output)
        print(f"version={__version__}", file=output)


if __name__ == "__main__":
    main()
