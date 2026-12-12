""""Analyze LFP…" popup for the E-phys page.

The Rippl-AI (sharp-wave ripple) and Theta Detection controls used to sit
at the top of the E-phys dock, next to the trace. They now live in one
non-modal popup, opened from an "Analyze LFP…" button in their place, so the
dock keeps its room for the trace. The popup also offers "Run detection"
buttons that trigger the existing Ephys menu actions (actionRippl_AI,
actionTheta_Detection) and follow their enabled state.

The group boxes are only reparented, not rebuilt: every widget keeps its
self.ui name and its signal connections. install() runs per self.ui build
(MainWindow.add_actions), since restart_gui() recreates the dock.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QPushButton,
                               QVBoxLayout)

from gui_utils import theme


def install(mw):
    ui = mw.ui
    if getattr(ui, '_lfp_dialog_installed', False) or not hasattr(ui, 'groupBox_67'):
        return
    ui._lfp_dialog_installed = True

    old = getattr(mw, 'lfp_analysis_dialog', None)
    if old is not None:
        old.deleteLater()

    grid = ui.gridLayout_69
    groups = []
    for box, action, run_text in ((ui.groupBox_67, ui.actionRippl_AI, "Run Rippl-AI Detection"),
                                  (ui.groupBox_1, ui.actionTheta_Detection, "Run Theta Detection")):
        grid.removeWidget(box)
        groups.append((box, action, run_text))

    dlg = QDialog(mw)
    dlg.setObjectName('lfp_analysis_dialog')
    dlg.setWindowTitle("Analyze LFP")
    dlg.setModal(False)
    outer = QVBoxLayout(dlg)
    outer.setContentsMargins(16, 16, 16, 12)
    outer.setSpacing(12)
    row = QHBoxLayout()
    row.setSpacing(16)
    for box, action, run_text in groups:
        col = QVBoxLayout()
        col.setSpacing(8)
        run = QPushButton(run_text, dlg)
        run.setObjectName(f"pushButton_run_{action.objectName()}")
        run.setToolTip(action.toolTip())
        run.setMinimumHeight(34)
        run.clicked.connect(action.trigger)
        run.setEnabled(action.isEnabled())
        action.changed.connect(lambda r=run, a=action: r.setEnabled(a.isEnabled()))
        col.addWidget(run)
        box.setParent(dlg)
        box.show()
        col.addWidget(box, 1)
        row.addLayout(col, 1)
    outer.addLayout(row, 1)
    close = QDialogButtonBox(QDialogButtonBox.Close, dlg)
    close.rejected.connect(dlg.reject)
    outer.addWidget(close)
    dlg.resize(820, 360)
    mw.lfp_analysis_dialog = dlg

    btn = QPushButton("Analyze LFP…", ui.Dock_ephys)
    btn.setObjectName('pushButton_analyzeLFP')
    btn.setToolTip("Rippl-AI ripple detection and theta detection: run them, "
                   "toggle their overlays and step through the detected events.")
    btn.setMinimumHeight(40)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(f"QPushButton {{ color: {theme.ORANGE}; border-color: {theme.ORANGE}; font-weight: 600; }}")
    btn.clicked.connect(lambda: (dlg.show(), dlg.raise_(), dlg.activateWindow()))
    grid.addWidget(btn, 0, 0, 1, 8)
    ui.pushButton_analyzeLFP = btn


def install_tab_buttons(ui, per_row=3):
    """Replace tabWidget_LFP's single-row tab strip (which elides titles and
    scrolls badly in the narrow middle column) with a grid of buttons, a few
    per row. The QTabWidget stays: its bar is just hidden, and the buttons
    and its currentIndex are kept in sync both ways, so code that calls
    setCurrentIndex / listens to currentChanged keeps working."""
    from PySide6.QtWidgets import QButtonGroup, QGridLayout, QSizePolicy, QVBoxLayout, QWidget
    tabs = getattr(ui, 'tabWidget_LFP', None)
    if tabs is None or getattr(ui, '_lfp_tab_buttons_installed', False):
        return
    ui._lfp_tab_buttons_installed = True
    grid = tabs.parentWidget().layout()
    row, col, rowspan, colspan = grid.getItemPosition(grid.indexOf(tabs))
    grid.removeWidget(tabs)

    box = QWidget(tabs.parentWidget())
    box.setObjectName('lfpTabsBox')
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(6)
    bar = QWidget(box)
    bar.setObjectName('lfpTabButtons')
    g = QGridLayout(bar)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(6)
    group = QButtonGroup(bar)
    group.setExclusive(True)
    for i in range(tabs.count()):
        b = QPushButton(tabs.tabText(i), bar)
        b.setObjectName(f'lfpTabBtn_{i}')
        b.setCheckable(True)
        b.setMinimumHeight(30)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.setCursor(Qt.PointingHandCursor)
        group.addButton(b, i)
        g.addWidget(b, i // per_row, i % per_row)
    for c in range(per_row):
        g.setColumnStretch(c, 1)
    bar.setStyleSheet(
        f"QPushButton {{ color: {theme.TEXT_DIM}; }}"
        f"QPushButton:checked {{ color: {theme.TEXT}; background-color: {theme.BG_RAISED};"
        f" border: 1px solid {theme.CYAN}; border-bottom: 3px solid {theme.CYAN}; }}")
    group.idClicked.connect(tabs.setCurrentIndex)
    tabs.currentChanged.connect(lambda i: group.button(i) and group.button(i).setChecked(True))
    if group.button(tabs.currentIndex()):
        group.button(tabs.currentIndex()).setChecked(True)
    tabs.tabBar().hide()
    v.addWidget(bar)
    v.addWidget(tabs, 1)
    grid.addWidget(box, row, col, rowspan, colspan)
    ui.lfpTabButtons = group
