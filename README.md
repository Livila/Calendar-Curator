# Calendar Curator

A local-first photo selection tool that uses Ollama to curate memorable images for personalized calendars. Use the desktop gallery or command line to review photos, build shortlists and export your favorites.

## Features

- Local Ollama scoring and optional fast technical review
- Monthly, weekly and custom-date galleries
- Favorites, exclusions, duplicate hints and full-resolution exports
- Project-specific prompts, settings and resumable analysis
- Desktop interface and command-line tools
- Photo formats include JPEG/JPG, PNG, WebP, HEIC/HEIF and TIFF/TIF

## Privacy

Photo processing uses the local Ollama endpoint at `127.0.0.1:11434`. Calendar Curator has no photo upload feature. Disable Ollama cloud features before analysis and use a trusted local server. For strict offline use, disconnect networking after installing dependencies and the model.

See the [installation and privacy guide](docs/installation/README.md) for Linux, macOS and Windows instructions.

## Downloads

[![Latest release](https://img.shields.io/github/v/release/Livila/Calendar-Curator?label=latest%20release)](https://github.com/Livila/Calendar-Curator/releases/latest)

Download Calendar Curator 1.0.1 for your platform. Choose **GUI** for the desktop app, **CLI** for terminal use, or **Full** for both.

| Platform | Full | GUI | CLI |
| --- | --- | --- | --- |
| Linux | [Full](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-Linux-Full.tar.gz) | [GUI](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-Linux-GUI.tar.gz) | [CLI](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-Linux-CLI.tar.gz) |
| macOS | [Full](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-macOS-Full.zip) | [GUI](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-macOS-GUI.zip) | [CLI](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-macOS-CLI.zip) |
| Windows | [Full](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-Windows-Full.zip) | [GUI](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-Windows-GUI.zip) | [CLI](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/CalendarCurator-1.0.1-Windows-CLI.zip) |
| Python | [Wheel and source package](https://github.com/Livila/Calendar-Curator/releases/latest) | — | — |

Extract the archive and keep its contents together. Ollama and a local vision model are still required. See the [installation guide](docs/installation/README.md) for setup and platform notes. Release checksums are provided in [SHA256SUMS.txt](https://github.com/Livila/Calendar-Curator/releases/download/v1.0.1/SHA256SUMS.txt).

### Why are the downloads 50–100 MB?

The native archives include a Python runtime and image-format support. The Full package also includes the Qt desktop libraries and CLI. The standalone CLI includes the Qt core library for settings. This lets you run them without installing Python separately. Ollama and its vision model are installed separately and are not included in the archives.

### Python packages

Releases also include a Python wheel (`.whl`) and source distribution (`.tar.gz`). Download one from the [latest release](https://github.com/Livila/Calendar-Curator/releases/latest), then install it in a virtual environment with `python -m pip install <downloaded-file>`. Python and the package dependencies are required. The installed commands are `calendar-curator` and `calendar-curator-gui`.

## Quick start

Follow the [installation guide](docs/installation/README.md) to install Python and Ollama and disable Ollama cloud features. Then download the local model

```text
ollama pull qwen3-vl:4b
```

From the project directory, create a virtual environment and install the app.

**Linux and macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python app.py
```

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe app.py
```

See the [full setup guide](docs/installation/README.md) for prerequisites, cloud settings and troubleshooting.

## Using Calendar Curator

1. Choose a photo folder and year, then select **Scan folder**.
2. Optionally select **Quick review**. Open **Analysis options** to choose a local model or limit deep analysis to the highest-ranked candidates per month.
3. Select **Analyze / Resume** to score photos with Ollama. Use **Stop** to interrupt processing and keep completed results.
4. In **Photo review**, choose a month, week, or custom date range. Switch between the shortlist, all photos, favorites, exclusions, and dates to review.
5. Select a thumbnail to preview it. Use **Previous** and **Next** to browse, or mark photos with **Favorite** and **Exclude**. With the gallery focused, press **F** or **E** to mark the current photo.
6. Use **Export** to copy favorites or the shortlist and favorites into date folders.

Choose **Settings → Appearance → System, Light, or Dark** to change the desktop colors. System follows the operating system by default. The choice is saved locally across projects.

Original photos remain in place. Projects save results and settings locally. Use **Project** to switch projects, **Settings** to edit the analysis prompt, **Review** to compare selected photos, and **Help** for the in-app guide.

### Command line

Run these commands from the repository root after completing Quick start. Replace the example photo path with your own folder.

**Linux and macOS**

```bash
.venv/bin/calendar-curator --help
.venv/bin/calendar-curator "/path/to/photos" --action quick --year 2026
.venv/bin/calendar-curator "/path/to/photos" --action analyze --year 2026 --quick-limit 30
.venv/bin/calendar-curator --action export --year 2026
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\calendar-curator.exe --help
.\.venv\Scripts\calendar-curator.exe "C:\Photos" --action quick --year 2026
.\.venv\Scripts\calendar-curator.exe "C:\Photos" --action analyze --year 2026 --quick-limit 30
.\.venv\Scripts\calendar-curator.exe --action export --year 2026
```

Export creates a timestamped folder in the current directory. The CLI and desktop share project data. Stop processing before changing the same project from another interface.

## Development and builds

Run offline tests from the repository root using the virtual environment:

**Linux and macOS**

```bash
.venv/bin/python -m unittest discover -s tests -v
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

GitHub Actions tests Linux, macOS and Windows and builds native GUI and CLI packages. Tests use generated images and mocked model calls. See the [installation guide](docs/installation/README.md#build-from-source) for local builds and [release instructions](docs/installation/README.md#releases) for publishing.

## Author

Livila (Jonathan)

## Acknowledgments

Developed with assistance from OpenAI Codex for coding, testing, debugging, and documentation.

## License

Calendar Curator is licensed under [GNU GPLv3](LICENSE) (GPL-3.0-only).
