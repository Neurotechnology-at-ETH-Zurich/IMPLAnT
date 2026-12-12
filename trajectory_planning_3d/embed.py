# This Python file uses the following encoding: utf-8
"""
The 3D atlas/shank view as the fourth cell of the main viewer's 2x2 grid
(axial, sagittal / coronal, 3D -- frame_view3d in form.ui).

TrajectoryPlanning3DWindow (window.py) stays the owner of the 3D scene. Its
plotter with the camera/axis buttons (ui.frame_33) and the step buttons
(ui.frame_axisNav_vis3D) are moved into the grid cell; the rest of that
window (shank legend, visible regions, add region, overlays) stays in its
dock, which the "3D View Options…" button opens.

The window can be built only once Bregma, Lambda and the atlas label
overlay exist (it draws them), so try_embed() is called whenever that may
have become true: a trajectory session loading, the planning step changing,
the options button. release() hands the two frames back to the window
before mw.ui is rebuilt (core/load_MRI_file.py's teardown_load_mri), so the
plotter isn't deleted along with the old ui.
"""
from PySide6.QtCore import QEvent, QObject, QSize
from PySide6.QtWidgets import QLabel, QSizePolicy, QToolButton

_WAITING = ("The 3D view of the atlas appears here once Bregma and Lambda "
            "are set in Trajectory Planning.")
_PAUSED = ("The 3D view is paused while you pick insertion points: it "
           "isn't kept in sync with the picking.")
_PICKING_STEP = 2  # stackedWidget_trajectoryplanning page_31


class _ShowFilter(QObject):
    """Shown or resized in the grid: what the dock's own showEvent does."""

    def __init__(self, mw):
        super().__init__(mw.ui.frame_view3d)
        self.mw = mw

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Show, QEvent.Resize):
            win = _window(self.mw)
            if win is not None and getattr(win, '_embedded_ui', None) is self.mw.ui:
                win.on_view_shown()
        return False


def _trajectory(mw):
    load_mri = getattr(mw, 'LoadMRI', None)
    return getattr(load_mri, 'TrajPlanning', None)


def _window(mw):
    return getattr(_trajectory(mw), 'tp3d_window', None)


def _ready(tp):
    return all(getattr(tp, name, None) is not None
               for name in ('coords_bregma', 'coords_lambda', 'mri_label_vol',
                            'movingImg_resampled'))


def install(mw):
    """Once per mw.ui build (MainWindow.add_actions)."""
    ui = mw.ui
    ui.label_view3dPlaceholder.setText(_WAITING)
    ui.frame_view3d.installEventFilter(_ShowFilter(mw))
    ui.stackedWidget_trajectoryplanning.currentChanged.connect(lambda _i: try_embed(mw))
    # session-loaded callbacks live on mw, so they survive ui rebuilds
    if not getattr(mw, '_view3d_callback_registered', False):
        mw._view3d_callback_registered = True
        mw.register_session_loaded_callback('trajectory', lambda *_: try_embed(mw))


def try_embed(mw):
    """Build the 3D window if it can be built yet, and put its view into the
    grid. Returns the window, or None if the session isn't that far yet."""
    tp = _trajectory(mw)
    if tp is None or not _ready(tp):
        return None
    ui = mw.ui
    win = tp.tp3d_window
    if win is None:
        from trajectory_planning_3d.window import TrajectoryPlanning3DWindow
        win = TrajectoryPlanning3DWindow(mw)
        win.hide()  # a dock only once "3D View Options…" is clicked
        tp.tp3d_window = win
    if getattr(win, '_embedded_ui', None) is not ui:
        host = ui.frame_view3d_body.layout()
        host.addWidget(win.ui.frame_33, 1)
        _to_tools_row(mw, win)
        win._embedded_ui = ui
    _show_for_step(mw, win)
    return win


def _show_for_step(mw, win):
    ui = mw.ui
    picking = ui.stackedWidget_trajectoryplanning.currentIndex() == _PICKING_STEP
    win.ui.frame_33.setVisible(not picking)
    bar = getattr(win, '_tools_bar', None)
    if bar is not None:
        bar.setVisible(not picking)
    if not picking:
        _apply_tools_visible(win)
    ui.label_view3dPlaceholder.setText(_PAUSED)
    ui.label_view3dPlaceholder.setVisible(picking)


# the camera/axis buttons, left to right, in the tools row under the grid
_TOOLS = ('resetCamera_vis3D', 'change_perspective_vis3D', 'pushButton_slicex_vis3D',
          'pushButton_slicey_vis3D', 'pushButton_slicez_vis3D', 'pushButton_alongTraj',
          'pushButton_roll', 'pushButton_pitch')
_TOOL_TEXT = {'pushButton_alongTraj': "Traj."}
_TOOL_BUTTON = QSize(54, 36)
_TOOL_ICON = QSize(24, 24)
_TOOL_FONT_PT = 11
_NAV_BUTTON = QSize(40, 30)


