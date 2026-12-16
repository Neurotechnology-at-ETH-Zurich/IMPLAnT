# This Python file uses the following encoding: utf-8
"""'Measure Distance' toggle in the trajectory-planning header.

While it's on, left clicks in the axial/coronal/sagittal views measure
instead of moving the cursor: click two points in one view and the line
between them is labelled with its physical length in mm. Measurements stay
(and can be dragged by their ends or label) until the toggle is turned off,
which clears them and gives the views back their normal cursor. Right click
or Esc cancels a measurement in progress; Esc with none in progress turns
the tool off. Reuses core/measurement.py, the same
tool as Structural Tools > Measurement, without its table dock.
"""
from PySide6 import QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut

from core.interactor_style import CustomInteractorStyle
from core.measurement import Measurement


def _escape(tp):
    """Esc: drop the half-drawn line if there is one, else turn the
    drawing tool off (Measure Distance, or the custom slice's line drawing)."""
    measurement = getattr(tp.MW, 'Measurement', None)
    if measurement is not None and measurement.cancel_in_progress():
        return
    callback = getattr(tp, '_escape_tool', None)
    if callback is not None:
        callback()


def _escape_shortcut(tp):
    """One Esc shortcut on the main window, pointed at the current planner
    (a re-created planner takes it over), enabled only while a drawing
    tool is on so Esc keeps its usual meaning everywhere else. Dialogs are
    windows of their own, which a WindowShortcut here doesn't reach."""
    mw = tp.MW
    sc = getattr(mw, '_tp_esc_shortcut', None)
    if sc is None:
        sc = QShortcut(QKeySequence(Qt.Key_Escape), mw)
        sc.setContext(Qt.WindowShortcut)
        sc.activated.connect(lambda: _escape(mw._tp_esc_target))
        sc.setEnabled(False)
        mw._tp_esc_shortcut = sc
    mw._tp_esc_target = tp
    return sc


def attach(tp, measurement, on_escape=None):
    """Left clicks in the 2D views now go to `measurement` (CustomInteractorStyle
    finds it, for dragging its lines, as MW.Measurement). Esc cancels a line
    in progress, or calls on_escape (turning the tool off)."""
    tp._escape_tool = on_escape
    _escape_shortcut(tp).setEnabled(True)
    mw = tp.MW
    mw.register_module('Measurement', measurement)
    for image_index, widgets in tp.LoadMRI.vtk_widgets.items():
        for view_name, widget in widgets.items():
            interactor = widget.GetRenderWindow().GetInteractor()
            interactor.SetInteractorStyle(None)
            interactor.SetInteractorStyle(CustomInteractorStyle(
                mw.Cursor, view_name, image_index, measurement, 0))


def detach(tp):
    """Give the 2D views back their normal cursor clicks."""
    tp._escape_tool = None
    _escape_shortcut(tp).setEnabled(False)
    mw = tp.MW
    if hasattr(mw, 'Measurement'):
        del mw.Measurement
    mw._registered_modules.pop('Measurement', None)
    mw.Cursor.add_cursor_interaction(0)


class MeasureTool:
    def __init__(self, tp):
        self.tp = tp
        self.measurement = None
        self.button = QtWidgets.QPushButton("Measure Distance")
        self.button.setObjectName("pushButton_tp_measure")
        self.button.setCheckable(True)
        self.button.setMinimumHeight(30)
        self.button.setToolTip(
            "Measure the distance between two points: click the first and the second "
            "point in the same view (axial, coronal or sagittal); the line shows its "
            "length in mm. Drag an end to adjust it; right-click or Esc cancels one in "
            "progress, and Esc again turns the tool off. Turn off to clear all measurements and get the cursor back.")
        layout = tp.ui.horizontalLayout_tpHeaderTools
        layout.insertWidget(layout.indexOf(tp.ui.checkBox_brain_region) + 1, self.button)
        self.button.toggled.connect(self.set_on)

    def set_on(self, on):
        if on:
            custom = getattr(self.tp, 'custom_slice', None)
            if custom is not None:
                custom.set_drawing(False)     # both use the views' clicks
            self.measurement = Measurement(self.tp.LoadMRI, None)
            self.measurement.color_index = 0      # red
            self.measurement.line_width = 3
            self.measurement.point_size = 10
            self.measurement.font_size = 18
            self.measurement.label_background = True
            attach(self.tp, self.measurement, on_escape=lambda: self.set_on(False))
        elif self.measurement is not None:
            self.measurement.clear_all()
            self.measurement = None
            detach(self.tp)
        self.button.blockSignals(True)
        self.button.setChecked(on)
        self.button.blockSignals(False)
