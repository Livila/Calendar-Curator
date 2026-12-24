import sys
import re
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

# The desktop uses Qt Widgets, Core and Gui. It does not use PDF, QML,
# Qt Quick or the virtual keyboard. Their plugins otherwise pull in those
# runtimes through PyInstaller's Qt plugin collection.
unused_qt_runtime = re.compile(
    r"^(?:lib)?Qt(?:6)?(?:Pdf|Qml|Quick|VirtualKeyboard)[a-z0-9_]*(?:\.|$)",
    re.IGNORECASE,
)

def keep_qt_component(entry):
    destination = entry[0].replace(chr(92), "/")
    parts = destination.split("/")
    lowered = destination.lower()
    if any(unused_qt_runtime.match(part) for part in parts):
        return False
    if "pyside6/" in lowered and any(part.lower() in ("translations", "qml", "qmltooling") for part in parts):
        return False
    if "pyside6/" in lowered and any(
        part.lower().startswith(("qpdf.", "libqpdf.", "qtvirtualkeyboardplugin.", "libqtvirtualkeyboardplugin."))
        for part in parts
    ):
        return False
    return True

for analysis in (desktop, worker, command):
    analysis.binaries = [entry for entry in analysis.binaries if keep_qt_component(entry)]
    analysis.datas = [entry for entry in analysis.datas if keep_qt_component(entry)]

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
