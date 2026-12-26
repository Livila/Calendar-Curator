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

Calendar Curator uses major, minor and patch version numbers. The current version lives in `app_version.py` and is shared by the Python package, desktop About dialog, CLI and release archives.

Before publishing, update `__version__`, run the tests and commit the change. Create a tag matching the version exactly, for example `v1.0.0`. The release workflow checks the tag against the version before building. Tags and commits are published only when you push them.

To check the version locally, run `python -m app_version` or `python -m app_version --check-tag v1.0.0`. The CLI also supports `--version`.


A pushed tag matching `v*` triggers the release workflow. It runs tests and native builds, then publishes archives and SHA-256 checksums. Review tracked files and Git author metadata before pushing. Keep photos and project databases outside the repository.
