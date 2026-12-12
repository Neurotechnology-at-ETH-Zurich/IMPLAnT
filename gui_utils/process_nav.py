# This Python file uses the following encoding: utf-8
"""
Top navigation bar with one button per main IMPLAnT process:

    Atlas Registration | Trajectory Planning | Post-op Electrode Localization | E-phys Data Visualization

Each button goes to that process's page. If the process isn't loaded yet
(or you're already on its page), it opens the same Load Previous Session
picker as the matching menu entry, so you can pick a recent session or
start a new one there.

Built as a QToolBar on the MainWindow itself, not inside form.ui, on purpose:
core/load_MRI_file.py's restart_gui() rebuilds all of mw.ui (central
widget, menus, tabs) whenever a new main image loads, and a toolbar added
with QMainWindow.addToolBar survives that rebuild. Only the signal
connections to the rebuilt tabWidget have to be redone, which
MainWindow.add_actions() does by calling attach_to_ui() (add_actions runs
both at startup and after every rebuild).
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSizePolicy, QToolBar, QToolButton

# (key, button label, tooltip, load_previous_session kind)
PROCESSES = (
    ('samri', "Atlas Registration",
     "Register a subject MRI to the reference atlas (SAMRI): fetch the "
     "scanner data for an animal ID, bias-correct it and register it.",
     'samri'),
    ('trajectory', "Trajectory Planning",
     "Plan electrode trajectories on a registered pre-surgical MRI and "
     "export a Trajectory Report.",
     'trajectory'),
    ('localization', "Post-op Electrode Localization",
     "Load a post-implant MRI and localise the electrodes with MRID-tag "
     "labels (Time-Series Tools menu, after loading).",
     'mri'),
    ('ephys', "E-phys Data Visualization",
     "Load an ephys recording to view and analyse it with per-channel "
     "anatomical labels.",
     'ephys'),
)

_STYLE = """
QToolBar#processNavBar {
    spacing: 6px;
    padding: 3px 6px;
    border: none;
    border-bottom: 1px solid #455364;
}
QToolBar#processNavBar QToolButton {
    font-size: 13pt;
    padding: 4px 12px;
    border: 1px solid #455364;
    border-radius: 6px;
    background-color: #26486b;
    color: #ffffff;
}
QToolBar#processNavBar QToolButton:hover {
    background-color: #346792;
    border-color: #3d8ec9;
}
QToolBar#processNavBar QToolButton:checked {
    background-color: #e67e22;
    border-color: #f39c4a;
    font-weight: bold;
}
"""


class ProcessNavBar(QToolBar):
    def __init__(self, mw):
        super().__init__("Processes", mw)
        self.mw = mw
        self.setObjectName("processNavBar")
        self.setMovable(False)
        self.setFloatable(False)
        # No right-click "hide toolbar" menu: hiding it would leave the
        # user with no way to get it back.
        self.setContextMenuPolicy(Qt.PreventContextMenu)
        self.toggleViewAction().setVisible(False)
        self.setStyleSheet(_STYLE)

        self.buttons = {}
        for key, label, tooltip, _kind in PROCESSES:
            btn = QToolButton(self)
            btn.setText(label)
            btn.setToolTip(tooltip)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setObjectName(f"processNav_{key}")
            # clicked (not toggled): the checked state is set only by
            # refresh(), from what's actually on screen, so undo the
            # auto-toggle a click on a checkable button does.
            btn.clicked.connect(lambda _checked=False, k=key: self._on_clicked(k))
            self.addWidget(btn)
            self.buttons[key] = btn

        # Highlight follows loads that finish later (BusyOverlay work,
        # dialogs). These callbacks live on mw, not mw.ui, so registering
        # once here is enough even across restart_gui rebuilds.
        for kind in ('mri', 'trajectory', 'samri', 'ephys', 'surgery'):
            mw.register_session_loaded_callback(kind, self.refresh)

    def attach_to_ui(self):
        """(Re)connect to the current mw.ui -- called from add_actions(),
        which runs at startup and after every restart_gui() rebuild."""
        self.mw.ui.tabWidget.currentChanged.connect(self.refresh)
        self.refresh()

    # -- state ------------------------------------------------------------

    def _trajectory_loaded(self):
        load_mri = getattr(self.mw, 'LoadMRI', None)
        return load_mri is not None and getattr(load_mri, 'TrajPlanning', None) is not None

    def is_loaded(self, key):
        mw = self.mw
        if key == 'samri':
            return getattr(mw, 'Samri', None) is not None
        if key == 'trajectory':
            return self._trajectory_loaded()
        if key == 'localization':
            return getattr(mw, 'LoadMRI', None) is not None and not self._trajectory_loaded()
        if key == 'ephys':
            return getattr(mw, 'Ephys', None) is not None
        raise KeyError(key)

    def current_process(self):
        """Which process the page currently on screen belongs to, or None
        (nothing loaded yet, or the Intraoperative tab)."""
        ui = self.mw.ui
        page = ui.tabWidget.currentWidget()
        if page is getattr(ui, 'tab_samri', None):
            return 'samri'
        if page is getattr(ui, 'tab_ephys', None) or page is getattr(ui, 'tab', None):
            return 'ephys'
        if page is getattr(ui, 'surgery', None):
            return None
        # The main viewer page (and its time-series popup pages) is shared
        # by trajectory planning, localisation, and SAMRI's registered-image
        # view (Samri.visualize_results reloads the result there).
        if self._trajectory_loaded():
            return 'trajectory'
        if getattr(self.mw, 'LoadMRI', None) is None:
            return None
        if getattr(self.mw, 'Samri', None) is not None:
            return 'samri'
        return 'localization'

    def refresh(self, *_):
        current = self.current_process()
        for key, btn in self.buttons.items():
            btn.setChecked(key == current)

    # -- navigation -------------------------------------------------------

    def _page_for(self, key):
        ui = self.mw.ui
        if key == 'samri':
            return ui.tab_samri
        if key == 'ephys':
            return ui.tab_ephys
        return ui.tabWidget.widget(0)  # main viewer (trajectory/localization)

    def go_to(self, key):
        """Switch to an already-loaded process's page."""
        ui = self.mw.ui
        # The ephys dock is part of the ephys page; it would otherwise
        # stay on top of whatever page you switch to.
        ui.dockWidget_ephys.setVisible(key == 'ephys')
        ui.tabWidget.setCurrentWidget(self._page_for(key))

    def _on_clicked(self, key):
        if self.is_loaded(key) and self.current_process() != key:
            self.go_to(key)
        else:
            kind = next(k for p, _l, _t, k in PROCESSES if p == key)
            self.mw.load_previous_session([kind])
        self.refresh()
