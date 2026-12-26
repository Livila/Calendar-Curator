from collections import deque
from contextlib import contextmanager
import json
import sqlite3
from duration_format import format_duration
from platform_paths import data_base
import os
import sys
import worker
import project_store
import selection
import appearance
from app_version import __version__
from prompt_dialog import PromptDialog
import subprocess
from pathlib import Path
from PySide6.QtCore import QDate, QSize, QEvent
from PySide6.QtCore import QProcess, QTimer, Qt, QSettings
from PySide6.QtGui import QPixmap, QIcon, QShortcut, QKeySequence, QActionGroup
from PySide6.QtWidgets import (QSizePolicy, QDateEdit, QCheckBox, QMenuBar, QInputDialog, QSplitter, QToolButton, QStackedWidget, QScrollArea, QFrame, QGridLayout)
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QFileDialog,QSpinBox,QComboBox,QListWidget,QListWidgetItem,QMessageBox,QProgressBar)
from gallery_images import ImageQueue, Photo
from worker import DEFAULT_MODEL, connect as initialize_database
BASE = data_base(__file__)

def worker_command(arguments):
    if getattr(sys, "frozen", False):
        name = "calendar-worker.exe" if sys.platform == "win32" else "calendar-worker"
        return str(Path(sys.executable).resolve().parent / name), list(arguments)
    return sys.executable, ["-m", "worker", *arguments]

