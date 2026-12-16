# This Python file uses the following encoding: utf-8
"""
Smoke/regression tests for MainWindow's extension API (register_tab,
register_menu_action, load_split_ui, register_session_loaded_callback,
register_module) and the dock-closing/memory-eviction work built on top of
it -- see CONTRIBUTING.md's "Adding your own tab/tool to MainWindow" section
for the API itself.

These codify checks that were, until this suite existed, only ever run by
hand (construct MainWindow offscreen, inspect it, throw the script away) --
several real bugs during this codebase's own tab-extraction work (a missing
import, a broken icon path, a tab-count regression) were only caught because
someone remembered to manually repeat that check after each change. This
suite exists so that stops being necessary.

Deliberately construction/control-flow level only -- see conftest.py's `mw`
fixture docstring for why (no display here, and real VTK needs one). Nothing
here loads an actual MRI/ephys/SAMRI file or renders anything; a handful of
tests fake just enough of LoadMRI's shape (via unittest.mock.MagicMock) to
exercise the surrounding Python logic without touching real VTK objects.
Anything that actually renders still needs a manual check against the real
app (CONTRIBUTING.md's "Testing" section).
"""
from unittest.mock import MagicMock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget


ORIGINAL_TAB_TITLES = [
    "MRI Images",
    "Popups for Time-Series Data",
    "Popups for Time-Series Data II",
    "Ephys",
    "Popups for ephys",
    "Atlas Registration",
    "Intraoperative",
    "Home",
]


def test_constructs_without_exception(mw):
    assert mw is not None


def test_original_tab_layout_preserved(mw):
    """The 4 tabs split out of form.ui into standalone .ui files (tab_ephys,
    tab_samri, surgery, plus the earlier popup tabs) must land back in
    exactly their original order/titles once load_split_ui/register_tab
    re-attach them."""
    # process_nav's empty viewer page (viewerPlaceholder) comes after them
    tabs = mw.ui.tabWidget
    pages = [i for i in range(tabs.count()) if tabs.widget(i) is not mw.ui.viewerPlaceholder]
    assert tabs.indexOf(mw.ui.viewerPlaceholder) == tabs.count() - 1
    assert len(pages) == len(ORIGINAL_TAB_TITLES)
    titles = [tabs.tabText(i) for i in pages]
    assert titles == ORIGINAL_TAB_TITLES


def test_split_tab_widgets_resolve_by_original_name(mw):
    """self.ui.<name> must keep working for every tab split out of form.ui --
    load_split_ui flattens the sub-form's widgets onto self.ui by name, so a
    tab renamed during extraction (e.g. Designer's default "Form") instead
    of kept as its original objectName would silently break this."""
    for name in ("tab_ephys", "tab_samri", "surgery", "tab_home"):
        assert hasattr(mw.ui, name), f"self.ui.{name} did not resolve"


def test_promoted_and_native_widgets_resolve(mw):
    """Widgets promoted in Designer (QVTKRenderWindowInteractor, QVideoWidget)
    or dynamically reparented into docks (native="true" containers) must
    survive a tab's move into its own .ui file the same way plain widgets
    do."""
    for name in ("vtkWidget_ephys", "widget_video", "widget", "widget_axialView"):
        assert hasattr(mw.ui, name), f"self.ui.{name} did not resolve"


def test_icons_load(mw):
    """Icons set via a relative file path (not a .qrc resource) get rewritten
    by Designer relative to wherever a widget's .ui file now lives when it's
    moved into a new one -- this is what actually broke during this
    project's own tab extractions, twice. Guards against it regressing on
    the next one."""
    for name in ("pushButton_questionmark_2", "pushButton_questionmark_samri",
                 "change_perspective_vis3D_2"):
        icon = getattr(mw.ui, name).icon()
        assert not icon.isNull(), f"{name}'s icon failed to load"


def test_extension_api_present(mw):
    for method in ("register_tab", "register_menu_action", "load_split_ui",
                   "register_session_loaded_callback", "register_module"):
        assert callable(getattr(mw, method, None)), f"MainWindow.{method} missing"


def test_register_module_plain_name(mw):
    class Foo:
        pass
    foo = Foo()
    mw.register_module('some_test_module', foo)
    assert mw.some_test_module is foo
    assert mw._registered_modules['some_test_module'] is foo


def test_register_module_dotted_name(mw):
    """register_module('LoadMRI.TrajPlanning', ...) must set the attribute on
    self.LoadMRI, not on self -- TrajPlanning only exists while an MRI is
    loaded, and several places look it up via self.LoadMRI.TrajPlanning."""
    mw.LoadMRI = MagicMock()
    traj = MagicMock()
    mw.register_module('LoadMRI.TrajPlanning', traj)
    assert mw.LoadMRI.TrajPlanning is traj
    assert mw._registered_modules['LoadMRI.TrajPlanning'] is traj


