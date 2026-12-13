# This Python file uses the following encoding: utf-8
"""
App-wide colour theme: a dark "code editor" look -- soft near-black
backgrounds, light-grey text, neon accents (cyan, green, pink, purple,
orange, yellow).

How it's applied (main_window.py's __main__ calls install()):
1. qdarkstyle's stylesheet stays the base, because it styles every widget
   type (arrows, check marks, spin buttons...), but its own palette is
   swapped for ours colour by colour (_QDARKSTYLE_MAP);
2. _OVERRIDES then restyles the things that make the look: neon-outlined
   buttons, editor-like inputs, tabs, group-box titles, selections.

Other modules take colours from here (process_nav, home_page) instead of
hardcoding their own, so the whole GUI stays in one palette.
"""
import qdarkstyle
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QDialogButtonBox, QMessageBox, QPushButton

# -- palette -------------------------------------------------------------------
BG = "#1e1f22"          # window background
BG_PANEL = "#25272b"    # tabs, headers, docks, menus
BG_RAISED = "#2e3136"   # buttons
BG_HOVER = "#383c42"
BG_INPUT = "#17181b"    # editable fields, lists, tables (like an editor pane)
BORDER = "#3a3e45"
BORDER_SOFT = "#2c2f34"
TEXT = "#dcdfe4"
TEXT_DIM = "#8d939c"
TEXT_DISABLED = "#5c626b"
SELECTION = "#21405c"

CYAN = "#36d7ff"
GREEN = "#50fa7b"
PINK = "#ff6ac1"
PURPLE = "#b48cff"
ORANGE = "#ffb86c"
YELLOW = "#f1fa8c"
RED = "#ff5c7a"

ACCENT = CYAN           # default accent: focus, selection edges, buttons

# qdarkstyle's palette (qdarkstyle.dark.palette.DarkPalette) -> ours
_QDARKSTYLE_MAP = {
    '#19232D': BG,          # background
    '#37414F': BG_PANEL,
    '#455364': BORDER,      # borders and button fill
    '#54687A': BG_HOVER,
    '#60798B': '#4a4f58',
    '#788D9C': TEXT_DISABLED,
    '#DFE1E2': TEXT,
    '#9DA9B5': TEXT_DIM,
    '#26486B': SELECTION,   # selected items
    '#346792': '#1d6b86',   # hover/selected accents
    '#1A72BB': '#1fa9c9',   # focus borders, indicators
    '#259AE9': CYAN,
}

_OVERRIDES = f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    selection-background-color: {SELECTION};
    selection-color: #ffffff;
}}
QMainWindow::separator {{ background-color: {BORDER_SOFT}; }}
QFrame {{ border-color: {BORDER_SOFT}; }}
QLabel {{ background-color: transparent; }}

/* buttons: dark fill, neon text, accent edge on hover */
QPushButton, QToolButton {{
    background-color: {BG_RAISED};
    color: {CYAN};
    border: 1px solid {BORDER};
    border-radius: 5px;
    padding: 3px 10px;
}}
QPushButton:hover, QToolButton:hover {{
    background-color: {BG_HOVER};
    border-color: {CYAN};
}}
QPushButton:pressed, QPushButton:checked,
QToolButton:pressed, QToolButton:checked {{
    background-color: {CYAN};
    color: {BG};
    border-color: {CYAN};
}}
QPushButton:disabled, QToolButton:disabled {{
    background-color: {BG_PANEL};
    color: {TEXT_DISABLED};
    border-color: {BORDER_SOFT};
}}
QPushButton:default {{ border-color: {CYAN}; }}

/* inputs: editor-like; editable ones darker with a visible edge */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {BG_PANEL};
    color: {TEXT_DIM};
    border: 1px solid {BORDER_SOFT};
    border-radius: 4px;
}}
QLineEdit:!read-only:enabled, QTextEdit[readOnly="false"]:enabled,
QPlainTextEdit[readOnly="false"]:enabled, QSpinBox[readOnly="false"]:enabled,
QDoubleSpinBox[readOnly="false"]:enabled, QComboBox:enabled {{
    background-color: {BG_INPUT};
    color: {TEXT};
    border: 1px solid {BORDER};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {{
    border: 1px solid {CYAN};
}}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled,
QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    color: {TEXT_DISABLED};
}}
QComboBox QAbstractItemView {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    selection-background-color: {SELECTION};
}}

/* group boxes: soft frame, accent title */
QGroupBox {{
    border: 1px solid {BORDER_SOFT};
    border-radius: 6px;
}}
QGroupBox::title {{ color: {PURPLE}; }}

/* tabs */
QTabWidget::pane {{ border: 1px solid {BORDER_SOFT}; }}

/* page containers: no frames of their own, so pages don't read as boxes in
   boxes (the main window's hidden-tab-bar tab widgets, stacked pages, and
   the MRI viewer's outer "View" group) */
