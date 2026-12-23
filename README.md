# Calendar Curator

A local desktop and command-line photo selector for personal calendars. Photos, thumbnails, results, settings and logs stay on this computer. The app has no upload or remote API feature.

## Privacy

Run a trusted local Ollama server on 127.0.0.1:11434. Set OLLAMA_NO_CLOUD=1 and restart Ollama before analyzing photos. On Windows, set the user environment variable with PowerShell

    [Environment]::SetEnvironmentVariable("OLLAMA_NO_CLOUD", "1", "User")

Check Ollama's server.log for "Ollama cloud disabled: true". The app checks model metadata before sending previews to the loopback server. For a strict offline guarantee, disconnect networking or block network access for Ollama and the app with your operating system firewall. Download dependencies and the local model separately before going offline.

## Run from source

Install Python 3.10+ and the local dependencies

    py -m pip install -r requirements.txt
    ollama pull qwen3-vl:4b
    py app.py

The default model is qwen3-vl:4b. Choose a photo folder and year, then Scan and Analyze / Resume. Stop interrupts the worker. Completed results are stored in data/calendar.db. The Shortlist shows up to the chosen number per month, omitting likely visual duplicates. Use All photos, Favorites, Excluded or Dates to review for more control. Select a photo for its preview and scoring explanation. Export favorites copies originals to the chosen destination. Originals are never modified.

Scores are cached by file signature and model name. Changing models requires another analysis. Older results without a recorded model are refreshed on the next analysis. Duplicate detection uses a visual hash and can make mistakes. Photos without capture dates use file modification dates and appear in Dates to review.

## Command line

    py calendar_curator.py "C:\Photos" --per-month 5
    py calendar_curator.py --help

The CLI creates a timestamped output folder in the current directory when output is omitted. Its rotating log is in logs/calendar_curator.log. CLI outputs are separate from the desktop database.

## Offline tests

    py -m unittest -v tests_local tests_reliability

Tests use generated images, temporary databases and mocked model calls. No real photos or Ollama requests are required.

## Windows portable build

Install build dependencies in a local environment, then build

    py -m venv --system-site-packages .venv-build
    .\.venv-build\Scripts\python.exe -m pip install -r requirements-build.txt
    .\.venv-build\Scripts\python.exe build_app.py

Launch dist\CalendarCurator\CalendarCurator.exe. Keep the entire folder together, including calendar-worker.exe and _internal. The app writes its data folder beside the executable, so use a writable location. Build separately on each operating system. The Windows build was smoke-tested with a generated HEIC file and an offscreen GUI startup. macOS and Linux runtime builds have not been verified.

## Optional quick review

Click Quick review to score technical image quality locally using brightness, contrast and edge detail. It does not call Ollama. Enable Limit deep analysis to quick-review candidates and choose a candidate count per month (default 30). Then click Analyze / Resume. Only the highest quick-score candidates per month receive the deeper model analysis.

Quick scores cannot judge personal meaning or reliably recognize good composition. Disable the limit to analyze everything, or increase the candidate count if you want broader coverage. Originals remain untouched.

## Project management

Use the Project menu to create, open, save or import local projects. Each project stores its settings, SQLite results and thumbnails in its own folder. Original photos stay where they are and are referenced by their paths.

Changes to settings and review decisions are saved automatically. Save Project saves the current settings immediately. Save Project As copies the project data into a new folder. Import Project copies an existing project into a new folder. Open Project uses an existing folder directly.

Reset Analysis asks for confirmation and clears AI scores, descriptions and model information in the active project. Favorites, exclusions, quick scores and original photos are preserved. Stop any running analysis before switching or resetting.

The existing data folder becomes the default project. If a referenced photo folder has moved, restore its original path before resuming analysis.

Run the project storage test with

    py -m unittest -v tests_projects

## Command-line projects

The CLI shares the desktop project database, settings, quick review, analysis ordering and local Ollama worker. Close or stop desktop processing before resetting or changing the same project from the CLI.

    py calendar_curator.py --help
    py calendar_curator.py "C:\Photos" --project "C:\Projects\Family" --action quick --year 2026
    py calendar_curator.py "C:\Photos" --project "C:\Projects\Family" --action analyze --quick-limit 30
    py calendar_curator.py --project "C:\Projects\Family" --action export "C:\Exports\Calendar"
    py calendar_curator.py --project "C:\Projects\Family" --action review --photo "C:\Photos\photo.heic" --choice favorite

