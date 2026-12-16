# This Python file uses the following encoding: utf-8
"""
Top navigation bar: a Home button, then one large button per main process:

    Home | 1 Atlas Registration | 2 Trajectory Planning |
           3 Post-op Electrode Localization | 4 Electrophysiology

Home goes to the Home page (subject, folders, fetching data --
gui_utils/home_page.py). A process button always goes to that process's page,
loaded or not (an empty page if nothing's loaded), then asks what to do:
start a new session or reopen a recent one -- or close the popup to just stay
(also "Continue Current Session" when one's open). It also warns which
open session a new one would close (MainWindow keeps one workflow in memory
at a time, see _free_previous_workflow_state). Each process has its own
colour; the button of the page on screen is filled with it.

Built as a QToolBar on the MainWindow itself, not inside form.ui, on purpose:
core/load_MRI_file.py's restart_gui() rebuilds all of mw.ui (central
widget, menus, tabs) whenever a new main image loads, and a toolbar added
with QMainWindow.addToolBar survives that rebuild. Only the signal
connections to the rebuilt tabWidget have to be redone, which
MainWindow.add_actions() does by calling attach_to_ui() (add_actions runs
both at startup and after every rebuild).
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSizePolicy, QToolBar, QToolButton, QVBoxLayout, QWidget)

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
    ('ephys', "Electrophysiology",
     "Load an ephys recording to view and analyse it with per-channel "
     "anatomical labels.",
     'ephys', theme.PINK),
)

_MANUAL_TIP = ("Place each shank by hand, as in Trajectory Planning, on the registered MRI "
               "or on the atlas.")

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

        # The process last picked in the bar, so its button stays lit on the
        # shared main-viewer page while nothing of it is loaded yet
        # (trajectory vs localisation can't be told apart from the page).
        self._browsing = None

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
        for kind in ('mri', 'trajectory', 'manual_localization', 'samri', 'ephys', 'surgery'):
            mw.register_session_loaded_callback(kind, self._on_session_loaded)

    def _on_session_loaded(self, *_):
        # what's loaded now decides the highlight, not the last click
        self._browsing = None
        self.refresh()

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
        self.install_page_session_buttons()
        self._install_viewer_placeholder()
        self.refresh()

    # -- state ------------------------------------------------------------

    def _trajectory_loaded(self):
        if getattr(self.mw, '_loading_trajectory', False):
            return True  # MainWindow.finish_trajectory_work, mid-load
        load_mri = getattr(self.mw, 'LoadMRI', None)
        planner = getattr(load_mri, 'TrajPlanning', None) if load_mri is not None else None
        # manual electrode localization is a planner too, but belongs to tab 3
        return planner is not None and getattr(planner, 'session_kind', None) != 'manual_localization'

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
        if page is getattr(ui, 'viewerPlaceholder', None):
            return page.property('process')
        if self._browsing in ('trajectory', 'localization'):
            return self._browsing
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
        button = getattr(self.mw.ui, 'sessionBtn_manual_viewer', None)
        if button is not None:
            # the viewer page is shared with trajectory planning, and a planner
            # (a manual localization too) fills the header with its own tools
            planner = getattr(getattr(self.mw, 'LoadMRI', None), 'TrajPlanning', None)
            button.setVisible(current == 'localization' and planner is None)

    # -- navigation -------------------------------------------------------

    def _page_for(self, key):
        ui = self.mw.ui
        if key == 'samri':
            return ui.tab_samri
        if key == 'ephys':
            return ui.tab_ephys
        # Trajectory planning and localisation share the main viewer page,
        # but only one of them can hold it (one MRI workflow at a time). The
        # one that doesn't gets its own empty page, not the other's data.
        other = 'localization' if key == 'trajectory' else 'trajectory'
        if self.is_loaded(other) and not self.is_loaded(key):
            return self._show_placeholder(key, other)
        return ui.tabWidget.widget(0)  # main viewer (trajectory/localization)

    # -- empty page for the viewer process that isn't loaded ----------------

    def _install_viewer_placeholder(self):
        ui = self.mw.ui
        if getattr(ui, 'viewerPlaceholder', None) is not None:
            return
        page = QWidget()
        page.setObjectName('viewerPlaceholder')
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 16, 24, 24)
        v.setSpacing(14)
        bars = {}
        for key in ('trajectory', 'localization'):
            bar = self._session_bar(key)
            bar.setVisible(False)
            bars[key] = bar
        top = QHBoxLayout()
        top.setSpacing(0)
        for bar in bars.values():
            top.addWidget(bar)
        top.addStretch(1)
        v.addLayout(top)
        v.addStretch(1)
        head = QLabel(page)
        head.setObjectName('viewerPlaceholderHead')
        head.setAlignment(Qt.AlignCenter)
        head.setStyleSheet(f"font-size: 18pt; font-weight: 600; color: {theme.TEXT};")
        info = QLabel(page)
        info.setObjectName('viewerPlaceholderInfo')
        info.setAlignment(Qt.AlignCenter)
        info.setWordWrap(True)
        info.setStyleSheet(f"font-size: 13pt; color: {theme.TEXT_DIM};")
        v.addWidget(head)
        v.addWidget(info)
        v.addStretch(2)
        page._bars, page._head, page._info = bars, head, info
        ui.tabWidget.addTab(page, "")
        ui.viewerPlaceholder = page

    def _show_placeholder(self, key, other):
        page = self.mw.ui.viewerPlaceholder
        page.setProperty('process', key)
        for k, bar in page._bars.items():
            bar.setVisible(k == key)
        page._head.setText(f"No {self._label(key)} session open")
        page._info.setText(
            f"Your {self._label(other)} session is still open on its own page. "
            f"Starting or reopening a {self._label(key)} session here closes it "
            f"(you can reopen it later with Open Recent Session).")
        return page

    def go_to(self, key):
        """Switch to an already-loaded process's page."""
        ui = self.mw.ui
        # The ephys dock is part of the ephys page; it would otherwise
        # stay on top of whatever page you switch to.
        ui.dockWidget_ephys.setVisible(key == 'ephys')
        ui.tabWidget.setCurrentWidget(self._page_for(key))

    def go_home(self):
        self._browsing = None
        ui = self.mw.ui
        ui.dockWidget_ephys.setVisible(False)
        ui.tabWidget.setCurrentWidget(ui.tab_home)
        home = getattr(self.mw, 'home', None)
        if home is not None:
            home.refresh_overview()
        self.refresh()

    def _on_home_clicked(self):
        self.go_home()

    def _on_clicked(self, key, via_peer=False):
        """Go to the page, loaded or not, then ask what to do there.
        Trajectory planning and localisation each have their own window in
        this app (gui_utils/peer_window.py), swapped in place: if this
        window holds the other one, or the peer window holds this one,
        switch to the peer."""
        link = getattr(self.mw, 'peer_link', None)
        if not via_peer and link is not None and link.should_switch(key):
            if link.switch_to_peer(key):
                return
        self._browsing = key
        self.go_to(key)
        self.refresh()
        choice = self.ask_session(key)
        kind = self._kind(key)
        if choice == 'new':
            self.mw._open_new_session(kind)
        elif choice == 'manual':
            self.mw._open_new_session('manual_localization')
        elif choice == 'recent':
            self.mw.load_previous_session(self._recent_kinds(key))
        self.refresh()

    # -- session popup ----------------------------------------------------

    @staticmethod
    def _kind(key):
        return next(k for p, _l, _t, k, _c in PROCESSES if p == key)

    @classmethod
    def _recent_kinds(cls, key):
        return [cls._kind(key)] + (['manual_localization'] if key == 'localization' else [])

    @staticmethod
    def _label(key):
        return next(l for p, l, _t, _k, _c in PROCESSES if p == key)

    def sessions_closed_by_new(self, key):
        """Labels of the open sessions that starting a new <key> session
        would close or replace (mirrors MainWindow._open_new_session ->
        _free_previous_workflow_state, and restart_gui replacing the main
        image for trajectory/localisation)."""
        return [self._label(other) for other, *_ in PROCESSES if self.is_loaded(other)]

    def ask_session(self, key):
        """The popup shown after landing on a process page. Returns 'new',
        'manual' (localization by hand), 'recent', or None -- closing the window (or Esc, or "Continue Current
        Session" when one's open) just stays on the page as it is."""
        label = self._label(key)
        loaded = self.is_loaded(key)
        dlg = QDialog(self.mw)
        dlg.setWindowTitle(label)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        if loaded:
            head = f"<b>{label}</b>: a session is open."
            info = "Continue with it, start a new one, or reopen a recent one."
        else:
            head = f"<b>{label}</b>: no session is open, so this page is empty."
            info = ("Start a new session or reopen a recent one, or close this window "
                    "to look around. Click this process again in the bar any time to "
                    "get back here.")
        closed = self.sessions_closed_by_new(key)
        if closed:
            many = len(closed) > 1
            info += ("<br><br><b>Note:</b> starting or reopening a session closes the open "
                     f"{', '.join(closed)} session{'s' if many else ''} (you can reopen "
                     f"{'them' if many else 'it'} later from Open Recent Session).")
        for text in (head, info):
            lab = QLabel(text, dlg)
            lab.setWordWrap(True)
            lab.setMinimumWidth(520)
            layout.addWidget(lab)

        row = QHBoxLayout()
        row.addStretch(1)
        choice = {'value': None}

        def add(text, value):
            btn = QPushButton(text, dlg)
            btn.setMinimumHeight(36)
            btn.setMinimumWidth(btn.fontMetrics().horizontalAdvance(text) + 40)
            def pick():
                choice['value'] = value
                dlg.accept()
            btn.clicked.connect(pick)
            row.addWidget(btn)
            return btn

        if loaded:
            stay = add("Continue Current Session", None)
        add("Open Recent Session…", 'recent')
        if key == 'localization':
            manual = add("Place Electrodes Manually…", 'manual')
            manual.setToolTip(_MANUAL_TIP)
        new = add("Start New Session", 'new')
        (stay if loaded else new).setDefault(True)
        layout.addLayout(row)
        dlg.exec()
        return choice['value']

    # -- per-page session buttons -------------------------------------------

    def install_page_session_buttons(self):
        """Put "Open Recent Session…" / "Start New Session" in the top-left
        header of each process page (Atlas Registration, the MRI viewer used
        by trajectory planning and localisation, E-phys). Done per mw.ui
        build -- restart_gui() recreates these pages, attach_to_ui() calls
        this again for the new ones."""
        ui = self.mw.ui
        if getattr(ui, '_session_buttons_installed', False):
            return
        ui._session_buttons_installed = True
        ui.horizontalLayout_samriHeader.insertWidget(0, self._session_bar('samri'))
        # viewer + ephys: the header cell holds the "File loaded: ..." label;
        # the buttons go in front of it, in the same cell
        self._prepend_to_cell(ui.gridLayout_70, ui.file_name_displayed, self._session_bar(None))
        ephys_bar = self._session_bar('ephys')
        self._add_dock_button(ephys_bar)
        self._prepend_to_cell(ui.tab_ephys.layout(), ui.textEdit_ephys, ephys_bar)

    @staticmethod
    def _prepend_to_cell(grid, label, bar):
        row, col, rowspan, colspan = grid.getItemPosition(grid.indexOf(label))
        grid.removeWidget(label)
        cell = QWidget(label.parentWidget())
        cell.setObjectName(f"sessionCell_{label.objectName()}")
        h = QHBoxLayout(cell)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(bar)
        h.addWidget(label, 1)
        grid.addWidget(cell, row, col, rowspan, colspan)

    def _session_bar(self, key):
        """key None: the shared MRI viewer page -- the process is decided at
        click time (trajectory planning or localisation)."""
        bar = QWidget()
        bar.setObjectName(f"sessionBar_{key or 'viewer'}")
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        for what, text, tip in (
                ('recent', "Open Recent Session…", "Reopen a recently used session of this process."),
                ('new', "Start New Session", "Start a new session of this process "
                                             "(closes another process's open session).")):
            btn = QPushButton(text, bar)
            btn.setObjectName(f"sessionBtn_{what}_{key or 'viewer'}")
            btn.setToolTip(tip)
            btn.setMinimumHeight(30)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key, w=what: self._page_session(k, w))
            h.addWidget(btn)
        if key in (None, 'localization'):
            btn = QPushButton("Place Electrodes Manually…", bar)
            btn.setObjectName(f"sessionBtn_manual_{key or 'viewer'}")
            btn.setToolTip(_MANUAL_TIP)
            btn.setMinimumHeight(30)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False: self._page_session('localization', 'manual'))
            h.addWidget(btn)
            if key is None:
                self.mw.ui.sessionBtn_manual_viewer = btn
        bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return bar

    def _add_dock_button(self, bar):
        """"View E-phys Data": brings the e-phys trace panel (a dock) back
        after it was closed with its X. Shown only while the dock is hidden."""
        ui = self.mw.ui
        dock = ui.dockWidget_ephys
        btn = QPushButton("View E-phys Data", bar)
        btn.setObjectName('sessionBtn_viewDock_ephys')
        btn.setToolTip("Show the e-phys trace panel again (it was closed).")
        btn.setMinimumHeight(30)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(f"QPushButton {{ color: {theme.PINK}; border-color: {theme.PINK}; }}")

        def reopen():
            dock.setFloating(False)
            dock.show()
            dock.raise_()
            btn.setVisible(False)

        btn.clicked.connect(reopen)
        bar.layout().addWidget(btn)
        btn.setVisible(False)
        dock.visibilityChanged.connect(lambda visible: btn.setVisible(not visible))

    def _viewer_process(self):
        current = self.current_process()
        return current if current in ('trajectory', 'localization') else 'localization'

    def _page_session(self, key, what):
        key = key or self._viewer_process()
        kind = 'manual_localization' if what == 'manual' else self._kind(key)
        if what in ('new', 'manual'):
            others = [self._label(o) for o, *_ in PROCESSES if o != key and self.is_loaded(o)]
            if others:
                answer = QMessageBox.question(
                    self.mw, f"Start a new {self._label(key)} session?",
                    f"Starting a new {self._label(key)} session closes the open "
                    f"{', '.join(others)} session{'s' if len(others) > 1 else ''}.\n\n"
                    "You can reopen it later with Open Recent Session. Continue?")
                if answer != QMessageBox.Yes:
                    return
            self.mw._open_new_session(kind)
        else:
            self.mw.load_previous_session(self._recent_kinds(key))
        self.refresh()

