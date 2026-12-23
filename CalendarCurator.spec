import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all
root = Path(SPECPATH)
datas, binaries, hidden = collect_all("pillow_heif")
datas += [(str(root/"assets"/"calendar.png"), "assets")]
icon = str(root/"assets"/"calendar.ico") if sys.platform == "win32" else None
common = dict(pathex=[str(root)], binaries=binaries, datas=datas, hiddenimports=hidden)
a = Analysis([str(root/"app.py")], **common)
b = Analysis([str(root/"worker.py")], **common)
gui = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="CalendarCurator",
          console=False, icon=icon)
worker = EXE(PYZ(b.pure), b.scripts, [], exclude_binaries=True, name="calendar-worker",
             console=True, icon=icon)
bundle = COLLECT(gui, worker, a.binaries, a.datas, b.binaries, b.datas, name="CalendarCurator")