def test_close_tool_docks_detaches_on_full_restart(mw):
    """A dock closed during a full restart (an actual self.ui rebuild) must
    be immediately unreachable via findChild -- otherwise a subsequent
    initialize_paintbrush/_measurement/_segmentation's own "does this dock
    already exist" check can resurrect the stale one, wired to the
    just-replaced self.ui/LoadMRI, instead of building a fresh one."""
    dock = QDockWidget('Measurement', mw)
    dock.setObjectName('dock_measurement')
    mw.addDockWidget(Qt.RightDockWidgetArea, dock)
    mw._close_tool_docks(full_restart=True)
    assert mw.findChild(QDockWidget, 'dock_measurement') is None


def test_close_tool_docks_full_restart_false_just_hides(mw):
    """Switching workflows (not rebuilding self.ui) should close the dock
    without detaching it -- its content still belongs to the same self.ui."""
    dock = QDockWidget('Measurement', mw)
    dock.setObjectName('dock_measurement')
    mw.addDockWidget(Qt.RightDockWidgetArea, dock)
    mw._close_tool_docks(full_restart=False)
    assert mw.findChild(QDockWidget, 'dock_measurement') is dock


def test_free_previous_workflow_state_clears_ephys_and_samri(mw):
    mw.Samri = object()
    mw.register_module('Samri', mw.Samri)
    mw._free_previous_workflow_state('ephys')
    assert mw.Samri is None
    assert 'Samri' not in mw._registered_modules, "stale registry entry after freeing Samri"

    mw.Ephys = object()
    mw.register_module('Ephys', mw.Ephys)
    mw._free_previous_workflow_state('samri')
    assert mw.Ephys is None
    assert 'Ephys' not in mw._registered_modules, "stale registry entry after freeing Ephys"


def test_free_previous_workflow_state_calls_teardown(mw):
    calls = []

    class FakeModule:
        def teardown(self):
            calls.append('called')

    mw.Samri = FakeModule()
    mw._free_previous_workflow_state('ephys')
    assert calls == ['called']


def test_free_previous_workflow_state_leaves_surgery_alone(mw):
    """SurgeryController is deliberately session-long -- never freed by a
    workflow switch, unlike Ephys/Samri."""
    mw.surgery = object()
    mw._free_previous_workflow_state('ephys')
    assert mw.surgery is not None


def test_evict_load_mri_noop_without_loadmri(mw):
    assert not hasattr(mw, 'LoadMRI')
    mw._evict_load_mri()  # must not raise


def test_evict_load_mri_skips_when_trajectory_planning_active(mw):
    """Evicting LoadMRI while trajectory planning is active would throw away
    expensive-to-rebuild state just because the user peeked at another tab
    -- must be a no-op in that case."""
    fake = MagicMock()
    fake.TrajPlanning = MagicMock()
    mw.LoadMRI = fake
    mw._evict_load_mri()
    assert mw.LoadMRI is fake


def test_evict_load_mri_frees_and_snapshots_view_state(mw):
    class FakeVolume:
        is_4d = True
        file_path = '/tmp/mrid_gui_test_fake_file.nii.gz'

    fake = MagicMock()
    fake.vtk_widgets = {0: {'axial': MagicMock(), 'coronal': MagicMock(), 'sagittal': MagicMock()}}
    fake.minimap.minimap_renderers = {0: {'axial': MagicMock()}}
    fake.renderers = {0: {'axial': MagicMock()}}
    cursor_ui = {'scroll_0': MagicMock(), 'scroll_1': MagicMock(), 'scroll_2': MagicMock()}
    for i in range(3):
        for axis in ('x', 'y', 'z'):
            cursor_ui[f'spin_{axis}{i}'] = MagicMock()
    fake.cursor_ui = cursor_ui
    fake.volumes = [FakeVolume()]
    fake.TrajPlanning = None
    mw.LoadMRI = fake

    mw._evict_load_mri()
    assert mw.LoadMRI is None
    assert FakeVolume.file_path in mw._session_view_cache


def test_teardown_load_mri_pops_trajplanning_registry_entry(mw):
    class FakeVolume:
        is_4d = True
        file_path = '/tmp/mrid_gui_test_fake_file2.nii.gz'

    fake = MagicMock()
    fake.vtk_widgets = {0: {'axial': MagicMock()}}
    fake.minimap.minimap_renderers = {0: {'axial': MagicMock()}}
    fake.renderers = {0: {'axial': MagicMock()}}
    cursor_ui = {'scroll_0': MagicMock(), 'scroll_1': MagicMock(), 'scroll_2': MagicMock()}
    for i in range(3):
        for axis in ('x', 'y', 'z'):
            cursor_ui[f'spin_{axis}{i}'] = MagicMock()
    fake.cursor_ui = cursor_ui
    fake.volumes = [FakeVolume()]
    traj = MagicMock()
    traj.tp3d_window = None
    fake.TrajPlanning = traj
    mw.LoadMRI = fake
    mw._registered_modules['LoadMRI.TrajPlanning'] = traj

    mw._teardown_load_mri(delete_windows=True)
    assert mw.LoadMRI is None
    assert 'LoadMRI.TrajPlanning' not in mw._registered_modules, \
        "stale registry entry after LoadMRI teardown"


