# Calendar Curator

A local-first photo selection tool that uses Ollama to curate memorable images for personalized calendars. Use the desktop gallery or command line to review photos, build shortlists and export your favorites.

## Features

- Local Ollama scoring and optional fast technical review
- Monthly, weekly and custom-date galleries
- Favorites, exclusions, duplicate hints and full-resolution exports
- Project-specific prompts, settings and resumable analysis
- Desktop interface and command-line tools

## Privacy

Photo processing uses the local Ollama endpoint at `127.0.0.1:11434`. Calendar Curator has no photo upload feature. Disable Ollama cloud features before analysis and use a trusted local server. For strict offline use, disconnect networking after installing dependencies and the model.

See the [installation and privacy guide](docs/installation/README.md) for Linux, macOS and Windows instructions.

## Quick start

After installing Python and Ollama, download the local model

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

1. Choose a photo folder and year.
2. Select **Scan**, then optionally **Quick review**.
3. Select **Analyze / Resume** to score photos with Ollama.
4. Browse the shortlist, mark favorites or exclusions, and export your selections.

Original photos remain in place. Projects save results and settings locally. Use **Project** to switch projects and **Help** for the in-app guide.

### Command line

```text
calendar-curator --help
calendar-curator "path/to/photos" --action quick --year 2026
calendar-curator "path/to/photos" --action analyze --quick-limit 30
calendar-curator --action export
```

The CLI and desktop share project data. Stop processing before changing the same project from another interface.

## Development and builds

Run offline tests with

```text
python -m unittest -v tests_local tests_reliability tests_quick tests_choices tests_projects tests_cli tests_prompts tests_gui
```

GitHub Actions tests Linux, macOS and Windows and builds native GUI and CLI packages. Tests use generated images and mocked model calls. See the [installation guide](docs/installation/README.md#build-from-source) for local builds and [release instructions](docs/installation/README.md#releases) for publishing.

## Author

Livila (Jonathan)

## Acknowledgments

Developed with assistance from OpenAI Codex for coding, testing, debugging, and documentation.

## License

Calendar Curator is licensed under [GNU GPLv3](LICENSE) (GPL-3.0-only).
