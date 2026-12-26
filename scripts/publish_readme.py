"""Publish the generated README through GitHub's signed commit API."""
import base64
import json
import os
from pathlib import Path
import subprocess

from app_version import __version__
from scripts.release_plan import git

MUTATION = """
mutation($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) {
    commit { oid signature { isValid } }
  }
}
"""


def gh(*args, payload=None):
    data = json.dumps(payload) if payload is not None else None
    return subprocess.check_output(["gh", *args], input=data, text=True).strip()


def commit_readme(branch, base, title, contents):
    # GitHub supplies the bot identity and signature. Never overwrite a newer head.
    request = {
        "branch": {"repositoryNameWithOwner": os.environ["GITHUB_REPOSITORY"],
                   "branchName": branch},
        "expectedHeadOid": base,
        "message": {"headline": title},
        "fileChanges": {"additions": [{
            "path": "README.md",
            "contents": base64.b64encode(contents).decode("ascii"),
        }]},
    }
    result = gh("api", "graphql", "--input", "-",
                payload={"query": MUTATION, "variables": {"input": request}})
    commit = json.loads(result)["data"]["createCommitOnBranch"]["commit"]
    if not (commit["signature"] or {}).get("isValid"):
        raise RuntimeError(f"GitHub did not verify README commit {commit['oid']}. Review it before retrying.")
    print(f"Verified README commit {commit['oid']} on {branch}")


def head(branch):
    ref = git("ls-remote", "--heads", "origin", f"refs/heads/{branch}")
    return ref.split()[0] if ref else None


def publish(base, contents, use_pr):
    title = f"Update release downloads to {__version__}"
    if not use_pr:
        try:
            commit_readme("main", base, title, contents)
            return
        except subprocess.CalledProcessError:
            print("Direct commit failed. Checking whether a pull request is possible.")

    if head("main") != base:
        raise RuntimeError("main changed during the update. Retry the downloads job.")
    branch = f"release-downloads/v{__version__}"
    existing = gh("pr", "list", "--base", "main", "--head", branch,
                  "--state", "open", "--json", "url", "--jq", ".[0].url // empty")
    if existing:
        print(f"Review the existing downloads pull request at {existing}")
        return

    tip = head(branch)
    if not tip:
        gh("api", "repos/{owner}/{repo}/git/refs", "--input", "-",
           payload={"ref": f"refs/heads/{branch}", "sha": base})
    if not tip or tip == base:
        commit_readme(branch, base, title, contents)
    else:
        # A previous attempt may have completed the commit but failed to open the PR.
        git("fetch", "--no-tags", "origin", f"refs/heads/{branch}")
        if (git("rev-parse", "FETCH_HEAD") != tip
                or git("rev-parse", "FETCH_HEAD^") != base
                or git("diff", "--name-only", "FETCH_HEAD", "--")
                or gh("api", "repos/{owner}/{repo}/commits/" + tip,
                      "--jq", ".commit.verification.verified") != "true"):
            raise RuntimeError("Existing downloads branch differs or is unverified. Review it before retrying.")
    gh("pr", "create", "--base", "main", "--head", branch, "--title", title,
       "--body", f"Update the download links for the published Calendar Curator {__version__} release.")


def main():
    if not git("diff", "--name-only", "HEAD", "--", "README.md"):
        print("Downloads are already up to date.")
        return
    publish(git("rev-parse", "HEAD"), Path("README.md").read_bytes(),
            os.environ.get("USE_PR") == "true")


if __name__ == "__main__":
    main()