def test_measurement_teardown_clears_state(mw):
    from core.measurement import Measurement
    m = Measurement(MagicMock(), None)
    m.measurement_lines = ['fake']
    mw.register_module('Measurement', m)
    mw._teardown_registered_modules()
    assert m.measurement_lines == []


def test_finish_mri_load_updates_ui_and_notifies(mw):
    mw.LoadMRI = MagicMock()
    notified = []
    mw._notify_session_loaded = lambda kind: notified.append(kind)

    mw._finish_mri_load('/tmp/some_4d_file.nii.gz', 'axial', is_4d=True)

    assert notified == ['mri']
    assert mw.ui.comboBox_resamplefiles.itemText(0) == 'some_4d_file.nii.gz'
    assert mw.ui.groupBox_data0.title() == 'View: AXIAL'
    assert mw.ui.data_4d_3d.currentIndex() == 0
    assert mw.ui.tabWidget.currentIndex() == 0


# --- Process navigation bar (gui_utils/process_nav.py) -----------------------

PROCESS_NAV_LABELS = [
    "1  Atlas Registration",
    "2  Trajectory Planning",
    "3  Post-op Electrode Localization",
    "4  Electrophysiology",
]


def test_process_nav_has_four_buttons_in_order(mw):
    labels = [btn.text() for btn in mw.process_nav.buttons.values()]
    assert labels == PROCESS_NAV_LABELS
    assert mw.process_nav.parent() is mw
    # starts on Home: Home highlighted, no process
    assert mw.ui.tabWidget.currentWidget() is mw.ui.tab_home
    assert mw.process_nav.home_button.isChecked()
    assert not any(btn.isChecked() for btn in mw.process_nav.buttons.values())


def test_process_nav_goes_to_empty_page_then_asks(mw):
    """Nothing loaded: a click still opens the process's page (empty), then
    asks; closing the popup (None) leaves you there with nothing loaded."""
    nav = mw.process_nav
    asked, calls = [], []
    nav.ask_session = lambda key: asked.append(key)          # -> None: stay
    mw.load_previous_session = lambda kinds=None, is_4d=None: calls.append(kinds)
    mw._open_new_session = lambda kind: calls.append(kind)
    expected_page = {'samri': mw.ui.tab_samri, 'trajectory': mw.ui.tabWidget.widget(0),
                     'localization': mw.ui.tabWidget.widget(0), 'ephys': mw.ui.tab_ephys}
    for key, btn in nav.buttons.items():
        btn.click()
        assert mw.ui.tabWidget.currentWidget() is expected_page[key], key
        assert nav.buttons[key].isChecked(), key
        assert sum(b.isChecked() for b in nav.buttons.values()) == 1
    assert asked == ['samri', 'trajectory', 'localization', 'ephys']
    assert calls == [], "staying must not load or start anything"
    # Home still works from an empty page
    nav.home_button.click()
    assert mw.ui.tabWidget.currentWidget() is mw.ui.tab_home
    assert not any(b.isChecked() for b in nav.buttons.values())


def test_process_nav_popup_choices_start_or_reopen(mw):
    nav = mw.process_nav
    calls = []
    mw.load_previous_session = lambda kinds=None, is_4d=None: calls.append(('recent', kinds))
    mw._open_new_session = lambda kind: calls.append(('new', kind))
    nav.ask_session = lambda key: 'new'
    nav.buttons['localization'].click()
    nav.ask_session = lambda key: 'recent'
    nav.buttons['ephys'].click()
    assert calls == [('new', 'mri'), ('recent', ['ephys'])]


def test_process_nav_switches_to_loaded_process_page(mw):
    nav = mw.process_nav
    nav.ask_session = lambda key: None                       # Continue Current Session
    mw.Ephys = MagicMock()
    mw.ui.tabWidget.setCurrentIndex(0)
    nav.buttons['ephys'].click()
    assert mw.ui.tabWidget.currentWidget() is mw.ui.tab_ephys
    assert mw.ui.dockWidget_ephys.isVisibleTo(mw)
    assert nav.buttons['ephys'].isChecked()


def test_process_nav_warns_which_sessions_a_new_one_closes(mw):
    nav = mw.process_nav
    assert nav.sessions_closed_by_new('samri') == []
    mw.Ephys = MagicMock()
    assert nav.sessions_closed_by_new('samri') == ['Electrophysiology']


def test_process_nav_highlight_on_main_viewer(mw):
    nav = mw.process_nav
    mw.ui.tabWidget.setCurrentIndex(0)
    mw.LoadMRI = MagicMock(TrajPlanning=None)
    nav.refresh()
    assert nav.current_process() == 'localization'
    mw.LoadMRI.TrajPlanning = MagicMock()
    nav.refresh()
    assert nav.current_process() == 'trajectory'
    assert nav.buttons['trajectory'].isChecked()
    assert not nav.buttons['localization'].isChecked()


