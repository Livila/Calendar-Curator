import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH)
datas, binaries, hidden = collect_all("pillow_heif")
desktop_data = datas + [(str(root/"assets"/"calendar.png"), "assets"),
                        (str(root/"assets"/"arrows"), "assets/arrows")]
icon = str(root/"assets"/"calendar.ico") if sys.platform == "win32" else None
common = dict(pathex=[str(root)], binaries=binaries, hiddenimports=hidden)

desktop = Analysis([str(root/"app.py")], datas=desktop_data, **common)
worker = Analysis([str(root/"worker.py")], datas=datas, **common)
command = Analysis([str(root/"calendar_curator.py")], datas=datas, **common)

gui = EXE(PYZ(desktop.pure), desktop.scripts, [], exclude_binaries=True, name="CalendarCurator",
          console=False, icon=icon)
worker_exe = EXE(PYZ(worker.pure), worker.scripts, [], exclude_binaries=True, name="calendar-worker",
                 console=True, icon=icon)
cli = EXE(PYZ(command.pure), command.scripts, [], exclude_binaries=True, name="calendar-curator",
          console=True, icon=icon)

# The desktop bundle shares its runtime with the CLI and the background worker.
full = COLLECT(gui, worker_exe, cli, desktop.binaries, desktop.datas, worker.binaries,
               worker.datas, command.binaries, command.datas, name="CalendarCurator")
# The standalone CLI runs the worker in-process and only needs its own dependencies.
desktop_bundle = COLLECT(gui, worker_exe, desktop.binaries, desktop.datas, worker.binaries,
                         worker.datas, name="CalendarCurator-GUI")
cli_bundle = COLLECT(cli, command.binaries, command.datas, name="CalendarCurator-CLI")
if sys.platform == "darwin":
    gui_app_bundle = BUNDLE(desktop_bundle, name="Calendar Curator GUI.app",
                            bundle_identifier="org.calendarcurator.desktop.gui")
    app_bundle = BUNDLE(full, name="Calendar Curator.app",
                        bundle_identifier="org.calendarcurator.desktop")
