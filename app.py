from collections import deque
from contextlib import contextmanager
import json
import sqlite3
import sys
import subprocess
from pathlib import Path
from PySide6.QtCore import QProcess, QTimer, Qt, QSettings
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtWidgets import QCheckBox
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QFileDialog,QSpinBox,QComboBox,QListWidget,QListWidgetItem,QMessageBox,QProgressBar)
import pillow_heif
from PIL import Image, ImageOps
from worker import thumbnail_path, near_duplicate, DEFAULT_MODEL, connect as initialize_database
pillow_heif.register_heif_opener()
BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent

def worker_command(arguments):
    if getattr(sys, "frozen", False):
        name = "calendar-worker.exe" if sys.platform == "win32" else "calendar-worker"
        return str(BASE / name), list(arguments)
    return sys.executable, [str(BASE / "worker.py"), *arguments]

class Window(QWidget):
    def __init__(self):
        super().__init__()
        (BASE / "data").mkdir(exist_ok=True)
        self.settings = QSettings(str(BASE / "data" / "settings.ini"), QSettings.IniFormat)
        icon_root = Path(getattr(sys, "_MEIPASS", BASE))
        self.setWindowIcon(QIcon(str(icon_root / "assets" / "calendar.png")))
        self.setWindowTitle("Calendar Curator")
        self.resize(1000,700)
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self.output)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(lambda e: self.status.setText(self.proc.errorString()))
        self.active_image = None
        self.last_seconds = 0
        self.timings = deque(maxlen=20)
        self.pending = None
        self.analyzed = 0
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self.update_elapsed)
        self.stopping = False
        self.last_error = ""
        self.buf = ""
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Choose your photo folder")
        self.folder.setText(self.settings.value("folder", "", type=str))
        row.addWidget(self.folder)
        browse = QPushButton("Browse")
        browse.setToolTip("Choose the local folder containing your photos, including subfolders.")
        browse.clicked.connect(self.browse)
        row.addWidget(browse)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.year = QSpinBox()
        self.year.setRange(1900,2100)
        self.year.setValue(self.settings.value("year", 2026, type=int))
        row.addWidget(QLabel("Year"))
        row.addWidget(self.year)
        self.buttons = []
        for label, mode in [("Scan","scan"),("Quick review","quick"),("Analyze / Resume","analyze")]:
            b = QPushButton(label)
            b.setToolTip({
                "scan": "Find photos for the selected year and create local thumbnails.",
                "quick": "Rank photos locally by brightness, contrast and edge detail. No Ollama request.",
                "analyze": "Ask local Ollama to score photos. Previously completed results are reused."
            }[mode])
            b.clicked.connect(lambda checked=False,m=mode: self.start(m))
            row.addWidget(b)
            self.buttons.append(b)
        stop = QPushButton("Stop")
        stop.setToolTip("Stop the worker. Completed results are saved for resuming.")
        stop.clicked.connect(self.stop)
        row.addWidget(stop)
        layout.addLayout(row)
        quickrow = QHBoxLayout()
        self.use_quick = QCheckBox("Limit deep analysis to quick-review candidates")
        self.use_quick.setToolTip("Run Quick review first. Only the highest quick-score candidates receive deep analysis.")
        self.use_quick.setChecked(self.settings.value("use_quick", False, type=bool))
        quickrow.addWidget(self.use_quick)
        self.quick_limit = QSpinBox()
        self.quick_limit.setRange(1, 1000)
        self.quick_limit.setValue(self.settings.value("quick_limit", 30, type=int))
        quickrow.addWidget(QLabel("Candidates per month"))
        quickrow.addWidget(self.quick_limit)
        quickrow.addStretch()
        layout.addLayout(quickrow)
        modelrow = QHBoxLayout()
        modelrow.addWidget(QLabel("Local model"))
        self.model = QComboBox()
        self.model.addItem(DEFAULT_MODEL)
        saved_model = self.settings.value("model", DEFAULT_MODEL, type=str)
        if saved_model and "cloud" not in saved_model.lower() and saved_model != DEFAULT_MODEL:
            self.model.addItem(saved_model)
            self.model.setCurrentText(saved_model)
        modelrow.addWidget(self.model)
        refresh = QPushButton("Check local models")
        refresh.setToolTip("Check the local Ollama server and list installed models.")
        refresh.clicked.connect(self.check_models)
        modelrow.addWidget(refresh)
        layout.addLayout(modelrow)
        self.progress = QProgressBar()
        self.progress.setRange(0,100)
        layout.addWidget(self.progress)
        self.count_label = QLabel("Processed 0 · Remaining — · 0%")
        layout.addWidget(self.count_label)
        self.eta_label = QLabel("Estimated time remaining —")
        layout.addWidget(self.eta_label)
        self.average_label = QLabel("Average time per image —")
        layout.addWidget(self.average_label)
        self.status = QLabel("Ready · Local model: qwen3-vl:4b")
        layout.addWidget(self.status)
        self.month = QComboBox()
        self.month.currentIndexChanged.connect(self.reset_page)
        layout.addWidget(self.month)
        self.page = 0
        self.filter = QComboBox()
        self.filter.addItems(["Shortlist", "All photos", "Favorites", "Excluded", "Dates to review"])
        self.filter.currentIndexChanged.connect(self.reset_page)
        filters = QHBoxLayout()
        filters.addWidget(self.filter)
        filters.addWidget(QLabel("Shortlist per month"))
        self.limit = QSpinBox()
        self.limit.setRange(1, 100)
        self.limit.setValue(self.settings.value("limit", 5, type=int))
        self.limit.valueChanged.connect(self.reset_page)
        filters.addWidget(self.limit)
        filters.addStretch()
        layout.addLayout(filters)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(150,110))
        self.list.setWordWrap(True)
        self.list.currentItemChanged.connect(self.preview)
        layout.addWidget(self.list,2)
        pager = QHBoxLayout()
        for label, delta in [("Previous", -1), ("Next", 1)]:
            b = QPushButton(label)
            b.clicked.connect(lambda checked=False,d=delta: self.turn_page(d))
            pager.addWidget(b)
        self.page_label = QLabel("")
        pager.addWidget(self.page_label)
        layout.addLayout(pager)
        self.photo = QLabel("Select a photo to preview")
        self.photo.setAlignment(Qt.AlignCenter)
        self.photo.setMinimumHeight(160)
        layout.addWidget(self.photo,2)
        self.details = QLabel("")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        row = QHBoxLayout()
        for label, choice in [("Favorite",1),("Exclude",-1),("Clear choice",0)]:
            b = QPushButton(label)
            b.setToolTip({"Favorite": "Mark this photo for export.",
                          "Exclude": "Hide this photo from the shortlist.",
                          "Clear choice": "Remove the favorite or exclusion mark."}[label])
            b.clicked.connect(lambda checked=False,c=choice: self.choose(c))
            row.addWidget(b)
        help_button = QPushButton("Help")
        help_button.setToolTip("Open the step-by-step guide.")
        help_button.clicked.connect(self.show_help)
        row.addWidget(help_button)
        export = QPushButton("Export favorites")
        export.setToolTip("Copy your favorite original photos into monthly folders.")
        export.clicked.connect(lambda: self.export(False))
        row.addWidget(export)
        combined = QPushButton("Export shortlist + favorites")
        combined.setToolTip("Copy current monthly shortlists and all favorites, including unscored favorites.")
        combined.clicked.connect(lambda: self.export(True))
        row.addWidget(combined)
        close = QPushButton("Exit")
        close.clicked.connect(self.close)
        row.addWidget(close)
        layout.addLayout(row)
        if (BASE / 'data' / 'calendar.db').exists():
            initialize_database().close()
        self.reload()

    @contextmanager
    def db(self):
        db = sqlite3.connect(BASE / "data" / "calendar.db", timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def show_help(self):
        QMessageBox.information(self, "Calendar Curator Help", """
<h2>Getting started</h2>
<ol>
<li>Choose your local photo folder with <b>Browse</b> and set the year.</li>
<li>Start Ollama locally. Use <b>Check local models</b> to confirm your model is available. The default is qwen3-vl:4b.</li>
<li>Click <b>Scan</b> to find photos and create thumbnails.</li>
<li>Optionally click <b>Quick review</b>. Enable the candidate limit and choose how many photos per month to analyze deeply.</li>
<li>Click <b>Analyze / Resume</b>. Watch the progress, average time and estimate. <b>Stop</b> saves completed results.</li>
<li>Choose a month and browse the <b>Shortlist</b>. Use <b>All photos</b> to see alternatives. Mark favorites or exclude photos.</li>
<li>Click <b>Export favorites</b> to copy the originals into monthly folders.</li>
</ol>
<p><b>Privacy</b> Keep Ollama cloud disabled and use a trusted local server. Quick review runs locally. For strict offline use, disconnect networking.</p>
<p>Hover over buttons for a short explanation.</p>
""")

    def check_models(self):
        if getattr(self, "model_check", None) and self.model_check.state() != QProcess.NotRunning:
            return
        self.model_check = QProcess(self)
        self.model_check.finished.connect(self.models_ready)
        self.model_check.start(*worker_command(["--models"]))
        self.status.setText("Checking local Ollama…")

    def models_ready(self, code, status):
        try:
            result = json.loads(bytes(self.model_check.readAllStandardOutput()).decode("utf-8"))
            if "error" in result: raise RuntimeError(result["error"])
            current = self.model.currentText()
            self.model.clear()
            names = list(dict.fromkeys([DEFAULT_MODEL] + result["models"]))
            self.model.addItems(names)
            self.model.setCurrentText(current if current in names else DEFAULT_MODEL)
            self.status.setText("Local Ollama reachable. Models checked again before analysis.")
        except Exception as exc:
            self.status.setText("Local Ollama check failed: " + str(exc))

    def browse(self):
        p = QFileDialog.getExistingDirectory(self,"Photo folder")
        if p: self.folder.setText(p)

    def start(self, mode):
        if self.proc.state() != QProcess.NotRunning: return
        if not Path(self.folder.text()).is_dir() or not self.folder.text():
            self.status.setText("Choose an existing folder first")
            return
        self.stopping = False
        self.last_error = ""
        self.buf = ""
        self.count = 0
        self.stopping = False
        self.last_error = ""
        self.proc.start(*worker_command([self.folder.text(), str(self.year.value()), mode, self.model.currentText(),
                                         str(self.quick_limit.value() if self.use_quick.isChecked() else 0)]))
        self.progress.setRange(0,0)
        self.count_label.setText("Counting photos…")
        self.timings.clear()
        self.average_label.setText("Average time per image —")
        self.pending = None
        self.analyzed = 0
        self.eta_label.setText("Estimated time remaining — calculating")
        self.status.setText("Working…")
        for b in self.buttons: b.setEnabled(False)

    def output(self):
        self.buf += bytes(self.proc.readAllStandardOutput()).decode("utf-8",errors="replace")
        while "\n" in self.buf:
            line,self.buf = self.buf.split("\n",1)
            try:
                event = json.loads(line)
                if event.get("phase") == "counting":
                    self.count_label.setText("Counting photos…")
                elif event.get("phase") == "count":
                    if event.get("pending") is not None:
                        self.pending = event["pending"]
                        if event.get("pass_type") == "quick":
                            self.pending = self.pending + self.analyzed
                        self.update_eta()
                    self.progress.setRange(0,100)
                    self.progress.setValue(event["percent"])
                    self.count_label.setText(
                        f"Processed {event['processed']} / {event['total']} · "
                        f"Remaining {event['remaining']} · {event['percent']}%" +
                        (f" · Failed {event['failed']}" if event.get("failed") else ""))
                elif event.get("phase") == "quick_finished":
                    self.status.setText("Quick review complete.")
                elif event.get("phase") == "analyzing":
                    import time
                    self.active_image = (event["file"], time.monotonic())
                    self.clock.start()
                    self.update_elapsed()
                elif event.get("phase") == "quick_analyzed":
                    self.last_seconds = event["seconds"]
                    self.timings.append(self.last_seconds)
                    self.analyzed += 1
                    average = sum(self.timings) / len(self.timings)
                    self.average_label.setText(
                        f"Average time per quick image {average:.3f}s · last {len(self.timings)}")
                    self.update_eta()
                elif event.get("phase") == "analyzed":
                    self.clock.stop()
                    self.active_image = None
                    self.last_seconds = event["seconds"]
                    self.timings.append(self.last_seconds)
                    average = sum(self.timings) / len(self.timings)
                    self.average_label.setText(
                        f"Average time per image {average:.1f}s · last {len(self.timings)} analyzed")
                    self.analyzed += 1
                    self.update_eta()
                elif "error" in event:
                    self.clock.stop()
                    self.active_image = None
                    self.last_error = event["error"]
                    self.status.setText(self.last_error)
                else:
                    self.count += 1
                    self.status.setText(f"Processed {self.count}: {Path(event['progress']).name} · last analysis {self.last_seconds:.1f}s")
            except (ValueError, KeyError): pass

    def update_eta(self):
        if self.pending is None:
            self.eta_label.setText("Estimated time remaining —")
            return
        left = max(0, self.pending - self.analyzed)
        if not left:
            self.eta_label.setText("Estimated time remaining 00:00:00")
            return
        if not self.timings:
            self.eta_label.setText("Estimated time remaining — measuring first photo")
            return
        import time
        average = sum(self.timings) / len(self.timings)
        seconds = average * left
        if self.active_image:
            seconds -= min(time.monotonic() - self.active_image[1], average * 0.9)
        seconds = max(0, round(seconds))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        self.eta_label.setText(f"Estimated time remaining {hours:02d}:{minutes:02d}:{seconds:02d}")

    def update_elapsed(self):
        if self.active_image:
            import time
            name, started = self.active_image
            elapsed = int(time.monotonic() - started)
            self.status.setText(f"Analyzing {name} · {elapsed // 60:02d}:{elapsed % 60:02d} elapsed")
            self.update_eta()

    def stop(self):
        if self.proc.state() != QProcess.NotRunning:
            self.stopping = True
            self.status.setText("Stopping worker…")
            self.proc.terminate()
            QTimer.singleShot(800,self.force_stop)

    def force_stop(self):
        if self.stopping and self.proc.state() != QProcess.NotRunning:
            self.proc.kill()

    def finished(self,*args):
        self.clock.stop()
        self.active_image = None
        if self.stopping or self.last_error:
            self.eta_label.setText("Estimated time remaining — stopped")
        self.progress.setRange(0,100)
        if self.stopping or not args or args[0] != 0:
            self.status.setText("Stopped")
        for b in self.buttons: b.setEnabled(True)
        message = "Stopped. Completed results saved." if self.stopping else "Worker finished."
        if self.last_error: message += " Last error: " + self.last_error
        self.status.setText(message)
        self.stopping = False
        self.reload()
    def reload(self):
        if not (BASE/"data"/"calendar.db").exists(): return
        with self.db() as db:
            months = [r[0] for r in db.execute("SELECT DISTINCT month FROM photos ORDER BY month")]
        self.month.blockSignals(True)
        self.month.clear()
        self.month.addItems(months)
        self.month.blockSignals(False)
        self.page = 0
        self.gallery()

    def reset_page(self, *args):
        self.page = 0
        self.gallery()

    def turn_page(self, delta):
        self.page = max(0, min(self.page + delta, max(0, (self.total-1)//100)))
        self.gallery()

    def gallery(self, *args):
        self.list.clear()
        self.total = 0
        if not self.month.currentText(): return
        mode = self.filter.currentIndex()
        month = self.month.currentText()
        with self.db() as db:
            if mode == 0:
                candidates = db.execute(
                    "SELECT path,stamp,score,choice,fingerprint FROM photos WHERE month=? "
                    "AND score IS NOT NULL AND choice != -1 ORDER BY score DESC, path", (month,)).fetchall()
                selected = []
                for row in candidates:
                    if any(near_duplicate(row[4], other[4]) for other in selected):
                        continue
                    selected.append(row)
                    if len(selected) >= self.limit.value(): break
                self.total = len(selected)
                self.page = min(self.page, max(0,(self.total-1)//100))
                rows = [r[:4] for r in selected[self.page*100:(self.page+1)*100]]
            else:
                condition = {1:"", 2:" AND choice=1", 3:" AND choice=-1",
                             4:" AND date_source='Modified'"}[mode]
                query = " FROM photos WHERE month=?" + condition
                self.total = db.execute("SELECT COUNT(*)" + query, (month,)).fetchone()[0]
                self.page = min(self.page, max(0,(self.total-1)//100))
                rows = db.execute("SELECT path,stamp,score,choice" + query +
                                  " ORDER BY score DESC, path LIMIT 100 OFFSET ?",
                                  (month,self.page*100)).fetchall()
        self.page_label.setText(f"Page {self.page+1} · {self.total} photos" +
                                (" · Analyze to populate shortlist" if mode == 0 and not self.total else ""))
        for path,signature,score,choice in rows:
            mark = {1:"★ ",-1:"Excluded · ",0:""}[choice]
            item = QListWidgetItem(f"{mark}{score if score is not None else '–'}/10  {Path(path).name}")
            item.setData(Qt.UserRole,path)
            thumb = thumbnail_path(path, signature)
            if thumb.exists(): item.setIcon(QIcon(str(thumb)))
            self.list.addItem(item)
    def preview(self,item,previous=None):
        if not item: return
        with self.db() as db:
            details = db.execute("SELECT description,reason,date_source FROM photos WHERE path=?",
                                 (item.data(Qt.UserRole),)).fetchone()
        if details:
            warning = "Capture date missing — using file modified date" if details[2] == "Modified" else ""
            self.details.setText(" · ".join(v for v in (*details[:2], warning) if v))
        else:
            self.details.clear()
        try:
            with Image.open(item.data(Qt.UserRole)) as im:
                im.thumbnail((1200,800))
                im = ImageOps.exif_transpose(im).convert("RGB")
                import io
                b = io.BytesIO()
                im.save(b,"PNG")
                pix = QPixmap()
                pix.loadFromData(b.getvalue())
                self.photo.setPixmap(pix.scaled(self.photo.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
        except Exception as e: self.status.setText(str(e))

    def choose(self,c):
        item = self.list.currentItem()
        if not item: return
        path = item.data(Qt.UserRole)
        with self.db() as db: db.execute("UPDATE photos SET choice=? WHERE path=?",(c,path))
        self.gallery()

    def export(self, include_shortlist=False):
        import shutil
        dest = QFileDialog.getExistingDirectory(self,"Export destination")
        if not dest: return
        with self.db() as db:
            rows = db.execute("SELECT path,month FROM photos WHERE choice=1").fetchall()
            if include_shortlist:
                months = [r[0] for r in db.execute("SELECT DISTINCT month FROM photos")]
                for month in months:
                    candidates = db.execute(
                        "SELECT path,stamp,score,choice,fingerprint FROM photos WHERE month=? "
                        "AND score IS NOT NULL AND choice != -1 ORDER BY score DESC,path", (month,)).fetchall()
                    selected = []
                    for item in candidates:
                        from worker import near_duplicate
                        if any(near_duplicate(item[4], other[4]) for other in selected): continue
                        selected.append(item)
                        if len(selected) >= self.limit.value(): break
                    rows.extend((item[0],month) for item in selected)
        rows = list(dict.fromkeys(rows))
        for path,month in rows:
            if not Path(path).is_file():
                continue
            folder = Path(dest)/month
            folder.mkdir(exist_ok=True)
            target = folder/Path(path).name
            i = 1
            while target.exists():
                target = folder/f"{Path(path).stem}_{i}{Path(path).suffix}"
                i += 1
            shutil.copy2(path,target)
        self.status.setText(f"Exported {len(rows)} favorites")

    def closeEvent(self,event):
        self.settings.setValue("use_quick", self.use_quick.isChecked())
        self.settings.setValue("quick_limit", self.quick_limit.value())
        self.settings.setValue("year", self.year.value())
        self.settings.setValue("folder", self.folder.text())
        self.settings.setValue("limit", self.limit.value())
        self.settings.setValue("model", self.model.currentText() or DEFAULT_MODEL)
        self.settings.sync()
        if self.proc.state() != QProcess.NotRunning:
            self.proc.terminate()
            if not self.proc.waitForFinished(500):
                self.proc.kill()
                self.proc.waitForFinished(1000)
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Window()
    w.show()
    sys.exit(app.exec())