def test_process_nav_reattaches_after_add_actions(mw):
    """restart_gui() rebuilds self.ui and re-runs add_actions(); the toolbar
    must follow the new tabWidget rather than the discarded one."""
    nav = mw.process_nav
    mw.Ephys = MagicMock()
    mw.add_actions()
    mw.ui.tabWidget.setCurrentWidget(mw.ui.tab_ephys)
    assert nav.buttons['ephys'].isChecked()
    assert len(mw.findChildren(type(nav))) == 1


# --- Home page (gui_utils/home_page.py) --------------------------------------

def test_fetch_controls_live_on_home_page(mw):
    """The fetch widgets moved from the Atlas Registration tab to Home, under
    their original names (samri_main.SAMRI_InputDialog drives them)."""
    for name in ("lineEdit_animalid", "lineEdit_rawBase", "lineEdit_server",
                 "lineEdit_password", "pushButton_fetch", "pushButton_continue",
                 "pushButton_re_fetch", "pushButton_credentials", "checkBox_bidsflag"):
        widget = getattr(mw.ui, name)
        assert mw.ui.tab_home.isAncestorOf(widget), name
        assert not mw.ui.tab_samri.isAncestorOf(widget), name


def test_home_button_and_atlas_registration_start(mw):
    mw.ui.tabWidget.setCurrentIndex(0)
    mw.process_nav.home_button.click()
    assert mw.ui.tabWidget.currentWidget() is mw.ui.tab_home
    mw.ui.tabWidget.setCurrentIndex(0)
    mw.show_samri_step_popup = lambda: None
    assert mw.initialize_samri() is True            # "Start New Session" -> Home
    assert mw.ui.tabWidget.currentWidget() is mw.ui.tab_home


def test_session_survives_ui_rebuild(mw):
    """restart_gui() rebuilds self.ui (Home page included) on every new main
    image -- the Animal ID typed on Home must come back."""
    mw.ui.lineEdit_animalid.setText("A123")
    assert mw.session['animal_id'] == "A123"
    old_home = mw.ui.tab_home
    from ui_form import Ui_MainWindow
    mw.ui = Ui_MainWindow()
    mw.ui.setupUi(mw)
    mw._add_home_page()
    assert mw.ui.tab_home is not old_home
    assert mw.ui.lineEdit_animalid.text() == "A123"


def test_animal_overview_and_file_picker_folder(tmp_path, monkeypatch):
    import paths_config
    from gui_utils.home_page import scan_animal, overview_html
    data, raw = tmp_path / "DATA", tmp_path / "raw"
    ses = data / "sub-A1" / "ses-pre"
    (ses / "anat").mkdir(parents=True)
    (ses / "anat" / "sub-A1_T2w.nii.gz").touch()
    (ses / "anat" / "sub-A1_T2w-mask.nii.gz").touch()      # masks aren't scans
    (ses / "registration").mkdir()
    (ses / "registration" / "output_Composite.h5").touch()
    (ses / "ephys").mkdir()
    (ses / "ephys" / "rec.dat").touch()
    (raw / "A1").mkdir(parents=True)

    info = scan_animal(str(data), str(raw), "A1")
    assert info['exists'] and info['fetched']
    assert info['sessions'] == [{'name': 'ses-pre', 'mri': 1, 'registered': True, 'ephys': 1}]
    assert "ses-pre" in overview_html(info, "A1")
    assert scan_animal(str(data), str(raw), "sub-A1")['exists']    # 'sub-' prefix accepted
    assert not scan_animal(str(data), str(raw), "B2")['exists']

    monkeypatch.setitem(paths_config._paths, 'raw_base', str(data))
    paths_config.set_session_animal("A1")
    try:
        assert paths_config.get_raw_base() == str(data / "sub-A1")
        paths_config.set_session_animal("B2")                       # no folder yet
        assert paths_config.get_raw_base() == str(data)
    finally:
        paths_config.set_session_animal("")


# --- per-page session buttons (process_nav.install_page_session_buttons) ----

def _page_buttons(mw, page):
    from PySide6.QtWidgets import QPushButton
    return {b.objectName(): b for b in page.findChildren(QPushButton)
            if b.objectName().startswith('sessionBtn_')}


def test_each_process_page_has_session_buttons(mw):
    for page, suffix in ((mw.ui.tab_samri, 'samri'), (mw.ui.tabWidget.widget(0), 'viewer'),
                         (mw.ui.tab_ephys, 'ephys')):
        names = set(_page_buttons(mw, page))
        assert {f'sessionBtn_recent_{suffix}', f'sessionBtn_new_{suffix}'} <= names, suffix
    # still installed (once) after a UI rebuild re-runs add_actions
    mw.add_actions()
    assert len([n for n in _page_buttons(mw, mw.ui.tab_samri) if n.endswith('_samri')]) == 2


