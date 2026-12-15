# This Python file uses the following encoding: utf-8
"""'Hide Tools' / 'Show Tools' in the trajectory-planning header: hides the
right-most column (stackedWidget_3d: shank, insertion/deepest point and
trajectory tools) so the views get its width, and brings it back."""
from PySide6 import QtWidgets
from PySide6.QtCore import QEvent, QObject

HIDE_TEXT = "Hide Tools ▸"
SHOW_TEXT = "◂ Show Tools"
_COLUMN = 3          # stackedWidget_3d's column in page_3D's grid (gridLayout_106)


class _FollowShown(QObject):
    """Other steps show the column themselves (e.g. leaving the DXF
    editor); keep the button saying what it will do."""

    def __init__(self, toggle):
        super().__init__(toggle.tp.ui.stackedWidget_3d)
        self.toggle = toggle

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Show and self.toggle.button.isChecked():
            self.toggle.set_hidden(False)
        return False


class ToolsColumnToggle:
    def __init__(self, tp):
        self.tp = tp
        ui = tp.ui
        self.button = QtWidgets.QPushButton(HIDE_TEXT)
        self.button.setObjectName("pushButton_tp_toolsColumn")
        self.button.setCheckable(True)
        self.button.setMinimumHeight(30)
        self.button.setToolTip("Hide or show the shank and trajectory tools on the right, "
                               "giving their width to the views")
        layout = ui.horizontalLayout_tpHeaderTools
        layout.addWidget(self.button)
        self._stretch = None
        self.button.toggled.connect(self.set_hidden)
        ui.stackedWidget_3d.installEventFilter(_FollowShown(self))

    def set_hidden(self, hidden):
        ui = self.tp.ui
        grid = ui.page_3D.layout()
        # button first: showing the column below fires _FollowShown
        self.button.blockSignals(True)
        self.button.setChecked(hidden)
        self.button.blockSignals(False)
        self.button.setText(SHOW_TEXT if hidden else HIDE_TEXT)
        if hidden:
            if self._stretch is None:
                self._stretch = grid.columnStretch(_COLUMN)
            grid.setColumnStretch(_COLUMN, 0)
            ui.stackedWidget_3d.hide()
        else:
            if self._stretch is not None:
                grid.setColumnStretch(_COLUMN, self._stretch)
                self._stretch = None
            if ui.stackedWidget_3d.isHidden():
                ui.stackedWidget_3d.show()
