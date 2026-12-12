"""Blank backdrop for VTK views that have nothing to draw yet.

A QVTKRenderWindowInteractor with no renderer never clears its OpenGL
surface. On macOS that surface then shows whatever was on screen before:
e.g. the Atlas Registration form appears "inside" the empty Axial/Sagittal/
Coronal views. install() adds a paint filter to each view: while the view
has no renderer of its own, its paint draws the theme background through a
throwaway renderer (added, rendered, removed again), so nothing is left
attached and GetRenderers().GetFirstRenderer() stays the real renderer once
the app adds one.
"""

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QColor
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtkmodules.vtkRenderingCore import vtkRenderer

from gui_utils import theme


class _BlankWhenEmpty(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        c = QColor(theme.BG_INPUT)
        self._ren = vtkRenderer()
        self._ren.SetBackground(c.redF(), c.greenF(), c.blueF())

    def eventFilter(self, widget, event):
        if event.type() == QEvent.Paint:
            rw = widget.GetRenderWindow()
            if rw.GetRenderers().GetNumberOfItems() == 0:
                rw.AddRenderer(self._ren)
                try:
                    rw.Render()
                finally:
                    rw.RemoveRenderer(self._ren)
                return True     # don't let the empty render swap in a stale buffer
        return False


def install(root):
    for w in root.findChildren(QVTKRenderWindowInteractor):
        if not getattr(w, '_blank_filter', None):
            w._blank_filter = _BlankWhenEmpty(w)
            w.installEventFilter(w._blank_filter)