Actions include scan, quick, analyze, export, favorites, review, settings, reset, new, save-as and import. Reset requires --yes. Use --action settings to save supplied settings to the project. Omit --quick-limit to use the saved setting, or pass 0 for unlimited analysis.

## Analysis prompts

Open Settings > Analysis prompt to choose a preset, edit instructions, reset to the default or test one local photo. Saving can preserve existing scores for new-only analysis or clear scores for reanalysis. The model response schema remains fixed. Results retain the model and prompt fingerprint used to produce them.

Select 2–5 photos from the same month and use Settings > Compare selected photos to get a local ranking and explanation. Comparison does not change stored scores.

CLI equivalents include

    py calendar_curator.py --action prompt --prompt-file "instructions.txt"
    py calendar_curator.py --action prompt --prompt-file "instructions.txt" --reanalyze --yes
    py calendar_curator.py --action test-prompt --photo "C:\Photos\sample.heic"
    py calendar_curator.py --action compare --photos "C:\Photos\a.jpg" "C:\Photos\b.jpg"

Use --project to target a specific project. Model calls use the trusted local Ollama server. Testing requires that the local vision model is installed. Comparing images can take longer and consumes more memory than scoring one image.

## GitHub Actions and native packages

The Test workflow runs synthetic offline tests on Windows, Ubuntu and macOS with Python 3.11 and 3.13. Build packages runs the tests, builds on each native operating system, smoke-tests the bundled CLI and HEIC worker, then uploads downloadable workflow artifacts. It also supports manual execution from the Actions tab. No Ollama server or personal photos are needed in CI.

Artifacts are CalendarCurator-Windows.zip, CalendarCurator-Linux.tar.gz and CalendarCurator-macOS.zip. Each contains the desktop app, CLI and worker. Keep the bundle together. macOS packages are not notarized or developer-signed for distribution. Linux builds target the runner's system libraries and should be tested on the intended distribution.

Install the Python distribution locally with `python -m pip install .`. Launch `calendar-curator --help` or `calendar-curator-gui`. Editable development installs use `python -m pip install -e .`.

Build locally with `python build_app.py` after installing requirements.txt and requirements-build.txt. Build on the target operating system. On macOS and Linux packaged projects use the user's application data directory. Windows portable builds use a writable directory beside the executable. CALENDAR_CURATOR_HOME overrides the storage location.

GitHub Actions uses remote runners. Only tracked source and generated test data belong in the repository. The privacy check rejects tracked photo files, databases, logs and certain personal paths. Review your staged files and Git author metadata before pushing. Tagged releases are published by the Release workflow described below.


## Download and release

Download the package for your operating system from a GitHub Release. Extract the entire archive and keep the GUI, CLI, worker and bundled libraries together. Start CalendarCurator on Windows or Linux, or Calendar Curator.app on macOS. The bundled calendar-curator command provides the CLI.

macOS builds are not notarized. Review the source and your organization's security guidance before allowing an unsigned application. Linux packages depend on compatible system libraries.

Install from Python source with `python -m pip install .`. Use a virtual environment to keep dependencies isolated.

### Publishing a release

1. Review tracked files and Git author metadata. Run the tests and privacy check locally.
2. Push the desired commit to GitHub.
3. Create and push a version tag such as `v0.1.0`.
4. The Release workflow builds and tests the native packages, then publishes them with generated release notes and SHA256SUMS.txt.

A tag matching `v*` triggers publication. Check the Actions tab for failures. The release job needs contents-write permission. Verify a downloaded archive against SHA256SUMS.txt using `Get-FileHash -Algorithm SHA256` in PowerShell or `shasum -a 256` on macOS/Linux.

GitHub runners receive tracked source code. Keep personal photos, project databases, prompts containing private information, logs and exports outside the repository. Review .gitignore and staged changes before pushing.

## Weekly and custom-date review

Above Shortlist, choose Month, Week or Custom dates. Weeks start on Monday. Custom dates include both endpoints. These controls filter the review gallery and shortlist; analysis still follows the selected year and its existing settings.

For older projects, run Scan once to populate capture dates. Photos without capture metadata use the file modification date.

The CLI supports equivalent shortlist listing

    py calendar_curator.py --action list --period week --year 2026
    py calendar_curator.py --action list --period range --start-date 2026-03-01 --end-date 2026-03-31

In the gallery, use Previous photo and Next photo to move through previews, including across pages. With the gallery focused, use F to favorite or E to exclude.

## License

Calendar Curator is licensed under the GNU General Public License version 3 (GPL-3.0-only). See [LICENSE](LICENSE) for the full terms.