def test_page_session_buttons_act_on_their_process(mw):
    calls = []
    mw._open_new_session = lambda kind: calls.append(('new', kind))
    mw.load_previous_session = lambda kinds=None, is_4d=None: calls.append(('recent', kinds))
    _page_buttons(mw, mw.ui.tab_samri)['sessionBtn_new_samri'].click()
    _page_buttons(mw, mw.ui.tab_ephys)['sessionBtn_recent_ephys'].click()
    nav = mw.process_nav
    nav.ask_session = lambda key: None
    nav.buttons['trajectory'].click()            # viewer page, as trajectory planning
    _page_buttons(mw, mw.ui.tabWidget.widget(0))['sessionBtn_new_viewer'].click()
    assert calls == [('new', 'samri'), ('recent', ['ephys']), ('new', 'trajectory')]


def test_atlas_registration_run_panel_follows_settings(mw):
    assert not mw.ui.frame_samri_run.isEnabled()
    for name in ('pushButton_register', 'pushButton_biascorrection', 'pushButton_regParams',
                 'checkBox_elastic', 'checkBox_presurgery'):
        assert mw.ui.frame_samri_run.isAncestorOf(getattr(mw.ui, name)), name


def test_analyze_lfp_popup_holds_ripple_and_theta_controls(mw):
    dlg = mw.lfp_analysis_dialog
    assert mw.ui.gridLayout_69.indexOf(mw.ui.pushButton_analyzeLFP) >= 0
    for name in ('groupBox_67', 'groupBox_1', 'pushButton_addRipple', 'pushButton_next_theta'):
        assert dlg.isAncestorOf(getattr(mw.ui, name)), name
        assert not mw.ui.Dock_ephys.isAncestorOf(getattr(mw.ui, name)), name
    mw.ui.pushButton_analyzeLFP.click()
    assert dlg.isVisible()
    dlg.reject()
    # run buttons follow the menu actions' enabled state
    from PySide6.QtWidgets import QPushButton
    run = dlg.findChild(QPushButton, 'pushButton_run_actionRippl_AI')
    mw.ui.actionRippl_AI.setEnabled(False)
    assert not run.isEnabled()
    mw.ui.actionRippl_AI.setEnabled(True)
    assert run.isEnabled()
    # survives a rebuild of the hooks without duplicating
    mw.add_actions()
    assert mw.lfp_analysis_dialog is dlg


def test_empty_vtk_views_get_a_backdrop_that_leaves_renderers_alone(mw):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QPaintEvent
    from PySide6.QtCore import QRect
    w = mw.ui.vtkWidget_data00
    filt = w._blank_filter
    rw = w.GetRenderWindow()
    assert rw.GetRenderers().GetNumberOfItems() == 0
    # no renderer: paint is handled (backdrop) and nothing stays attached
    rendered = []
    rw.Render = lambda: rendered.append(rw.GetRenderers().GetNumberOfItems())
    assert filt.eventFilter(w, QPaintEvent(QRect(0, 0, 10, 10))) is True
    assert rendered == [1] and rw.GetRenderers().GetNumberOfItems() == 0
    # once the app adds a renderer, painting is left to VTK
    from vtkmodules.vtkRenderingCore import vtkRenderer
    real = vtkRenderer()
    rw.AddRenderer(real)
    assert filt.eventFilter(w, QPaintEvent(QRect(0, 0, 10, 10))) is False
    assert rw.GetRenderers().GetFirstRenderer() is real
    rw.RemoveRenderer(real)


def test_view_ephys_data_button_reopens_closed_dock(mw):
    from PySide6.QtWidgets import QPushButton
    dock = mw.ui.dockWidget_ephys
    btn = mw.ui.tab_ephys.findChild(QPushButton, 'sessionBtn_viewDock_ephys')
    assert btn.isHidden()
    dock.close()
    dock.visibilityChanged.emit(False)     # window isn't shown in tests
    assert not btn.isHidden()
    btn.click()
    assert not dock.isHidden() and btn.isHidden()


def test_lfp_tabs_are_two_rows_of_buttons_synced_with_the_tab_widget(mw):
    tabs, group = mw.ui.tabWidget_LFP, mw.ui.lfpTabButtons
    assert tabs.tabBar().isHidden()
    assert len(group.buttons()) == tabs.count() >= 4
    group.button(2).click()
    assert tabs.currentIndex() == 2
    tabs.setCurrentIndex(0)
    assert group.button(0).isChecked() and not group.button(2).isChecked()


def test_atlas_space_planning_uses_original_atlas_unless_resample_ticked(mw, monkeypatch):
    from trajectory_planning.file_input_output import FileInput
    dlg = FileInput(mw)
    # MRI mode: always resampled, no atlas checkbox
    assert dlg.checkBox_resample_atlas.isHidden()
    assert dlg.get_values()[2] == 0.05
    # atlas mode: unticked by default -> no spacing, spinbox greyed out
    dlg.checkBox_atlas_space.setChecked(True)
    assert not dlg.checkBox_resample_atlas.isHidden()
    assert not dlg.checkBox_resample_atlas.isChecked()
    assert not dlg.spinbox.isEnabled()
    main_file, _, spacing, _, use_atlas = dlg.get_values()
    assert use_atlas and spacing is None
    # ticked -> resample at the chosen spacing
    dlg.checkBox_resample_atlas.setChecked(True)
    dlg.spinbox.setValue(30)
    assert dlg.spinbox.isEnabled() and dlg.get_values()[2] == 0.03
    # no spacing: the original file is used and no resample worker runs
    import main_window as m
    monkeypatch.setattr(m, '_run_trajectory_worker_subprocess',
                        lambda payload: (_ for _ in ()).throw(AssertionError('resampled')))
    assert mw._resample_for_trajectory_planning((main_file, [], None, 'x', True)) == main_file