QStackedWidget {{ border: none; padding: 0px; }}
QTabWidget#tabWidget::pane, QTabWidget#tabWidget_visualisation::pane {{ border: none; }}
QGroupBox#groupBox_data0, QGroupBox#groupBox_data1, QGroupBox#groupBox_data2 {{
    border: none;
}}
QTabBar::tab {{
    background-color: {BG_PANEL};
    color: {TEXT_DIM};
    border: 1px solid {BORDER_SOFT};
}}
QTabBar::tab:selected {{
    background-color: {BG};
    color: {TEXT};
    border-top: 2px solid {CYAN};
}}
QTabBar::tab:hover:!selected {{ color: {TEXT}; background-color: {BG_HOVER}; }}

/* menus */
QMenuBar {{ background-color: {BG_PANEL}; border-bottom: 1px solid {BORDER_SOFT}; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background-color: {BG_HOVER}; color: {CYAN}; }}
QMenu {{ background-color: {BG_PANEL}; border: 1px solid {BORDER}; }}
QMenu::item:selected {{ background-color: {SELECTION}; color: #ffffff; }}
QMenu::separator {{ background-color: {BORDER}; }}

/* lists, tables, trees */
QListView, QTreeView, QTableView, QListWidget, QTreeWidget, QTableWidget {{
    background-color: {BG_INPUT};
    alternate-background-color: #1b1c20;
    gridline-color: {BORDER_SOFT};
    border: 1px solid {BORDER_SOFT};
}}
QHeaderView::section {{
    background-color: {BG_PANEL};
    color: {TEXT_DIM};
    border: none;
    border-right: 1px solid {BORDER_SOFT};
    border-bottom: 1px solid {BORDER_SOFT};
    padding: 3px 6px;
}}
QListView::item:selected, QTreeView::item:selected, QTableView::item:selected {{
    background-color: {SELECTION};
    color: #ffffff;
}}

/* docks, tool and status bars */
QDockWidget {{ color: {TEXT}; }}
QDockWidget::title {{ background-color: {BG_PANEL}; border: 1px solid {BORDER_SOFT}; }}
QToolBar {{ background-color: {BG}; border: none; }}
QStatusBar {{ background-color: {BG_PANEL}; color: {TEXT_DIM}; }}

/* scroll bars: thin, quiet */
QScrollBar:vertical, QScrollBar:horizontal {{ background-color: {BG}; border: none; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background-color: {BORDER};
    border: none;
    border-radius: 4px;
}}
QScrollBar::handle:hover {{ background-color: #4d525a; }}

/* sliders, progress */
QSlider::groove:horizontal, QSlider::groove:vertical {{ background-color: {BORDER}; border: none; }}
QSlider::sub-page:horizontal {{ background-color: {CYAN}; }}
QSlider::handle:horizontal, QSlider::handle:vertical {{
    background-color: {CYAN};
    border: 1px solid {CYAN};
}}
QProgressBar {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    color: {TEXT};
    text-align: center;
}}
QProgressBar::chunk {{ background-color: {GREEN}; border-radius: 3px; }}

QCheckBox, QRadioButton {{ background-color: transparent; color: {TEXT}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {TEXT_DISABLED}; }}

QToolTip {{
    background-color: {BG_PANEL};
    color: {TEXT};
    border: 1px solid {CYAN};
    padding: 4px;
}}
"""


def app_stylesheet():
    """The whole app's stylesheet (call after the QApplication exists)."""
    base = qdarkstyle.load_stylesheet_pyside6()
    for old, new in _QDARKSTYLE_MAP.items():
        base = base.replace(old, new).replace(old.lower(), new)
    return base + _OVERRIDES


class ButtonWidthFix(QObject):
    """App event filter: on macOS the theme's button padding isn't counted
    in a QPushButton's size hint, so layouts give text buttons too little
    width and labels get clipped ("Browse" shown as "rows"). Widen each text
    button to fit its (longest line of) text when it's shown -- unless the
    button has an explicit maximum width narrower than that."""

    _EXTRA = 28     # padding (2 x 10px) + border

    def eventFilter(self, obj, event):
        # runs for every event of the app: cheapest test first. PySide can
        # also hand this a non-QEvent (seen: a QWidgetItem) -- ignore that
        # instead of raising "'QWidgetItem' object has no attribute 'type'"
        if not isinstance(obj, QPushButton) or not isinstance(event, QEvent):
            return False
        if event.type() == QEvent.Show and obj.text():
            fm = obj.fontMetrics()
            text = obj.text().replace('&&', '&')
            needed = max(fm.horizontalAdvance(line) for line in text.split('\n')) + self._EXTRA
            if isinstance(obj.parentWidget(), (QMessageBox, QDialogButtonBox)):
                needed += 12
            if obj.minimumWidth() < needed <= obj.maximumWidth():
                obj.setMinimumWidth(needed)
        return False


def install(app):
    """Apply the theme to the whole app (stylesheet + button width fix)."""
    app.setStyleSheet(app_stylesheet())
    app._button_width_fix = ButtonWidthFix(app)
    app.installEventFilter(app._button_width_fix)
