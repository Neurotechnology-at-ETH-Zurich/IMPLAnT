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
from PySide6.QtCore import QEvent, QObject, QSize, QTimer, Qt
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
        # title in the view's corner, like the 2D views (core/load_MRI_file.add_axes)
        try:
            win.plotter.add_text("3D", position='upper_left', font_size=11,
                                 color=(0.78, 0.80, 0.84), name='view_title')
        except Exception:
            pass  # cosmetic only
        win._embedded_ui = ui
    _show_for_step(mw, win)
    return win


def _show_for_step(mw, win):
    ui = mw.ui
    if getattr(ui, 'view4_mode', '3d') == 'slice':
        # the cell shows the custom slice (trajectory_planning/custom_slice.py)
        win.ui.frame_33.setVisible(False)
        ui.label_view3dPlaceholder.setVisible(False)
        return
    picking = ui.stackedWidget_trajectoryplanning.currentIndex() == _PICKING_STEP
    win.ui.frame_33.setVisible(not picking)  # the tool strip sits inside it
    if not picking:
        _apply_tools_visible(win)
    ui.label_view3dPlaceholder.setText(_PAUSED)
    ui.label_view3dPlaceholder.setVisible(picking)


# the camera/axis buttons, left to right, in the strip on the view
_TOOLS = ('resetCamera_vis3D', 'change_perspective_vis3D', 'pushButton_slicex_vis3D',
          'pushButton_slicey_vis3D', 'pushButton_slicez_vis3D', 'pushButton_alongTraj',
          'pushButton_roll', 'pushButton_pitch')
_TOOL_TEXT = {'pushButton_alongTraj': "Traj."}
_TOOL_BUTTON = QSize(26, 24)
_TEXT_BUTTON = QSize(40, 24)
_TOOL_ICON = QSize(16, 16)
_TOOL_FONT_PT = 10
_NAV_BUTTON = QSize(26, 22)
_STRIP_MARGIN = 6  # from the view's top-right corner


class _KeepPlaced(QObject):
    """Re-places the strip when the view resizes or the strip's contents
    change (the step buttons come and go)."""

    def __init__(self, callback, parent):
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.LayoutRequest):
            QTimer.singleShot(0, self._callback)
        return False


def _to_tools_row(mw, win):
    """In the dock the buttons are a row under a wide view. Here the view
    keeps the whole grid cell and the buttons sit on it, small, in a strip
    at its top-right corner; the step buttons (frame_axisNav_vis3D, shown
    only once an axis is armed) under them. The strip is a native child
    window: an ordinary Qt widget over the VTK view's native OpenGL surface
    can be painted over when it re-renders (see gui_utils/busy_overlay.py),
    a native one stays stacked above it. release() puts everything back."""
    from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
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

    def small_font(widget):
        saved['fonts'][widget.objectName()] = widget.font()
        font = widget.font()
        font.setPointSize(_TOOL_FONT_PT)
        widget.setFont(font)

    host = u.vtkWidget_vis3D
    # the dock's 500 px minimum is wider than the grid cell: the view's
    # right side, with this strip on it, was cut off
    saved['host_min'] = host.minimumSize()
    host.setMinimumSize(120, 120)
    strip = QWidget(host)
    strip.setObjectName('widget_view3dTools')
    strip.setAttribute(Qt.WA_NativeWindow)
    strip.setAttribute(Qt.WA_StyledBackground)
    # the theme's button padding is meant for full-size buttons: it would
    # clip the labels of these small ones
    strip.setStyleSheet("#widget_view3dTools { background: rgba(24, 26, 30, 235);"
                        " border: 1px solid #3a3f47; border-radius: 4px; }"
                        " #widget_view3dTools QPushButton, #widget_view3dTools QToolButton"
                        " { padding: 0px; min-width: 0px; min-height: 0px; }")
    col = QVBoxLayout(strip)
    col.setContentsMargins(3, 3, 3, 3)
    col.setSpacing(3)
    row = QHBoxLayout()
    row.setSpacing(2)
    for name in _TOOLS:
        btn = getattr(u, name)
        if not btn.icon().isNull():
            resize(btn, _TOOL_BUTTON)
            btn.setIconSize(_TOOL_ICON)
        else:
            resize(btn, _TEXT_BUTTON)
            small_font(btn)
        if name in _TOOL_TEXT:
            saved['texts'][name] = btn.text()
            btn.setText(_TOOL_TEXT[name])
        row.addWidget(btn)
    col.addLayout(row)
    col.addLayout(_brain_opacity_row(win))
    for i in range(nav_box.count()):
        w = nav_box.itemAt(i).widget()
        if w is None:
            continue
        if isinstance(w, QLabel):
            small_font(w)
        else:
            resize(w, _NAV_BUTTON)
            small_font(w)
    nav_box.setContentsMargins(0, 0, 0, 0)
    nav_box.setSpacing(2)
    label = u.label_selectedAxis_vis3D
    saved['label_min'] = label.minimumWidth()
    col.addWidget(u.frame_axisNav_vis3D, 0, Qt.AlignRight)

    def place():
        strip.adjustSize()
        strip.move(max(0, host.width() - strip.width() - _STRIP_MARGIN), _STRIP_MARGIN)
        strip.raise_()

    keep = _KeepPlaced(place, strip)
    host.installEventFilter(keep)
    strip.installEventFilter(keep)
    # the view alone fills the cell
    grid.setContentsMargins(0, 0, 0, 0)
    grid.addWidget(host, 0, 0)
    ui.widget_view3dTools = strip
    win._tools_bar = strip
    win._tools_toggle = None
    win._strip_saved = saved
    strip.show()
    place()


def _brain_opacity_row(win):
    """'Brain' slider: the brain surface from see-through to solid. It
    lives in the strip, so release() deletes it with the strip."""
    from PySide6.QtWidgets import QHBoxLayout, QSlider
    row = QHBoxLayout()
    row.setSpacing(4)
    label = QLabel("Brain")
    font = label.font(); font.setPointSize(_TOOL_FONT_PT); label.setFont(font)
    value = QLabel()
    value.setFont(font)
    value.setFixedWidth(32)
    slider = QSlider(Qt.Horizontal)
    slider.setRange(0, 100)
    slider.setFixedHeight(18)
    slider.setToolTip("Brain surface opacity: drag right to make it solid")
    slider.setValue(int(round(getattr(win, 'opacityBackground', 0.5) * 100)))
    value.setText(f"{slider.value()}%")

    def changed(v):
        value.setText(f"{v}%")
        if hasattr(win, 'set_brain_opacity'):
            win.set_brain_opacity(v / 100)

    slider.valueChanged.connect(changed)
    row.addWidget(label)
    row.addWidget(slider, 1)
    row.addWidget(value)
    win._brain_opacity_slider = slider
    return row


def _apply_tools_visible(win):
    win._update_axis_arm_ui()  # step buttons: only once an axis is armed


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
    layout, pos = saved['nav_parent']
    layout.addWidget(u.frame_axisNav_vis3D, *pos)
    for name in _TOOLS:
        getattr(u, name).show()
    if 'host_min' in saved:
        u.vtkWidget_vis3D.setMinimumSize(saved['host_min'])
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
