# Calendar Curator

Python 3.10+ and a locally installed Ollama with the local qwen3-vl:4b model are required. HEIC decoding uses pillow-heif.

From this folder, install dependencies and start:

    py -m pip install -r requirements.txt
    py app.py

For an offline computer, install dependencies from a trusted local wheel directory with pip --no-index --find-links PATH -r requirements.txt. Model and package acquisition must happen separately without sharing photos.

The app connects only to 127.0.0.1:11434 and checks local model metadata before sending previews. Configure your Ollama server with OLLAMA_NO_CLOUD=1 and restart it before analysis for server-side protection. The app does not control the separately installed server. Keep that server local and trusted. No photo uploads are implemented.

Choose a folder, select the year, Scan, then Analyze / Resume. Stop interrupts the app's worker. Completed results are stored in data/calendar.db. Select a row to preview it, mark favorites, and export copies. Originals are never modified. The standalone calendar_curator.py is an earlier prototype and should not be used for privacy-sensitive work until separately reviewed.

This first version uses a list and preview. It has not yet been tested with your Ollama installation or HEIC photos.

## Monthly review and tests

After scanning, use the month selector and ranked thumbnail gallery. Filter favorites or excluded photos and use Previous / Next to page through results. Select a photo for a larger preview. Export favorites copies originals into month folders.

Run offline tests with:

    py -m unittest -v tests_local

These tests generate temporary images, including HEIC, and mock model calls. They do not contact Ollama. A working Python installation with the requirements is needed.

For real analysis, ensure Ollama is configured with OLLAMA_NO_CLOUD=1 and restarted, and that qwen3-vl:4b is installed locally. The app checks model metadata and sends previews only to the loopback address. For a strict offline environment, disconnect networking or apply an OS firewall rule to Ollama and the app before analysis. The old calendar_curator.py prototype is not part of this interface and has not been hardened for privacy.

The new gallery, stop/resume flow and HEIC tests have not been runtime-verified in this environment because Python could not be launched. No real photos were processed.