class PhotoPreview(QLabel):
    """Fit the original preview to the available space whenever it changes."""
    def __init__(self):
        super().__init__("Select a photo to preview")
        self.source = QPixmap()
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(120, 120)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def set_image(self, pix):
        self.source = pix
        self.fit_image()

    def clear_image(self, message="Select a photo to preview"):
        self.source = QPixmap()
        self.setText(message)

    def loading(self, icon):
        self.clear_image("Loading preview…")
        if icon is not None:
            # Keep source empty until the full preview arrives.
            self.setPixmap(icon.pixmap(240, 180))

    def fit_image(self):
        if not self.source.isNull():
            self.setPixmap(self.source.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_image()


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("mainWindow")
        self.appearance_settings = QSettings(str(Path(BASE) / "data" / "appearance.ini"), QSettings.IniFormat)
        self.appearance_mode = self.appearance_settings.value("mode", "System", type=str)
        if self.appearance_mode not in appearance.MODES:
            self.appearance_mode = "System"
        warnings = []
        self.project_dir = project_store.active_project(BASE, warnings.append)
        self.configure_project(self.project_dir)
        icon_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        self.setWindowIcon(QIcon(str(icon_root / "assets" / "calendar.png")))
        self.setWindowTitle("Calendar Curator")
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self.output)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.process_error)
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
        self.unavailable = 0
        self.buf = ""
        self.resize(1120, 760)
        self.setMinimumSize(720, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 14)
        layout.setSpacing(10)
        self.menu = QMenuBar(self)
        project = self.menu.addMenu("Project")
        for label, action in [
            ("New Project", self.new_project), ("Open Project", self.open_project),
            ("Save Project", self.save_project), ("Save Project As", self.save_as),
            ("Import Project", self.import_project), ("Reset Analysis", self.reset_analysis)
        ]:
            project.addAction(label).triggered.connect(action)
        project.addSeparator()
        project.addAction("Exit").triggered.connect(self.close)
        settings_menu = self.menu.addMenu("Settings")
        appearance_menu = settings_menu.addMenu("Appearance")
        self.appearance_group = QActionGroup(self)
        self.appearance_group.setExclusive(True)
        for mode in appearance.MODES:
            action = appearance_menu.addAction(mode)
            action.setCheckable(True)
            action.setChecked(mode == self.appearance_mode)
            self.appearance_group.addAction(action)
            action.triggered.connect(lambda checked=False, m=mode: self.set_appearance(m))
        settings_menu.addAction("Analysis prompt").triggered.connect(self.edit_prompt)
        review_menu = self.menu.addMenu("Review")
        review_menu.addAction("Compare selected photos").triggered.connect(self.compare_selected)
        export_menu = self.menu.addMenu("Export")
        export_menu.addAction("Export favorites").triggered.connect(lambda: self.export(False))
        export_menu.addAction("Export shortlist + favorites").triggered.connect(lambda: self.export(True))
        help_menu = self.menu.addMenu("Help")
        help_menu.addAction("Getting started").triggered.connect(self.show_help)
        help_menu.addAction("About Calendar Curator").triggered.connect(self.show_about)
        layout.setMenuBar(self.menu)

        heading = QLabel("Calendar Curator")
        heading.setObjectName("heading")
        self.heading = heading
        layout.addWidget(heading)
        subtitle = QLabel("Choose a folder, analyze locally, and review your calendar photos.")
        subtitle.setObjectName("muted")
        self.subtitle = subtitle
        layout.addWidget(subtitle)

        setup = QFrame()
        setup.setObjectName("panel")
        setup_layout = QVBoxLayout(setup)
        setup_layout.setContentsMargins(12, 10, 12, 10)
        setup_layout.setSpacing(8)
        row = QHBoxLayout()
        row.addWidget(QLabel("Photo folder"))
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Choose your photo folder")
        self.folder.setText(self.settings.value("folder", "", type=str))
        row.addWidget(self.folder, 1)
        self.browse_button = browse = QPushButton("Browse…")
        browse.setToolTip("Choose the local folder containing your photos, including subfolders.")
        browse.clicked.connect(self.browse)
        row.addWidget(browse)
        row.addWidget(QLabel("Year"))
        self.year = QSpinBox()
        self.year.setRange(1900, 2100)
        self.year.setValue(self.settings.value("year", QDate.currentDate().year(), type=int))
        row.addWidget(self.year)
        setup_layout.addLayout(row)

        actions = QHBoxLayout()
        self.buttons = []
        for label, mode in [("Scan folder", "scan"), ("Quick review", "quick"), ("Analyze / Resume", "analyze")]:
            button = QPushButton(label)
            button.setToolTip({
                "scan": "Find photos for the selected year and create local thumbnails.",
                "quick": "Rank photos locally by brightness, contrast and edge detail.",
                "analyze": "Ask local Ollama to score photos. Previously completed results are reused."
            }[mode])
            if mode == "analyze": button.setObjectName("primary")
            button.clicked.connect(lambda checked=False, m=mode: self.start(m))
            actions.addWidget(button)
            self.buttons.append(button)
        self.stop_button = stop = QPushButton("Stop")
        stop.setEnabled(False)
        stop.setToolTip("Stop the worker. Completed results are saved for resuming.")
        stop.clicked.connect(self.stop)
        actions.addWidget(stop)
        actions.addStretch()
        self.options_toggle = QToolButton()
        self.options_toggle.setText("Analysis options")
        self.options_toggle.setCheckable(True)
        self.options_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.options_toggle.setArrowType(Qt.RightArrow)
        actions.addWidget(self.options_toggle)
        setup_layout.addLayout(actions)

        self.options_panel = QWidget()
        options = QGridLayout(self.options_panel)
        options.setContentsMargins(0, 4, 0, 0)
        options.addWidget(QLabel("Local model"), 0, 0)
        self.model = QComboBox()
        self.model.addItem(DEFAULT_MODEL)
        saved_model = self.settings.value("model", DEFAULT_MODEL, type=str)
        if saved_model and "cloud" not in saved_model.lower() and saved_model != DEFAULT_MODEL:
            self.model.addItem(saved_model)
            self.model.setCurrentText(saved_model)
        options.addWidget(self.model, 0, 1)
        refresh = QPushButton("Check local models")
        refresh.setToolTip("Check the local Ollama server and list installed models.")
        refresh.clicked.connect(self.check_models)
        options.addWidget(refresh, 0, 2)
        self.use_quick = QCheckBox("Limit deep analysis to quick-review candidates")
        self.use_quick.setToolTip("Run Quick review first. Only the highest quick-score candidates receive deep analysis.")
        self.use_quick.setChecked(self.settings.value("use_quick", False, type=bool))
        options.addWidget(self.use_quick, 1, 0, 1, 2)
        self.quick_limit = QSpinBox()
        self.quick_limit.setRange(1, 1000)
        self.quick_limit.setValue(self.settings.value("quick_limit", 30, type=int))
        limit_row = QHBoxLayout()
        limit_row.addWidget(QLabel("Candidates per month"))
        limit_row.addWidget(self.quick_limit)
        options.addLayout(limit_row, 1, 2)
        options.setColumnStretch(1, 1)
        self.use_quick.toggled.connect(self.quick_limit.setEnabled)
        self.quick_limit.setEnabled(self.use_quick.isChecked())
        self.options_panel.hide()
        self.options_toggle.toggled.connect(self.toggle_options)
        setup_layout.addWidget(self.options_panel)
        layout.addWidget(setup)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(7)
        layout.addWidget(self.progress)
        self.count_label = QLabel("Processed 0 · Remaining — · 0%")
        self.eta_label = QLabel("Estimated time remaining —")
        self.average_label = QLabel("Average time per image —")
        stats = QHBoxLayout()
        for label in (self.count_label, self.eta_label, self.average_label):
            label.setObjectName("muted")
            stats.addWidget(label)
        stats.addStretch()
        layout.addLayout(stats)
        self.status = QLabel("Ready · Local model: " + self.model.currentText())
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress.hide()
        for label in (self.count_label, self.eta_label, self.average_label): label.hide()

        review_heading = QLabel("Photo review")
        review_heading.setObjectName("section")
        self.review_heading = review_heading
        layout.addWidget(review_heading)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("Review by"))
        self.period = QComboBox()
        self.period.addItems(["Month", "Week", "Custom dates"])
        self.period.setToolTip("Group photos by month, week, or an inclusive date range.")
        filters.addWidget(self.period)
        self.month = QComboBox()
        self.month.currentIndexChanged.connect(self.reset_page)
        filters.addWidget(self.month)
        self.start_date = QDateEdit(QDate(self.year.value(), 1, 1))
        self.end_date = QDateEdit(QDate(self.year.value(), 12, 31))
        self.date_labels = []
        for label, field in [("From", self.start_date), ("To", self.end_date)]:
            field.setCalendarPopup(True)
            field.setDisplayFormat("yyyy-MM-dd")
            caption = QLabel(label)
            caption.hide()
            self.date_labels.append(caption)
            filters.addWidget(caption)
            filters.addWidget(field)
            field.hide()
        self.start_date.dateChanged.connect(self.reset_page)
        self.end_date.dateChanged.connect(self.reset_page)
        self.year.valueChanged.connect(self.change_year)
        self.period.currentIndexChanged.connect(self.change_period)
        self.page = 0
        self.total = 0
        self.filter = QComboBox()
        self.filter.addItems(["Shortlist", "All photos", "Favorites", "Excluded", "Dates to review"])
        self.filter.currentIndexChanged.connect(self.reset_page)
        self.filter.setToolTip("Switch between ranked photos, all photos, favorites, exclusions and dates to review.")
        filters.addWidget(self.filter)
        filters.addStretch()
        self.limit_label = QLabel("Shortlist size")
        filters.addWidget(self.limit_label)
        self.limit = QSpinBox()
        self.limit.setRange(1, 100)
        self.limit.setValue(self.settings.value("limit", 5, type=int))
        self.limit.valueChanged.connect(self.reset_page)
        filters.addWidget(self.limit)
        layout.addLayout(filters)

        splitter = QSplitter(Qt.Horizontal)
        gallery_panel = QWidget()
        gallery_layout = QVBoxLayout(gallery_panel)
        gallery_layout.setContentsMargins(0, 0, 6, 0)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setIconSize(QSize(150, 110))
        self.list.setWordWrap(True)
        self.thumbnails = ImageQueue(self, 16 * 1024 * 1024)
        self.thumbnails.ready.connect(self.thumbnail_ready)
        self.thumbnail_items = {}
        placeholder = QPixmap(self.list.iconSize())
        placeholder.fill(Qt.transparent)
        self.placeholder = QIcon(placeholder)
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.currentItemChanged.connect(self.preview)
        self.review_shortcuts = []
        for key, choice in [("F", 1), ("E", -1)]:
            shortcut = QShortcut(QKeySequence(key), self.list)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(lambda c=choice: self.choose(c))
            self.review_shortcuts.append(shortcut)
        self.gallery_stack = QStackedWidget()
        self.gallery_stack.addWidget(self.list)
        self.empty = QLabel("No photos to show yet.\nChoose a folder and scan it to begin.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setObjectName("muted")
        self.gallery_stack.addWidget(self.empty)
        gallery_layout.addWidget(self.gallery_stack, 1)
        pager = QHBoxLayout()
        self.prev_page = QPushButton("Previous page")
        self.next_page = QPushButton("Next page")
        self.prev_page.clicked.connect(lambda: self.turn_page(-1))
        self.next_page.clicked.connect(lambda: self.turn_page(1))
        pager.addWidget(self.prev_page)
        self.page_label = QLabel("No photos")
        self.page_label.setAlignment(Qt.AlignCenter)
        pager.addWidget(self.page_label, 1)
        pager.addWidget(self.next_page)
        gallery_layout.addLayout(pager)
        splitter.addWidget(gallery_panel)

        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(6, 0, 0, 0)
        self.photo = PhotoPreview()
        self.pending_preview = None
        self.previews = ImageQueue(self, 24 * 1024 * 1024)
        self.previews.ready.connect(self.preview_ready)
        self.preload = QTimer(self)
        self.preload.setSingleShot(True)
        self.preload.setInterval(180)
        self.preload.timeout.connect(self.preload_neighbors)
        self.photo.setObjectName("preview")
        preview_layout.addWidget(self.photo, 1)
        self.photo_title = QLabel("Photo preview")
        self.photo_title.setTextFormat(Qt.PlainText)
        self.photo_title.setObjectName("section")
        self.photo_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        preview_layout.addWidget(self.photo_title)
        self.details = QLabel("")
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.PlainText)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.details.setAlignment(Qt.AlignTop)
        details_scroll = QScrollArea()
        details_scroll.setWidgetResizable(True)
        details_scroll.setWidget(self.details)
        details_scroll.setMaximumHeight(65)
        details_scroll.setMinimumHeight(35)
        preview_layout.addWidget(details_scroll)
        navigation = QHBoxLayout()
        self.prev_photo = QPushButton("Previous")
        self.next_photo = QPushButton("Next")
        self.prev_photo.setToolTip("Preview the previous photo. Left arrow also works in the gallery.")
        self.next_photo.setToolTip("Preview the next photo. Right arrow also works in the gallery.")
        self.prev_photo.clicked.connect(lambda: self.move_photo(-1))
        self.next_photo.clicked.connect(lambda: self.move_photo(1))
        navigation.addWidget(self.prev_photo)
        navigation.addWidget(self.next_photo)
        preview_layout.addLayout(navigation)
        review_actions = QHBoxLayout()
        self.choice_buttons = []
        for label, choice in [("Favorite", 1), ("Exclude", -1), ("Clear choice", 0)]:
            button = QPushButton(label)
            button.setToolTip({1: "Mark this photo for export (F in gallery).",
                               -1: "Hide this photo from the shortlist (E in gallery).",
                               0: "Remove the favorite or exclusion mark."}[choice])
            button.clicked.connect(lambda checked=False, c=choice: self.choose(c))
            review_actions.addWidget(button)
            self.choice_buttons.append(button)
        preview_layout.addLayout(review_actions)
        splitter.addWidget(preview_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([620, 400])
        layout.addWidget(splitter, 1)
        self.apply_theme()
        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self.system_appearance_changed)
        self.update_gallery_state()
        if warnings:
            self.status.setText(warnings[0])
        if (self.project_dir / 'calendar.db').exists():
            initialize_database().close()
        self.setWindowTitle("Calendar Curator — " + self.project_dir.name)
        self.reload()
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(500)
        self.save_timer.timeout.connect(self.save_project)
        for signal in (self.folder.textChanged, self.year.valueChanged, self.limit.valueChanged,
                       self.use_quick.toggled, self.quick_limit.valueChanged, self.model.currentTextChanged):
            signal.connect(lambda *args: self.save_timer.start())

    def fit_startup_window(self, work_area):
        """Use the actual native frame, including the Windows title bar and borders."""
        if self.isMaximized() or self.isFullScreen():
            return
        frame = self.frameGeometry()
        border = frame.size() - self.size()
        usable = work_area.adjusted(12, 12, -12, -12)
        self.resize(self.size().boundedTo(usable.size() - border))
        # Keep the title bar accessible even if the minimum size exceeds the screen.
        frame = self.frameGeometry()
        self.move(usable.x() + max(0, (usable.width() - frame.width()) // 2),
                  usable.y() + max(0, (usable.height() - frame.height()) // 2))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "review_heading"):
            compact = event.size().height() < 650
            self.heading.setVisible(not compact)
            self.subtitle.setVisible(not compact)
            self.review_heading.setVisible(not compact)

    def apply_theme(self, scheme=None):
        self.effective_appearance = (appearance.system_mode(scheme) if self.appearance_mode == "System"
                                     else self.appearance_mode)
        QApplication.instance().setStyleSheet(appearance.stylesheet(self.effective_appearance))

    def set_appearance(self, mode):
        if mode not in appearance.MODES:
            return
        self.appearance_mode = mode
        for action in self.appearance_group.actions():
            if action.text() == mode:
                action.setChecked(True)
        self.appearance_settings.setValue("mode", mode)
        self.appearance_settings.sync()
        self.apply_theme()

    def system_appearance_changed(self, scheme):
        if self.appearance_mode == "System":
            self.apply_theme(scheme)

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() == QEvent.ApplicationPaletteChange
                and getattr(self, "appearance_mode", None) == "System"
                and hasattr(self, "effective_appearance")
                and appearance.system_mode() != self.effective_appearance):
            self.apply_theme()

    def toggle_options(self, expanded):
        self.options_panel.setVisible(expanded)
        self.options_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)

    def update_gallery_state(self):
        has_items = self.list.count() > 0
        self.gallery_stack.setCurrentWidget(self.list if has_items else self.empty)
        if not has_items:
            self.photo.clear_image()
            self.details.clear()
            self.photo_title.setText("Photo preview")
        selected = self.list.currentItem() is not None
        for button in self.choice_buttons:
            button.setEnabled(selected)
        self.prev_photo.setEnabled(has_items)
        self.next_photo.setEnabled(has_items)
        self.prev_page.setEnabled(self.page > 0)
        self.next_page.setEnabled((self.page + 1) * 100 < self.total)
        shortlist = self.filter.currentIndex() == 0
        self.limit.setEnabled(shortlist)
        self.limit_label.setEnabled(shortlist)
        if self.project_dir.joinpath("calendar.db").exists():
            self.empty.setText("No photos match this view. Try All photos or scan and analyze your folder.")
        else:
            self.empty.setText("No photos yet. Choose a folder above and select Scan folder.")

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.project_dir / "calendar.db", timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle("About Calendar Curator")
        box.setTextFormat(Qt.RichText)
        box.setText(f'<h3>Calendar Curator {__version__}</h3>'
                    '<p>Local photo curation</p>'
                    '<p>Author: Livila (Jonathan)</p>'
                    '<p><a href="https://github.com/Livila/Calendar-Curator">GitHub repository</a></p>')
        box.setStandardButtons(QMessageBox.Ok)
        for label in box.findChildren(QLabel):
            label.setOpenExternalLinks(True)
        box.exec()

    def show_help(self):
        QMessageBox.information(self, "Calendar Curator Help", """
<h2>Getting started</h2>
<ol>
<li>Choose your local photo folder with <b>Browse</b> and set the year.</li>
<li>Start Ollama locally. Open <b>Analysis options</b> and use <b>Check local models</b> to confirm your model is available. The default is qwen3-vl:4b.</li>
<li>Click <b>Scan folder</b> to find photos and create thumbnails.</li>
<li>Optionally click <b>Quick review</b>. Open <b>Analysis options</b>, enable the candidate limit and choose how many photos per month to analyze deeply.</li>
<li>Click <b>Analyze / Resume</b>. Watch the progress, average time and estimate. <b>Stop</b> saves completed results.</li>
<li>Choose a month and browse the <b>Shortlist</b>. Use <b>All photos</b> to see alternatives. Mark favorites or exclude photos.</li>
<li>Use <b>Previous</b> and <b>Next</b> while previews load. If a photo is unavailable, reconnect its drive or rescan the folder.</li>
<li>Use <b>Export → Export favorites</b> to copy originals for the selected year or custom date range into monthly folders.</li>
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

    def edit_prompt(self):
        if self.can_switch():
            PromptDialog(self, self.project_dir, self.model.currentText(), worker_command).exec()

    def compare_selected(self):
        if not self.can_switch(): return
        paths = [item.data(Qt.UserRole) for item in self.list.selectedItems()]
        if not 2 <= len(paths) <= 5:
            QMessageBox.information(self, "Compare", "Select 2–5 photos from the same month.")
            return
        with self.db() as db:
            months = {db.execute("SELECT month FROM photos WHERE path=?", (p,)).fetchone()[0] for p in paths}
        if len(months) != 1:
            QMessageBox.information(self, "Compare", "Choose photos from the same month.")
            return
        self.comparison_paths = paths
        self.comparison = QProcess(self)
        self.comparison.finished.connect(self.comparison_ready)
        self.comparison.start(*worker_command(["--compare", self.model.currentText(), *paths]))
        self.status.setText("Comparing selected photos locally…")

    def comparison_ready(self,*args):
        try:
            data=json.loads(bytes(self.comparison.readAllStandardOutput()).decode())
            result = data.get("result")
            if result:
                names = [Path(p).name for p in self.comparison_paths]
                ranking = "\n".join(f"{i}. {names[n-1]}" for i,n in enumerate(result["ranking"],1))
                message = ranking + "\n\n" + result["reason"]
            else:
                message = data.get("error", "Comparison failed")
            QMessageBox.information(self,"Monthly comparison",message)
        except Exception as exc:
            self.status.setText(str(exc))

    def configure_project(self, folder):
        self.project_dir = Path(folder).resolve()
        worker.DATA = self.project_dir
        os.environ["CALENDAR_CURATOR_DATA"] = str(self.project_dir)
        self.settings = QSettings(str(self.project_dir / "settings.ini"), QSettings.IniFormat)

    def save_project(self):
        try:
            if self.folder.text():
                project_store.local_path(self.folder.text())
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return False
        for key, value in {
            "use_quick": self.use_quick.isChecked(), "quick_limit": self.quick_limit.value(),
            "year": self.year.value(), "folder": self.folder.text(), "limit": self.limit.value(),
            "model": self.model.currentText() or DEFAULT_MODEL
        }.items():
            self.settings.setValue(key, value)
        self.settings.sync()
        return self.settings.status() == QSettings.NoError

    def can_switch(self):
        if getattr(self,"comparison",None) and self.comparison.state() != QProcess.NotRunning:
            QMessageBox.information(self,"Project","Wait for the comparison to finish.")
            return False
        if self.proc.state() != QProcess.NotRunning or (
            getattr(self, "model_check", None) and self.model_check.state() != QProcess.NotRunning
        ):
            QMessageBox.information(self, "Project", "Stop the current operation before switching projects.")
            return False
        return True

    def switch_project(self, folder):
        if not self.can_switch(): return
        if not self.save_project():
            QMessageBox.warning(self, "Project", "Could not save current settings.")
            return
        folder = project_store.validate(folder)
        initialize_database(folder).close()
        project_store.remember(BASE, folder)
        self.previews.cache.clear()
        self.thumbnails.cache.clear()
        self.configure_project(folder)
        self.year.blockSignals(True)
        self.year.setValue(self.settings.value("year", QDate.currentDate().year(), type=int))
        self.folder.setText(self.settings.value("folder", "", type=str))
        self.limit.setValue(self.settings.value("limit", 5, type=int))
        self.use_quick.setChecked(self.settings.value("use_quick", False, type=bool))
        self.quick_limit.setValue(self.settings.value("quick_limit", 30, type=int))
        model = self.settings.value("model", DEFAULT_MODEL, type=str) or DEFAULT_MODEL
        self.model.clear()
        self.model.addItem(DEFAULT_MODEL)
        if model != DEFAULT_MODEL and "cloud" not in model.lower():
            self.model.addItem(model)
            self.model.setCurrentText(model)
        self.year.blockSignals(False)
        self.setWindowTitle("Calendar Curator — " + self.project_dir.name)
        self.status.setText("Project: " + str(self.project_dir))
        self.change_year()

    def destination(self):
        parent = QFileDialog.getExistingDirectory(self, "Choose parent folder for new project")
        if not parent: return None
        name, ok = QInputDialog.getText(self, "Project name", "Folder name")
        name = name.strip()
        if not ok or not name: return None
        if name in (".", "..") or Path(name).name != name or "/" in name or chr(92) in name:
            QMessageBox.warning(self, "Project", "Enter a single folder name.")
            return None
        try:
            return project_store.local_path(parent) / name
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Project", str(exc))
            return None

    def new_project(self):
        if not self.can_switch(): return
        dest = self.destination()
        if not dest: return
        try:
            dest.mkdir()
            project_store.initialize(dest)
            self.switch_project(dest)
        except (OSError, ValueError, sqlite3.Error) as exc: QMessageBox.warning(self, "Project", str(exc))

    def open_project(self):
        if not self.can_switch(): return
        path, _ = QFileDialog.getOpenFileName(self, "Open project", "", "Project file (project.json)")
        if not path: return
        try: self.switch_project(Path(path).parent)
        except (OSError, ValueError, KeyError, sqlite3.Error) as exc: QMessageBox.warning(self, "Project", str(exc))

    def save_as(self):
        if not self.can_switch() or not self.save_project(): return
        dest = self.destination()
        if not dest: return
        try:
            project_store.copy_project(self.project_dir, dest, dest.name)
            self.switch_project(dest)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc: QMessageBox.warning(self, "Project", str(exc))

    def import_project(self):
        if not self.can_switch(): return
        path, _ = QFileDialog.getOpenFileName(self, "Import project", "", "Project file (project.json)")
        if not path: return
        try:
            source = project_store.validate(Path(path).parent)
            dest = self.destination()
            if not dest: return
            project_store.copy_project(source, dest, dest.name)
            self.switch_project(dest)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc: QMessageBox.warning(self, "Project", str(exc))

    def reset_analysis(self):
        if not self.can_switch(): return
        answer = QMessageBox.question(self, "Reset analysis",
            "Clear AI scores and descriptions for this project? Favorites, exclusions, quick scores and original photos will be preserved.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes: return
        initialize_database().close()
        with self.db() as db:
            db.execute("UPDATE photos SET score=NULL, description=NULL, reason=NULL, model=NULL")
        self.reload()
        self.status.setText("Analysis reset. Review choices preserved.")

    def browse(self):
        p = QFileDialog.getExistingDirectory(self,"Photo folder")
        if p: self.folder.setText(p)

    def start(self, mode):
        if self.proc.state() != QProcess.NotRunning: return
        try:
            source = project_store.local_path(self.folder.text())
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        if not source.is_dir() or not self.folder.text():
            self.status.setText("Choose an existing folder first")
            return
        self.stopping = False
        self.last_error = ""
        self.unavailable = 0
        self.buf = ""
        self.count = 0
        self.proc.start(*worker_command([self.folder.text(), str(self.year.value()), mode, self.model.currentText(),
                                         str(self.quick_limit.value() if self.use_quick.isChecked() else 0)]))
        self.stop_button.setEnabled(True)
        self.progress.show()
        for label in (self.count_label, self.eta_label, self.average_label): label.show()
        self.progress.setRange(0,0)
        self.count_label.setText("Counting photos…")
        self.timings.clear()
        self.average_label.setText("Average time per image —")
        self.pending = None
        self.analyzed = 0
        self.eta_label.setText("Estimated time remaining — calculating")
        self.status.setText("Working…")
        for b in (*self.buttons, self.folder, self.browse_button, self.year, self.options_panel): b.setEnabled(False)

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
                    self.count_label.setText(worker.progress_text(event))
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
                        f"Average time per quick image {format_duration(average)} · last {len(self.timings)}")
                    self.update_eta()
                elif event.get("phase") == "analyzed":
                    self.clock.stop()
                    self.active_image = None
                    self.last_seconds = event["seconds"]
                    self.timings.append(self.last_seconds)
                    average = sum(self.timings) / len(self.timings)
                    self.average_label.setText(
                        f"Average time per image {format_duration(average)} · last {len(self.timings)} analyzed")
                    self.analyzed += 1
                    self.update_eta()
                elif "unavailable" in event:
                    self.unavailable = event["unavailable"]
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

    def process_error(self, error):
        self.status.setText(self.proc.errorString())
        if error == QProcess.FailedToStart:
            self.last_error = self.proc.errorString()
            self.finished(-1)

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
        failed = not args or args[0] != 0 or (len(args) > 1 and args[1] == QProcess.CrashExit)
        if self.stopping or self.last_error or failed:
            self.eta_label.setText("Estimated time remaining — stopped")
        self.progress.setRange(0,100)
        for b in (*self.buttons, self.folder, self.browse_button, self.year, self.options_panel): b.setEnabled(True)
        self.stop_button.setEnabled(False)
        if self.stopping:
            message = "Stopped. Completed results saved."
        elif failed:
            message = "Worker failed. Check the project and try again."
        elif self.last_error:
            message = "Finished with errors."
        else:
            message = "Worker finished."
        if self.unavailable: message += f" Hidden unavailable originals: {self.unavailable}."
        if self.last_error: message += " Last error: " + self.last_error
        self.status.setText(message)
        self.stopping = False
        self.reload()

    def scope(self):
        return selection.Scope(self.year.value(), ("month", "week", "range")[self.period.currentIndex()],
                               self.start_date.date().toString("yyyy-MM-dd"),
                               self.end_date.date().toString("yyyy-MM-dd"))

    def change_year(self):
        for field, month, day in ((self.start_date, 1, 1), (self.end_date, 12, 31)):
            field.blockSignals(True)
            field.setDate(QDate(self.year.value(), month, day))
            field.blockSignals(False)
        self.reload()

    def change_period(self, *args):
        custom = self.period.currentIndex() == 2
        self.month.setVisible(not custom)
        self.start_date.setVisible(custom)
        self.end_date.setVisible(custom)
        for label in self.date_labels: label.setVisible(custom)
        self.reload()

    def reload(self):
        if not (self.project_dir/"calendar.db").exists():
            self.month.clear()
            self.clear_gallery()
            self.page = self.total = 0
            self.page_label.setText("No photos")
            self.update_gallery_state()
            return
        with self.db() as db:
            months = self.scope().periods(db) if self.period.currentIndex() != 2 else []
        previous = self.month.currentText()
        self.month.blockSignals(True)
        self.month.clear()
        self.month.addItems(months)
        if previous in months:
            self.month.setCurrentText(previous)
        self.month.blockSignals(False)
        self.page = 0
        self.gallery()

    def reset_page(self, *args):
        self.page = 0
        self.gallery()

    def turn_page(self, delta):
        self.page = max(0, min(self.page + delta, max(0, (self.total-1)//100)))
        self.gallery()

    def clear_gallery(self):
        self.preload.stop()
        self.thumbnails.replace()
        self.thumbnail_items.clear()
        self.previews.replace()
        self.list.clear()

    def thumbnail_ready(self, photo, image, error):
        item = self.thumbnail_items.get(photo)
        if item is None:
            return
        if error:
            item.setToolTip("Thumbnail unavailable. Try rescanning the folder.")
            return
        item.setIcon(QIcon(QPixmap.fromImage(image)))
        if item is self.list.currentItem() and self.pending_preview == self.preview_key(item):
            self.photo.loading(item.icon())

    def gallery(self, *args, preferred_path=None, fallback_row=0):
        self.clear_gallery()
        self.total = 0
        if not (self.project_dir / "calendar.db").exists():
            self.page_label.setText("No photos")
            self.update_gallery_state()
            return
        period = self.period.currentIndex()
        if period != 2 and not self.month.currentText():
            self.page_label.setText("No photos")
            self.update_gallery_state()
            return
        mode = self.filter.currentIndex()
        month = self.month.currentText()
        try:
            scope = self.scope()
        except ValueError as exc:
            self.page_label.setText(str(exc))
            self.update_gallery_state()
            return
        predicate, period_args = scope.where(month)
        with self.db() as db:
            if mode == 0:
                selected = list(scope.select(db, self.limit.value(), selected=month))
                self.total = len(selected)
                self.page = min(self.page, max(0,(self.total-1)//100))
                rows = [r[:4] for r in selected[self.page*100:(self.page+1)*100]]
            else:
                condition = {1:"", 2:" AND choice=1", 3:" AND choice=-1",
                             4:" AND date_source='Modified'"}[mode]
                query = " FROM photos WHERE " + predicate + condition
                self.total = db.execute("SELECT COUNT(*)" + query, period_args).fetchone()[0]
                self.page = min(self.page, max(0,(self.total-1)//100))
                rows = db.execute("SELECT path,stamp,score,choice" + query +
                                  " ORDER BY score DESC, path LIMIT 100 OFFSET ?",
                                  period_args+(self.page*100,)).fetchall()
            # Fetch the details once per page, never during arrow-key navigation.
            paths = [row[0] for row in rows]
            marks = ",".join("?" for _ in paths)
            details = {row[0]: row[1:] for row in db.execute(
                f"SELECT path,description,reason,date_source FROM photos WHERE path IN ({marks})",
                paths)} if paths else {}
        self.page_label.setText(f"Page {self.page+1} · {self.total} photos" +
                                (" · Analyze to populate shortlist" if mode == 0 and not self.total else ""))
        for path,signature,score,choice in rows:
            mark = {1:"★ ",-1:"Excluded · ",0:""}[choice]
            item = QListWidgetItem(f"{mark}{score if score is not None else '–'}/10  {Path(path).name}")
            item.setData(Qt.UserRole,path)
            item.setData(Qt.UserRole + 1, signature)
            item.setData(Qt.UserRole + 2, details.get(path))
            photo = Photo(path, signature, self.project_dir, thumbnail=True)
            cached = self.thumbnails.cache.get(photo)
            if cached is None:
                item.setIcon(self.placeholder)
                self.thumbnail_items[photo] = item
            else:
                item.setIcon(QIcon(QPixmap.fromImage(cached)))
            self.list.addItem(item)
        if self.list.count():
            row = next((i for i in range(self.list.count()) if self.list.item(i).data(Qt.UserRole) == preferred_path),
                       min(max(0, fallback_row), self.list.count() - 1))
            self.list.setCurrentRow(row)
            self.thumbnails.replace(self.thumbnail_items)
        self.update_gallery_state()

    def move_photo(self, delta):
        if not self.list.count(): return
        row = self.list.currentRow()
        if row < 0:
            self.list.setCurrentRow(0)
            return
        target = row + delta
        if target < 0 and self.page > 0:
            self.turn_page(-1)
            self.list.setCurrentRow(self.list.count()-1)
        elif target >= self.list.count() and self.page*100+self.list.count() < self.total:
            self.turn_page(1)
            self.list.setCurrentRow(0)
        elif 0 <= target < self.list.count():
            self.list.setCurrentRow(target)

    def preview_key(self, item):
        return Photo(item.data(Qt.UserRole), item.data(Qt.UserRole + 1), self.project_dir)

    def preload_neighbors(self):
        row = self.list.currentRow()
        if row < 0:
            return
        neighbors = [self.preview_key(self.list.item(i)) for i in (row + 1, row - 1)
                     if 0 <= i < self.list.count()]
        self.previews.replace([key for key in neighbors if self.previews.cache.get(key) is None],
                              prefetch=True)

    def preview(self,item,previous=None):
        self.preload.stop()
        self.pending_preview = None
        if not item:
            self.previews.replace()
            self.photo.clear_image()
            self.details.clear()
            self.photo_title.setText("Photo preview")
            return
        self.photo_title.setText(Path(item.data(Qt.UserRole)).name)
        details = item.data(Qt.UserRole + 2)
        if details:
            warning = "Capture date missing — using file modified date" if details[2] == "Modified" else ""
            self.details.setText(" · ".join(v for v in (*details[:2], warning) if v))
        else:
            self.details.clear()
        icon = item.icon()
        self.photo.loading(None if icon.cacheKey() == self.placeholder.cacheKey() else icon)
        self.pending_preview = self.preview_key(item)
        self.previews.replace([self.pending_preview], delay=35)
        for button in self.choice_buttons:
            button.setEnabled(True)

    def preview_ready(self, photo, image, error):
        if self.pending_preview != photo:
            return
        self.pending_preview = None
        if error:
            self.photo.clear_image("Preview unavailable\n" + error)
        else:
            self.photo.set_image(QPixmap.fromImage(image))
            self.preload.start()

    def choose(self,c):
        item = self.list.currentItem()
        if not item: return
        path = item.data(Qt.UserRole)
        old_row = self.list.currentRow()
        with self.db() as db: db.execute("UPDATE photos SET choice=? WHERE path=?",(c,path))
        # Keep the current photo selected, or the nearest remaining photo if it disappears.
        self.gallery(preferred_path=path, fallback_row=old_row)

    def export(self, include_shortlist=False):
        if not (self.project_dir / "calendar.db").exists():
            self.status.setText("Scan a photo folder before exporting.")
            return
        try:
            scope = self.scope()
            dest = QFileDialog.getExistingDirectory(self, "Export destination")
            if not dest:
                return
            with self.db() as db:
                rows = list(scope.select(db, self.limit.value() if include_shortlist else 0, favorites=True))
            self.status.setText(selection.export(rows, Path(dest), self.project_dir))
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.setText(f"Export failed: {exc}")

    def closeEvent(self,event):
        self.preload.stop()
        self.previews.close()
        self.thumbnails.close()
        if getattr(self,"comparison",None) and self.comparison.state()!=QProcess.NotRunning:
            self.comparison.kill()
            self.comparison.waitForFinished(1000)
        self.save_project()
        if self.proc.state() != QProcess.NotRunning:
            self.proc.terminate()
            if not self.proc.waitForFinished(500):
                self.proc.kill()
                self.proc.waitForFinished(1000)
        event.accept()

def main():
    app = QApplication(sys.argv)
    try:
        w = Window()
    except (OSError, ValueError, sqlite3.Error) as exc:
        QMessageBox.critical(None, "Cannot open project", str(exc))
        return 1
    w.show()
    if sys.platform == "win32":
        w.fit_startup_window(w.screen().availableGeometry())
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())


