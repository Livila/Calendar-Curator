from string import Template
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

MODES = ("System", "Light", "Dark")

COLORS = {
    "Light": dict(window="#f3f5f7", panel="#e7eef2", surface="#ffffff", text="#203244",
                  muted="#495e70", border="#aebdc8", preview="#e0e8ed", hover="#dce8ee",
                  selected="#c8e3e9", selected_text="#153d48", accent="#176779",
                  accent_hover="#125565", accent_text="#ffffff", disabled="#596c79"),
    "Dark": dict(window="#20252b", panel="#29323a", surface="#252c33", text="#e7edf2",
                 muted="#b2c2ce", border="#53636f", preview="#192027", hover="#35434e",
                 selected="#345764", selected_text="#f2faff", accent="#72c4d2",
                 accent_hover="#91d3df", accent_text="#102b32", disabled="#9baab5"),
}

STYLE = Template("""
QWidget { color: $text; font-size: 13px; selection-background-color: $selected; selection-color: $selected_text; }
QWidget#mainWindow, QDialog, QMessageBox { background: $window; }
QWidget#heading { font-size: 25px; font-weight: 700; color: $text; }
QWidget#section { font-size: 18px; font-weight: 600; }
QWidget#muted { color: $muted; }
QLabel { background: transparent; }
QFrame#panel { background: $panel; border: 1px solid $border; border-radius: 9px; }
QPushButton, QToolButton, QComboBox, QSpinBox, QDateEdit, QLineEdit, QTextEdit, QPlainTextEdit {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 5px;
    padding: 5px 8px; min-height: 20px;
}
QComboBox { padding-right: 28px; }
QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: top right; width: 22px; border-left: 1px solid $border; }
QComboBox::down-arrow, QSpinBox::down-arrow, QDateEdit::down-arrow { image: url("$down"); width: 12px; height: 12px; }
QSpinBox::up-arrow, QDateEdit::up-arrow { image: url("$up"); width: 12px; height: 12px; }
QSpinBox, QDateEdit { padding-right: 24px; }
QSpinBox::up-button, QDateEdit::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 20px; border-left: 1px solid $border; }
QSpinBox::down-button, QDateEdit::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 20px; border-left: 1px solid $border; }
QComboBox QAbstractItemView::item { padding: 5px 10px; }
QPushButton:hover, QToolButton:hover, QComboBox:hover { background: $hover; }
QPushButton#primary { background: $accent; color: $accent_text; border-color: $accent; font-weight: 600; }
QPushButton#primary:hover { background: $accent_hover; }
QPushButton:disabled, QToolButton:disabled, QComboBox:disabled, QSpinBox:disabled {
    color: $disabled; background: $panel;
}
QPushButton:focus, QToolButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDateEdit:focus {
    border: 2px solid $accent;
}
QListWidget, QScrollArea, QAbstractItemView {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 6px;
}
QListWidget::item { padding: 5px; border-radius: 4px; }
QAbstractItemView::item:selected { background: $selected; color: $selected_text; }
QLabel#preview { background: $preview; border: 1px solid $border; border-radius: 7px; color: $muted; }
QMenuBar, QMenu { background: $window; color: $text; }
QMenu { border: 1px solid $border; }
QMenu::item { padding: 6px 24px 6px 14px; }
QMenu::item:selected, QMenuBar::item:selected { background: $selected; color: $selected_text; }
QMenu::item:disabled { color: $disabled; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 4px; }
QProgressBar { background: $panel; border: none; border-radius: 3px; }
QProgressBar::chunk { background: $accent; border-radius: 3px; }
QComboBox::drop-down:pressed, QSpinBox::up-button:pressed, QSpinBox::down-button:pressed,
QDateEdit::up-button:pressed, QDateEdit::down-button:pressed { background: $selected; }
QPushButton:pressed, QToolButton:pressed { background: $selected; color: $selected_text; }
QScrollArea { border-radius: 0px; }
QScrollBar:vertical { background: $panel; width: 14px; margin: 0px; border: 1px solid $border; }
QScrollBar::handle:vertical { background: $muted; min-height: 24px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: $accent; }
QScrollBar::handle:vertical:pressed, QScrollBar::handle:horizontal:pressed { background: $accent_hover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar:horizontal { background: $panel; height: 14px; margin: 0px; border: 1px solid $border; }
QScrollBar::handle:horizontal { background: $muted; min-width: 24px; border-radius: 5px; margin: 2px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
""")

def system_mode(scheme=None):
    if scheme is None:
        hints = QApplication.styleHints()
        scheme = hints.colorScheme() if hasattr(hints, "colorScheme") else Qt.ColorScheme.Unknown
    if scheme == Qt.ColorScheme.Dark:
        return "Dark"
    if scheme == Qt.ColorScheme.Light:
        return "Light"
    # Some platforms do not report a color scheme. Use the platform window palette.
    return "Dark" if QApplication.palette().color(QPalette.Window).lightness() < 128 else "Light"

def stylesheet(mode):
    arrows = Path(__file__).resolve().parent / "assets" / "arrows"
    return STYLE.substitute(COLORS[mode], up=(arrows / "up.svg").as_posix(),
                            down=(arrows / "down.svg").as_posix())