def test_trajectory_and_localization_pages_are_separate(mw):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QPushButton
    nav = mw.process_nav
    nav.ask_session = lambda key: None
    viewer = mw.ui.tabWidget.widget(0)
    placeholder = mw.ui.viewerPlaceholder
    # nothing loaded: both use the (empty) viewer
    nav.buttons['localization'].click()
    assert mw.ui.tabWidget.currentWidget() is viewer
    # a trajectory session holds the viewer
    mw.LoadMRI = SimpleNamespace(TrajPlanning=object())
    try:
        nav.buttons['trajectory'].click()
        assert mw.ui.tabWidget.currentWidget() is viewer
        assert nav.current_process() == 'trajectory'
        nav.buttons['localization'].click()
        assert mw.ui.tabWidget.currentWidget() is placeholder
        assert nav.current_process() == 'localization'
        assert nav.buttons['localization'].isChecked() and not nav.buttons['trajectory'].isChecked()
        names = {b.objectName() for b in placeholder.findChildren(QPushButton) if b.isVisibleTo(placeholder)}
        assert names == {'sessionBtn_recent_localization', 'sessionBtn_new_localization',
                         'sessionBtn_manual_localization'}
        # and back: the trajectory session is still there
        nav.buttons['trajectory'].click()
        assert mw.ui.tabWidget.currentWidget() is viewer
        # a localisation session: now trajectory gets the empty page
        mw.LoadMRI = SimpleNamespace(TrajPlanning=None)
        nav.buttons['trajectory'].click()
        assert mw.ui.tabWidget.currentWidget() is placeholder
        assert nav.current_process() == 'trajectory'
    finally:
        mw.LoadMRI = None
        del mw.LoadMRI


def test_3d_view_fills_the_fourth_grid_cell_and_goes_back_before_ui_rebuild(mw):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QFrame, QGridLayout, QWidget
    from trajectory_planning_3d import embed

    # stand-in for TrajectoryPlanning3DWindow: its real ui, no plotter
    from ui_form_tp_3d import Ui_Form
    dock = QWidget()
    ui3d = Ui_Form()
    ui3d.setupUi(dock)
    frame_33, nav = ui3d.frame_33, ui3d.frame_axisNav_vis3D
    grid = ui3d.gridLayout
    before = {n: ui3d.gridLayout_2.getItemPosition(ui3d.gridLayout_2.indexOf(getattr(ui3d, n)))
              for n in ('resetCamera_vis3D', 'pushButton_pitch', 'vtkWidget_vis3D')}
    along_text = ui3d.pushButton_alongTraj.text()
    win = SimpleNamespace(ui=ui3d, on_view_shown=lambda: None,
                          _update_axis_arm_ui=lambda: None)
    tp = SimpleNamespace(tp3d_window=win, coords_bregma=None, coords_lambda=(1, 2, 3),
                         mri_label_vol=object(), movingImg_resampled=object())
    mw.LoadMRI = SimpleNamespace(TrajPlanning=tp)
    try:
        assert embed.try_embed(mw) is None          # Bregma not set yet
        assert frame_33.parent() is dock
        tp.coords_bregma = (0, 0, 0)
        mw.ui.stackedWidget_trajectoryplanning.setCurrentIndex(1)
        assert embed.try_embed(mw) is win
        body = mw.ui.frame_view3d_body
        bar = mw.ui.widget_view3dTools
        assert frame_33.parent() is body
        # the view alone fills the cell; the buttons sit on it, small, in a
        # native strip at its top-right corner, always shown
        g2 = ui3d.gridLayout_2
        assert g2.getItemPosition(g2.indexOf(ui3d.vtkWidget_vis3D))[:2] == (0, 0)
        assert ui3d.resetCamera_vis3D.parent() is bar and nav.parent() is bar
        assert bar.parent() is ui3d.vtkWidget_vis3D
        assert not ui3d.resetCamera_vis3D.isHidden() and not ui3d.pushButton_pitch.isHidden()
        assert ui3d.resetCamera_vis3D.height() <= 24
        # paused while picking insertion points
        mw.ui.stackedWidget_trajectoryplanning.setCurrentIndex(2)
        assert frame_33.isHidden() and not mw.ui.label_view3dPlaceholder.isHidden()
        mw.ui.stackedWidget_trajectoryplanning.setCurrentIndex(1)
        assert not frame_33.isHidden()
        # back to the window before mw.ui is rebuilt
        embed.release(win)
        assert frame_33.parent() is dock and nav.parent() is dock
        assert not ui3d.resetCamera_vis3D.isHidden()
        assert {n: ui3d.gridLayout_2.getItemPosition(ui3d.gridLayout_2.indexOf(getattr(ui3d, n)))
                for n in before} == before
        assert ui3d.pushButton_alongTraj.text() == along_text
    finally:
        mw.ui.stackedWidget_trajectoryplanning.setCurrentIndex(0)
        mw.LoadMRI = None
        del mw.LoadMRI


