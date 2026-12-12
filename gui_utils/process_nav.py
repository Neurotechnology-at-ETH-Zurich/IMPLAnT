# This Python file uses the following encoding: utf-8
"""
Top navigation bar: a Home button, then one large button per main process:

    Home | 1 Atlas Registration | 2 Trajectory Planning |
           3 Post-op Electrode Localization | 4 E-phys Data Visualization

Home goes to the Home page (subject, folders, fetching data --
gui_utils/home_page.py). A process button goes to that process's page if it's
already loaded; otherwise (or if you're already on its page) it opens the
same Load Previous Session picker as the matching menu entry, to reopen a
recent session or start a new one. Each process has its own colour; the
button of the page on screen is filled with it.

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

from gui_utils import theme

# (key, button label, tooltip, load_previous_session kind, colour)
PROCESSES = (
    ('samri', "Atlas Registration",
     "Register the subject's MRI to the reference atlas (SAMRI): bias "
     "correction and ANTs registration. Fetch the data on the Home page first.",
     'samri', theme.CYAN),
    ('trajectory', "Trajectory Planning",
     "Plan electrode trajectories on a registered pre-surgical MRI and "
     "export a Trajectory Report.",
     'trajectory', theme.GREEN),
    ('localization', "Post-op Electrode Localization",
     "Load a post-implant MRI and localise the electrodes with MRID-tag "
     "labels (Time-Series Tools menu, after loading).",
     'mri', theme.ORANGE),
    ('ephys', "E-phys Data Visualization",
     "Load an ephys recording to view and analyse it with per-channel "
     "anatomical labels.",
     'ephys', theme.PINK),
)

_BAR_STYLE = f"""
QToolBar#processNavBar {{
    spacing: 10px;
    padding: 14px 14px 12px 14px;
    border: none;
    border-bottom: 1px solid {theme.BORDER_SOFT};
    background-color: {theme.BG_PANEL};
}}
QToolBar#processNavBar QToolButton {{
    font-size: 15pt;
    font-weight: bold;
    min-height: 44px;
    padding: 6px 14px;
    border-radius: 8px;
}}
QToolBar#processNavBar QToolButton#processNav_home {{
    background-color: {theme.BG_RAISED};
    color: {theme.PURPLE};
    border: 1px solid {theme.BORDER};
    border-bottom: 4px solid {theme.PURPLE};
    padding: 6px 18px;
}}
QToolBar#processNavBar QToolButton#processNav_home:hover {{
    background-color: {theme.BG_HOVER};
    border-color: {theme.PURPLE};
}}
QToolBar#processNavBar QToolButton#processNav_home:checked {{
    background-color: {theme.PURPLE};
    color: {theme.BG};
    border-color: {theme.PURPLE};
}}
"""

# Per process: dark fill, neon text and bottom edge in its colour; filled
# with the colour when its page is on screen.
_BUTTON_STYLE = """
QToolBar#processNavBar QToolButton#processNav_{key} {{
    background-color: {raised};
    color: {colour};
    border: 1px solid {border};
    border-bottom: 4px solid {colour};
}}
QToolBar#processNavBar QToolButton#processNav_{key}:hover {{
    background-color: {hover};
    border-color: {colour};
}}
QToolBar#processNavBar QToolButton#processNav_{key}:checked {{
    background-color: {colour};
    color: {bg};
    border-color: {colour};
}}
"""


def _style():
    return _BAR_STYLE + "".join(
        _BUTTON_STYLE.format(key=key, colour=colour, raised=theme.BG_RAISED,
                             border=theme.BORDER, hover=theme.BG_HOVER, bg=theme.BG)
        for key, _l, _t, _k, colour in PROCESSES)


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
        self.setStyleSheet(_style())

        self.home_button = self._make_button(
            'home', "⌂  Home",
            "Subject, data folders and fetching MRI data from the scanner server.")
        self.home_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.home_button.clicked.connect(lambda _checked=False: self._on_home_clicked())
        self.addWidget(self.home_button)

        self.buttons = {}
        for number, (key, label, tooltip, _kind, _colour) in enumerate(PROCESSES, start=1):
            btn = self._make_button(key, f"{number}  {label}", tooltip)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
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

    def _make_button(self, key, text, tooltip):
        btn = QToolButton(self)
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setObjectName(f"processNav_{key}")
        return btn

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

    def on_home(self):
        home = getattr(self.mw.ui, 'tab_home', None)
        return home is not None and self.mw.ui.tabWidget.currentWidget() is home

    def current_process(self):
        """Which process the page currently on screen belongs to, or None
        (Home, nothing loaded yet, or the Intraoperative tab)."""
        ui = self.mw.ui
        page = ui.tabWidget.currentWidget()
        if page is getattr(ui, 'tab_samri', None):
            return 'samri'
        if page is getattr(ui, 'tab_ephys', None) or page is getattr(ui, 'tab', None):
            return 'ephys'
        if page is getattr(ui, 'surgery', None) or page is getattr(ui, 'tab_home', None):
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
        self.home_button.setChecked(self.on_home())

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

    def go_home(self):
        ui = self.mw.ui
        ui.dockWidget_ephys.setVisible(False)
        ui.tabWidget.setCurrentWidget(ui.tab_home)
        home = getattr(self.mw, 'home', None)
        if home is not None:
            home.refresh_overview()
        self.refresh()

    def _on_home_clicked(self):
        self.go_home()

    def _on_clicked(self, key):
        if self.is_loaded(key) and self.current_process() != key:
            self.go_to(key)
        else:
            kind = next(k for p, _l, _t, k, _c in PROCESSES if p == key)
            self.mw.load_previous_session([kind])
        self.refresh()
