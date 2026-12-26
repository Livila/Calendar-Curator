# Installation and setup

## Requirements

- Python 3.10 or newer
- Ollama running locally
- The local `qwen3-vl:4b` vision model, or another supported local vision model
- Space for the model, thumbnails and project results

Download dependencies and models before disconnecting from the internet. Calendar Curator does not need a cloud account.

## Linux

1. Install Python, its virtual environment support and pip using your distribution's package manager. On Ubuntu or Debian these are typically `python3`, `python3-venv` and `python3-pip`.
2. Follow the [Ollama Linux installation guide](https://docs.ollama.com/linux).
3. For a manually started server, quit the existing server and start it in a terminal

```bash
OLLAMA_NO_CLOUD=1 ollama serve
```

If Ollama runs as a systemd service, use `sudo systemctl edit ollama` and add

```ini
[Service]
Environment="OLLAMA_NO_CLOUD=1"
```

Then run

```bash
sudo systemctl daemon-reload
sudo systemctl restart ollama
ollama --version
ollama pull qwen3-vl:4b
```

For a manually started server, run the last two commands in another terminal.

## macOS

1. Install [Python for macOS](https://www.python.org/downloads/macos/) or use your preferred package manager.
2. Install [Ollama for macOS](https://docs.ollama.com/macos).
3. Quit Ollama, set the environment variable for GUI applications, then reopen Ollama

```bash
launchctl setenv OLLAMA_NO_CLOUD 1
```

For a manually started server, use `OLLAMA_NO_CLOUD=1 ollama serve` in a terminal after quitting the existing server. A launchctl environment setting may need to be reapplied after login.

```bash
python3 --version
ollama --version
ollama pull qwen3-vl:4b
```

## Windows

1. Install [Python for Windows](https://www.python.org/downloads/windows/). Ensure the Python launcher is available.
2. Install [Ollama for Windows](https://docs.ollama.com/windows).
3. In PowerShell, disable Ollama cloud features

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_NO_CLOUD", "1", "User")
```

Quit Ollama from the system tray and reopen it from Start. Open a new PowerShell window.

```powershell
py --version
ollama --version
ollama pull qwen3-vl:4b
```

Continue to [Install the application](#install-the-application).

## Install the application

Extract a platform package from the release and keep its contents together, or install from source below. Run commands from the repository root. The source installation creates launchers inside `.venv`; no activation is required when using the paths below.

### Linux and macOS source installation

```bash
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/calendar-curator-gui
.venv/bin/calendar-curator --help
```

### Windows source installation

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\calendar-curator-gui.exe
.\.venv\Scripts\calendar-curator.exe --help
```

## Verify privacy and connectivity

Run `ollama ps` to see loaded models. Check Ollama's server log for `Ollama cloud disabled: true` after restarting. See the [Ollama FAQ](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features) for cloud settings and log locations.

Log locations depend on the installation:

- Linux systemd service: `journalctl -u ollama` (use sudo if required).
- macOS: `~/.ollama/logs/server.log`.
- Windows: `%LOCALAPPDATA%\Ollama\server.log`.

The CLI and GUI commands above use explicit virtual-environment paths. You can also activate the environment and use the shorter command names.

Calendar Curator checks local model metadata before sending previews to the loopback server. Keep Ollama bound to localhost. For strict offline operation, disconnect networking after setup. Model downloads and dependency installation require internet access.

## First review

Choose a folder and year, click Scan, optionally run Quick review, then Analyze / Resume. Stop saves completed results. Mark favorites and exclusions in the gallery before exporting.

## Gallery previews

The desktop app reads local thumbnails and originals in the background. During rapid navigation it skips queued previews for photos you have passed. A decode already in progress can finish, but its result cannot replace your current selection.

The app keeps up to 24 MiB of preview pixels and 16 MiB of thumbnail pixels in memory. These limits apply to the caches only. The displayed images, temporary decoding buffers and the rest of the app use additional memory. Switching projects or closing the window clears both caches.

If a thumbnail is missing or unreadable, the gallery tries to create a temporary one from the original. If an original has changed since the scan, rescan before reviewing it. A saved thumbnail alone does not guarantee that the original is available for export.

## Projects and upgrades

New packaged installations keep project data and logs in your user account. The default project is in the `data` subfolder.

| Platform | Application folder |
| --- | --- |
| Linux | `$XDG_DATA_HOME/calendar-curator` or `~/.local/share/calendar-curator` |
| macOS | `~/Library/Application Support/CalendarCurator` |
| Windows | `%LOCALAPPDATA%\CalendarCurator` |

Source checkouts use the repository folder. Set `CALENDAR_CURATOR_HOME` to override the application folder. Use a private local folder outside cloud sync and network mounts.

Older Windows builds kept `data` beside the executable. If the old project is still there, the app continues using it. When extracting an update elsewhere, use **Project → Import Project** to copy the old `data/project.json` project to a new permanent folder. Use **Open Project** for projects already stored elsewhere. Keep the old folder until you verify your choices. Project copies include settings, thumbnails and review data. They reference the originals in place.

Before a database schema upgrade, Calendar Curator saves a dated SQLite snapshot in the project's `backups` folder. An unsuccessful backup stops the upgrade. To recover, close both interfaces, copy the project to a separate folder, set aside the copy's `calendar.db` and any `calendar.db-wal` and `calendar.db-shm` files, then copy the snapshot into that folder as `calendar.db`. Open the copied project to verify it. The snapshot contains private paths and results. It does not contain your original photos.

## Troubleshooting

- If Ollama is unreachable, check that it is running and that port 11434 is available locally.
- If the model is missing, run `ollama pull qwen3-vl:4b` while online.
- Slow analysis can occur on CPU-only systems. Use Quick review to limit the number of images sent to the model.
- If HEIC decoding fails, confirm `pillow-heif` is installed in the same Python environment.
- If an older project has no weekly dates, run Scan once to populate them.

## Build from source

From the repository root, create a build environment and install its dependencies.

**Linux and macOS**

```bash
python3 -m venv .venv-build
.venv-build/bin/python -m pip install -r requirements.txt -r requirements-build.txt
.venv-build/bin/python build_app.py
```

**Windows PowerShell**

```powershell
py -m venv .venv-build
.\.venv-build\Scripts\python.exe -m pip install -r requirements.txt -r requirements-build.txt
.\.venv-build\Scripts\python.exe build_app.py
```

Build on the target operating system. Packages are written to `dist`. Back up any project data inside an existing distribution folder before rebuilding.

## Releases

A version increase on `main` starts a release. On a force-push, the workflow compares the current version with the latest published GitHub release because the previous commit may no longer be available. A higher unpublished version can therefore start a release even after a message-only rewrite. If the lookup fails, publication stops. Make the bump the last change when a release is ready. The version in `app_version.py` is shared by the desktop app, CLI, Python packages and native archives.

### Publish a version

1. Set `__version__` to a higher `major.minor.patch` value, for example `"1.0.4"`. Leave the README download links alone.
2. Run the [offline tests](../../README.md#development-and-builds). Check the version with `python -m app_version` or `py -m app_version` on Windows.
3. Commit the change and push or merge it to `main`. Review tracked files and Git author metadata before pushing. Keep photos and project databases outside the repository.
4. Follow **Actions → Build and release**. Ordinary pushes run the tests and native builds. A version increase also builds and verifies the Python wheel and source distribution.

After the builds pass, the workflow tags the tested commit (for example `v1.0.4`) and publishes **Calendar Curator 1.0.4** with generated notes. It checks all six native archives, both Python packages and `SHA256SUMS.txt` before updating the README on `main`. The tagged source retains the previous download links. The follow-up README commit keeps downloads working while builds are in progress.

### Verify a download

For new releases, GitHub Actions signs a build record (an [artifact attestation](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations)) covering the six native archives, both Python packages and `SHA256SUMS.txt`. Publication stops if signing fails. Earlier releases through 1.0.4 predate this check.

For historical downloads, compare the file with the checksum published for that release. A match confirms consistency with the manifest. It cannot establish which commit produced the file. Some commit IDs changed when SSH signatures were added to the history. Signing a commit later cannot authenticate an earlier build, even when the source files match.

To check a download against the tagged commit, install the [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) and put the download in your local repository root. Replace the example version and filename as needed.

**Linux, macOS or Git Bash**

```bash
git fetch --tags origin &&
sha=$(git rev-parse --verify 'v1.0.5^{commit}') &&
gh attestation verify ./CalendarCurator-1.0.5-Linux-Full.tar.gz --repo Livila/Calendar-Curator --source-digest "$sha" --signer-workflow Livila/Calendar-Curator/.github/workflows/release.yml
```

**Windows PowerShell**

```powershell
git fetch --tags origin
if ($LASTEXITCODE -ne 0) { throw "Could not fetch tags" }
$sha = git rev-parse --verify 'v1.0.5^{commit}'
if ($LASTEXITCODE -ne 0) { throw "Could not resolve release tag" }
gh attestation verify ./CalendarCurator-1.0.5-Windows-Full.zip --repo Livila/Calendar-Curator --source-digest "$sha" --signer-workflow Livila/Calendar-Curator/.github/workflows/release.yml
```

Check for successful verification before opening the file. Repeat with the manifest filename to authenticate the checksum list. GitHub's automatically generated source archives are outside this check.

Automatic tags are unsigned and the workflow never moves them. To check a source commit separately, use `git verify-commit "$sha"` with a trusted SSH public key configured in `gpg.ssh.allowedSignersFile`. Build attestations do not provide Windows or macOS code signing.

### Repository permissions

The workflow uses GitHub's built-in token. Repository rules must permit the release job to create version tags and publish releases. The downloads job uses [GitHub's signed commit API](https://github.blog/changelog/2021-09-13-a-simpler-api-for-authoring-commits/) for README updates by `github-actions[bot]`. It checks the signature returned by GitHub. No personal signing key is needed. If direct commits to `main` are blocked and the branch has not advanced, the job tries to open a pull request using the same signed commit API.

For protected branches, set the Actions repository variable `RELEASE_README_PR` to `true` to go straight to a pull request. Allow Actions to create pull requests under **Settings → Actions → General → Workflow permissions** if permitted by your repository policy. Review and merge the pull request to finish the update. The workflow never approves it. See [GitHub's Actions permission settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository#preventing-github-actions-from-creating-or-approving-pull-requests).

### Retry or repair a release

- **Build failed before tagging** — Rerun the failed jobs. If a fix requires another commit with the same version, push the fix, then select **Actions → Build and release → Run workflow** on `main`. This is a publishing action. For a build without publication use **Build packages**.
- **Tag already exists** — Rerun the original release on the tagged commit. A matching manually pushed `v*` tag on a commit from `main` also triggers the release workflow. Existing tags are never moved. If the code needs to change after tagging, use a higher version.
- **Partial upload** — Inspect the release and its assets. The workflow stops on a draft, prerelease or incomplete release. Resolve the incomplete release before retrying. It never replaces existing assets.
- **README update failed** — Fix permissions or formatting and rerun the downloads job. A manual run on `main` can also repair the links for an already published version after verifying its tag and assets. For a local repair after publication, run `python -m scripts.update_readme`, then `python -m scripts.update_readme --check` and review `git diff -- README.md` before committing.