def _to_tools_row(mw, win):
    """In the dock the buttons are a row under a wide view. Here the view
    keeps the whole grid cell, and the buttons go in a row along the bottom
    of the 2x2 grid (under coronal and 3D): the "Navigation tools" toggle,
    then, while it's on, the camera/axis buttons and the step buttons
    (frame_axisNav_vis3D, shown only once an axis is armed). release()
    puts everything back."""
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    ui, u = mw.ui, win.ui
    grid = u.gridLayout_2
    nav_box = u.horizontalLayout_axisNav_vis3D
    saved = {'grid': {}, 'sizes': {}, 'texts': {}, 'fonts': {},
             'nav_parent': (u.gridLayout, u.gridLayout.getItemPosition(
                 u.gridLayout.indexOf(u.frame_axisNav_vis3D))),
             'nav_margins': (nav_box.contentsMargins(), nav_box.spacing()),
             'grid_margins': grid.contentsMargins()}
    for i in range(grid.count()):
        w = grid.itemAt(i).widget()
        if w is not None:
            saved['grid'][w.objectName()] = grid.getItemPosition(i)

    def resize(widget, size):
        saved['sizes'][widget.objectName()] = (widget.minimumSize(), widget.maximumSize(),
                                               getattr(widget, 'iconSize', lambda: None)())
        widget.setFixedSize(size)

    bar = QWidget(ui.page_23)
    bar.setObjectName('widget_view3dTools')
    row = QHBoxLayout(bar)
    row.setContentsMargins(0, 2, 0, 2)
    row.setSpacing(6)
    toggle = QToolButton(bar)
    toggle.setObjectName('toolButton_view3dTools')
    toggle.setCheckable(True)
    toggle.setMinimumHeight(_TOOL_BUTTON.height())
    toggle.setToolTip("Show or hide the 3D view's camera and shank-navigation buttons")
    toggle.toggled.connect(lambda _on: _apply_tools_visible(win))
    row.addWidget(toggle)
    for name in _TOOLS:
        btn = getattr(u, name)
        resize(btn, _TOOL_BUTTON)
        if not btn.icon().isNull():
            btn.setIconSize(_TOOL_ICON)
        else:
            saved['fonts'][name] = btn.font()
            font = btn.font()
            font.setPointSize(_TOOL_FONT_PT)
            btn.setFont(font)
        if name in _TOOL_TEXT:
            saved['texts'][name] = btn.text()
            btn.setText(_TOOL_TEXT[name])
        row.addWidget(btn)
    for i in range(nav_box.count()):
        w = nav_box.itemAt(i).widget()
        if w is not None and not isinstance(w, QLabel):
            resize(w, _NAV_BUTTON)
    label = u.label_selectedAxis_vis3D
    saved['label_min'] = label.minimumWidth()
    label.setMinimumWidth(label.fontMetrics().horizontalAdvance("Along trajectory") + 12)
    nav_box.setContentsMargins(12, 0, 0, 0)
    nav_box.setSpacing(4)
    row.addWidget(u.frame_axisNav_vis3D)
    row.addStretch(1)
    ui.gridLayout_143.addWidget(bar, 3, 0, 1, 2)
    ui.widget_view3dTools = bar
    ui.toolButton_view3dTools = toggle
    # the view alone fills the cell
    grid.setContentsMargins(0, 0, 0, 0)
    grid.addWidget(u.vtkWidget_vis3D, 0, 0)
    win._tools_bar = bar
    win._tools_toggle = toggle
    win._strip_saved = saved


def _apply_tools_visible(win):
    btn = getattr(win, '_tools_toggle', None)
    on = btn is None or btn.isChecked()
    if btn is not None:
        btn.setText("Hide 3D tools" if on else "3D navigation tools")
    for name in _TOOLS:
        getattr(win.ui, name).setVisible(on)
    win._update_axis_arm_ui()  # step buttons: only once an axis is armed
    if not on:
        win.ui.frame_axisNav_vis3D.hide()


def _from_tools_row(win):
    saved = getattr(win, '_strip_saved', None)
    if saved is None:
        return
    u = win.ui
    grid = u.gridLayout_2
    for name, (mn, mx, icon) in saved['sizes'].items():
        w = getattr(u, name)
        w.setMinimumSize(mn)
        w.setMaximumSize(mx)
        if icon is not None:
            w.setIconSize(icon)
    for name, text in saved['texts'].items():
        getattr(u, name).setText(text)
    for name, font in saved['fonts'].items():
        getattr(u, name).setFont(font)
    for name, pos in saved['grid'].items():
        grid.addWidget(getattr(u, name), *pos)
    grid.setContentsMargins(saved['grid_margins'])
    margins, spacing = saved['nav_margins']
    u.horizontalLayout_axisNav_vis3D.setContentsMargins(margins)
    u.horizontalLayout_axisNav_vis3D.setSpacing(spacing)
    u.label_selectedAxis_vis3D.setMinimumWidth(saved['label_min'])
    layout, pos = saved['nav_parent']
    layout.addWidget(u.frame_axisNav_vis3D, *pos)
    for name in _TOOLS:
        getattr(u, name).show()
    bar = getattr(win, '_tools_bar', None)
    if bar is not None:
        bar.setParent(None)
        bar.deleteLater()
    win._tools_bar = win._tools_toggle = None
    win._strip_saved = None


def release(win):
    """Give the view back to the window's own layout (before mw.ui goes)."""
    if win is None or getattr(win, '_embedded_ui', None) is None:
        return
    _from_tools_row(win)
    win.ui.gridLayout.addWidget(win.ui.frame_33, 1, 0, 1, 4)
    win.ui.frame_33.show()
    win._embedded_ui = None
