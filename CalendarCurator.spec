import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all
root = Path(SPECPATH)
datas, binaries, hidden = collect_all("pillow_heif")
datas += [(str(root/"assets"/"calendar.png"), "assets"), (str(root/"assets"/"arrows"), "assets/arrows")]
icon = str(root/"assets"/"calendar.ico") if sys.platform == "win32" else None
common = dict(pathex=[str(root)], binaries=binaries, datas=datas, hiddenimports=hidden)
a = Analysis([str(root/"app.py")], **common)
b = Analysis([str(root/"worker.py")], **common)
c = Analysis([str(root/"calendar_curator.py")], **common)
gui = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="CalendarCurator",
          console=False, icon=icon)
worker = EXE(PYZ(b.pure), b.scripts, [], exclude_binaries=True, name="calendar-worker",
             console=True, icon=icon)
cli = EXE(PYZ(c.pure), c.scripts, [], exclude_binaries=True, name="calendar-curator",
          console=True, icon=icon)
bundle = COLLECT(gui, worker, cli, a.binaries, a.datas, b.binaries, b.datas,
                 c.binaries, c.datas, name="CalendarCurator")
if sys.platform == "darwin":
    app_bundle = BUNDLE(bundle, name="Calendar Curator.app",
                        bundle_identifier="org.calendarcurator.desktop")