def test_trajectory_and_localization_switch_between_two_windows(mw, monkeypatch):
    """Clicking Localization while this window holds a trajectory session
    swaps in a second MainWindow (same process, created once) for it and
    hides this one; clicking Trajectory there brings this window back,
    sessions untouched. No new process is ever started. The windows are
    never really shown (see the mw fixture)."""
    from types import SimpleNamespace
    import main_window as main_window_module
    from gui_utils import peer_window
    from PySide6.QtCore import QCoreApplication, QProcess

    started = []
    monkeypatch.setattr(QProcess, 'startDetached',
                        staticmethod(lambda *a, **k: started.append(a) or (True, 1)))
    a = mw
    made = []

    def factory():
        b = main_window_module.MainWindow()
        stub(b, 'b')
        made.append(b)
        return b

    shown = {}

    def stub(w, name):
        w.process_nav.ask_session = lambda key: None
        for method in ('show', 'showNormal', 'showMaximized', 'showFullScreen'):
            setattr(w, method, lambda n=name: shown.__setitem__(n, True))
        w.hide = lambda n=name: shown.__setitem__(n, False)
        w.raise_ = w.activateWindow = lambda: None

    def settle():
        for _ in range(30):
            QCoreApplication.processEvents()

    stub(a, 'a')
    peer_window.start(a)
    a.peer_link._factory = factory
    assert shown == {'a': True}
    a.LoadMRI = SimpleNamespace(TrajPlanning=object())    # trajectory open in a
    b = None
    try:
        a.process_nav.buttons['localization'].click()
        settle()
        assert len(made) == 1 and not started
        b = made[0]
        assert shown['b'] is True and shown['a'] is False
        assert b.process_nav.current_process() == 'localization'

        b.LoadMRI = SimpleNamespace(TrajPlanning=None)      # localization open in b
        assert a.peer_link.peer_owns == 'localization'

        b.process_nav.buttons['trajectory'].click()          # back: same window a
        settle()
        assert shown['a'] is True and shown['b'] is False
        assert a.process_nav.current_process() == 'trajectory'
        assert a.LoadMRI.TrajPlanning is not None            # session untouched

        a.process_nav.buttons['localization'].click()        # and again: reuse b
        settle()
        assert len(made) == 1 and shown['b'] is True and shown['a'] is False
        assert not started
    finally:
        for w in (a, b):
            if w is not None:
                w.LoadMRI = None
                del w.LoadMRI


def test_layer_strip_drives_the_layer_table(mw):
    """Each view row's layer controls act on the (hidden) layer table's own
    row widgets, and follow them when something else changes them."""
    from PySide6.QtWidgets import QDoubleSpinBox, QTableWidgetItem, QToolButton
    ui = mw.ui
    strips = ui.layer_strips
    table = ui.tableintensity_data3d
    calls = []

    def add_row(name, hideable):
        r = table.rowCount()
        table.insertRow(r)
        btn = QToolButton(); btn.setCheckable(True); btn.setChecked(True)
        btn.setEnabled(hideable)
        box = QDoubleSpinBox(); box.setRange(0, 100); box.setValue(60)

        def toggle(checked, b=box):  # what ImageLayer.toggle_visibility does
            calls.append((name, checked))
            b.setEnabled(checked)
        btn.clicked.connect(toggle)
        table.setCellWidget(r, 0, btn)
        table.setItem(r, 1, QTableWidgetItem(name))
        table.setCellWidget(r, 3, box)
        return btn, box

    table.setRowCount(0)
    add_row("atlas.nii.gz", False)
    _btn, box = add_row("Atlas labels", True)
    strips.refresh(newest=True)
    axial, coronal = strips.strips[0], strips.strips[2]
    assert axial['combo'].currentText() == "Atlas labels"
    assert axial['spin'].value() == 60
    axial['spin'].setValue(30)
    assert box.value() == 30 and coronal['spin'].value() == 30
    axial["eye"].click()
    assert calls == [("Atlas labels", False)] and not box.isEnabled()
    assert not coronal['spin'].isEnabled()
    box.setValue(80)  # changed elsewhere
    assert coronal['spin'].value() == 80
    axial['combo'].setCurrentIndex(0)  # main image: can't be hidden
    assert not coronal['eye'].isEnabled()
    for name in ('zoom_in_data3d0', 'go_right_data3d2'):
        assert getattr(ui, name).width() <= 26


def test_slice_step_rebuilds_only_the_views_whose_index_moved():
    from types import SimpleNamespace
    from core.load_MRI_file import LoadMRI
    calls = []
    layer = SimpleNamespace(update_vtk=lambda idx, views=None: calls.append(views))
    renders = []
    lm = SimpleNamespace(slice_indices={0: [5, 6, 7]}, threshold_on=False,
                         Layers={0: {0: layer}}, MW=SimpleNamespace(),
                         render=lambda: renders.append(1))
    LoadMRI.update_slices(lm, 0, 'axial')
    assert calls[-1] is None                       # first call: everything
    lm.slice_indices[0] = [8, 6, 7]                # a wheel step on axial
    LoadMRI.update_slices(lm, 0, 'axial', render=False)
    assert calls[-1] == {'axial'} and len(renders) == 1
    lm.slice_indices[0] = [8, 9, 3]                # a click in axial
    LoadMRI.update_slices(lm, 0, 'axial')
    assert calls[-1] == {'coronal', 'sagittal'}
    LoadMRI.update_slices(lm, 0, 'axial')          # same indices: a refresh
    assert calls[-1] is None


def test_hover_voxel_matches_the_old_picker():
    """gui_utils/hover_region.py finds the voxel from the camera instead of
    a vtkPropPicker pick: same voxel, at any zoom/pan."""
    import numpy as np
    import vtk
    from types import SimpleNamespace
    from vtk.util import numpy_support
    from gui_utils import hover_region

    shape, spacing = (40, 60, 50), (0.5, 0.25, 0.2)     # z, y, x
    sl = np.random.rand(shape[0], shape[2]).astype(np.float32)   # coronal: z x x
    img = vtk.vtkImageData()
    img.SetDimensions(shape[2], shape[0], 1)
    img.SetSpacing(spacing[2], spacing[0], 1)
    img.GetPointData().SetScalars(numpy_support.numpy_to_vtk(sl.ravel(), deep=True))
    actor = vtk.vtkImageActor()
    actor.SetInputData(img)
    ren = vtk.vtkRenderer()
    ren.AddActor(actor)
    rw = vtk.vtkRenderWindow()
    rw.SetOffScreenRendering(1)
    rw.SetSize(300, 240)
    rw.AddRenderer(ren)
    lm = SimpleNamespace(slice_indices={0: [10, 20, 30]},
                         volumes={0: SimpleNamespace(spacing=spacing,
                                                     slices={0: np.zeros(shape)})})
    compared = []
    for parallel, zoom in ((True, 1.0), (True, 2.5), (False, 1.7)):
        ren.ResetCamera()
        cam = ren.GetActiveCamera()
        cam.SetParallelProjection(parallel)
        cam.Zoom(zoom)
        rw.Render()
        for x, y in ((150, 120), (100, 90), (210, 160)):
            picker = vtk.vtkPropPicker()
            if not picker.Pick(x, y, 0, ren):
                continue
            px, py, _ = picker.GetPickPosition()
            old = (int(max(0, min(py / spacing[0], shape[0] - 1))), 20,
                   int(max(0, min(shape[2] - 1 - px / spacing[2], shape[2] - 1))))
            assert hover_region._voxel(lm, "coronal", ren, x, y) == old
            compared.append(old)
    assert len(compared) >= 6


def test_view_layout_picks_arrangement_by_image_shape():
    """gui_utils/view_layout.py: a portrait axial slice (rat: 20 x 40 mm)
    gets the full-height column; cubic data keeps the 2 x 2 grid; either
    way the chosen layout is at least as good as equal cells."""
    from gui_utils.view_layout import best_layout, best_layout_for, cells
    rat = {'axial': (20, 40), 'sagittal': (40, 20), 'coronal': (20, 20)}
    scale, mode, a, b, d = best_layout(1200, 700, rat)
    assert mode == 'tall'
    equal = best_layout_for('grid', 1200, 700, rat, {}, {}, True)
    assert scale > equal[0] * 1.2
    cube = {'axial': (20, 20), 'sagittal': (20, 20), 'coronal': (20, 20)}
    assert best_layout(1200, 700, cube)[1] == 'grid'
    # a view too narrow for its controls can't be chosen
    tight = {v: (600, 0) for v in rat}
    s, m, a, b, d = best_layout(1200, 700, rat, minimum=tight)
    for v, (w, h) in cells(m, 1200, 700, a, b, d).items():
        if v != '3d':
            assert w >= 600


def test_view_layout_installs_and_keeps_controls_column(mw):
    grid = mw.ui.gridLayout_143
    vl = mw.ui.view_layout
    # controls moved out of the view columns
    area = mw.ui.scrollArea_viewControls
    assert grid.getItemPosition(grid.indexOf(area))[1] == 3
    vl._place('tall', 0.3, 0.5, 0.5)
    assert grid.getItemPosition(grid.indexOf(vl.views['axial'])) == (0, 0, 3, 1)
    vl._place('grid', 0.5, 0.5, None)
    assert grid.getItemPosition(grid.indexOf(vl.views['3d'])) == (2, 1, 1, 2)
