# This Python file uses the following encoding: utf-8
"""Compact layer controls in each view's button row (trajectory planning).

The layer table (ui.tableintensity_data3d, filled by gui_utils/
intensity_table.py) stays the single source of truth: every layer added
anywhere in the app (atlas labels, forbidden regions, paintbrush label,
heatmap, ...) still goes through IntensityTable.update_table(). On the
trajectory page the table itself is hidden ("Intensity under cursor" is
gone) and each view row gets a strip instead:

    [layer ▾] [eye] [opacity %]

The strip only proxies the table row's own widgets: its eye clicks the
row's visibility button, its opacity box sets the row's opacity box (which
applies to all three views), and it follows them back when anything else
changes them. The three strips show the same layer and stay in sync.
"""
import os

from PySide6.QtCore import QObject, QEvent, QSize, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QGridLayout, QComboBox, QDoubleSpinBox, QHBoxLayout,
                               QToolButton, QWidget)

_ICONS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Icons", "mri")

# the zoom/pan buttons of each view (form.ui gives them no size, the theme
# made them ~50 px squares)
VIEW_BUTTONS = tuple(f"{b}_data3d{i}" for i in range(3) for b in
                     ('zoom_in', 'zoom_out', 'go_down', 'go_up', 'go_left', 'go_right'))
VIEW_BUTTON = QSize(26, 26)
VIEW_ICON = QSize(14, 14)

# view index -> the layout holding its pan buttons; the strip goes after it
_ROWS = {0: 'horizontalLayout_36', 1: 'horizontalLayout_32', 2: 'horizontalLayout_34'}


def shrink_view_buttons(ui):
    for name in VIEW_BUTTONS:
        btn = getattr(ui, name, None)
        if btn is not None:
            btn.setFixedSize(VIEW_BUTTON)
            btn.setIconSize(VIEW_ICON)


class _Watch(QObject):
    """Calls back when a table-row widget is enabled/disabled (the row's
    opacity box is enabled iff the layer is visible: ImageLayer.
    toggle_visibility keeps it that way, whoever calls it)."""

    def __init__(self, callback, parent):
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, obj, event):
        if event.type() == QEvent.EnabledChange:
            self._callback()
        return False


class LayerStrips(QObject):
    def __init__(self, ui):
        super().__init__(ui.page_23)
        self.ui = ui
        self.table = ui.tableintensity_data3d
        self.icon_on = QIcon(os.path.join(_ICONS, "eye_open.png"))
        self.icon_off = QIcon(os.path.join(_ICONS, "eye_closed.png"))
        self.strips = []
        self._row = None
        self._bound = None  # (opacity box, watch) of the row shown
        for index, layout_name in _ROWS.items():
            self.strips.append(self._build(index, getattr(ui, layout_name)))
        model = self.table.model()
        # cell widgets are set right after insertRow: look once they're there
        model.rowsInserted.connect(lambda *_: QTimer.singleShot(0, lambda: self.refresh(newest=True)))
        model.rowsRemoved.connect(lambda *_: QTimer.singleShot(0, self.refresh))
        model.dataChanged.connect(lambda *_: QTimer.singleShot(0, self.refresh))
        self.refresh(newest=True)

    # -- building -------------------------------------------------------

    def _build(self, index, row_layout):
        w = QWidget(self.ui.page_23)
        w.setObjectName(f"widget_layerStrip{index}")
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 0, 0, 0)
        h.setSpacing(4)
        combo = QComboBox(w)
        combo.setObjectName(f"comboBox_layer{index}")
        combo.setToolTip("Image layer that the eye and opacity act on")
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)
        combo.setFixedHeight(VIEW_BUTTON.height())
        combo.currentIndexChanged.connect(lambda i, c=combo: self._pick(c, i))
        eye = QToolButton(w)
        eye.setObjectName(f"toolButton_layerEye{index}")
        eye.setFixedSize(VIEW_BUTTON)
        eye.setIconSize(QSize(16, 16))
        eye.setAutoRaise(True)
        eye.clicked.connect(self._toggle)
        spin = QDoubleSpinBox(w)
        spin.setObjectName(f"doubleSpinBox_layerOpacity{index}")
        spin.setRange(0.0, 100.0)
        spin.setSingleStep(5.0)
        spin.setDecimals(0)
        spin.setSuffix(" %")
        spin.setToolTip("Opacity of this layer (all views)")
        spin.setFixedHeight(VIEW_BUTTON.height())
        spin.setMinimumWidth(68)
        spin.valueChanged.connect(self._set_opacity)
        for x in (combo, eye, spin):
            h.addWidget(x)
        row_layout.addWidget(w)
        return {'widget': w, 'combo': combo, 'eye': eye, 'spin': spin,
                'row_layout': row_layout, 'wrapped': False}

    # -- wrapping (gui_utils/view_layout.py) ----------------------------

    def _view_grid(self, strip):
        """The view's own grid layout that holds its button row."""
        row_layout = strip['row_layout']
        parent = row_layout.parentWidget()
        grid = parent.layout() if parent is not None else None
        return grid if isinstance(grid, QGridLayout) else None

    def strip_width(self, index):
        s = self.strips[index]
        return s['widget'].sizeHint().width() + max(s['row_layout'].spacing(), 0)

    def set_wrapped(self, index, wrapped):
        """wrapped: the layer picker/eye/opacity go on their own line under
        the view's buttons (a narrow view), else at the end of that row."""
        s = self.strips[index]
        if s['wrapped'] == wrapped:
            return
        grid = self._view_grid(s)
        if grid is None:
            return
        w = s['widget']
        if wrapped:
            s['row_layout'].removeWidget(w)
            row = grid.rowCount()
            s['grid_row'] = row
            grid.addWidget(w, row, 0, 1, grid.columnCount(), Qt.AlignRight)
        else:
            grid.removeWidget(w)
            s['row_layout'].addWidget(w)
        s['wrapped'] = wrapped

    # -- table rows ---------------------------------------------------------

    def _cell(self, column, row=None):
        row = self._row if row is None else row
        if row is None or row >= self.table.rowCount():
            return None
        return self.table.cellWidget(row, column)

    def refresh(self, newest=False):
        names = []
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 1)
            names.append(item.text() if item is not None else f"Layer {r}")
        if not names:
            self._row = None
        elif newest or self._row is None or self._row >= len(names):
            self._row = len(names) - 1  # the overlay just added, else the image
        for s in self.strips:
            c = s['combo']
            c.blockSignals(True)
            if [c.itemText(i) for i in range(c.count())] != names:
                c.clear()
                c.addItems(names)
            if self._row is not None:
                c.setCurrentIndex(self._row)
                c.setToolTip(names[self._row])
            c.blockSignals(False)
            s['widget'].setEnabled(bool(names))
        self._bind()

    def _pick(self, _combo, index):
        if index < 0:
            return
        self._row = index
        self.refresh()

    def _bind(self):
        if self._bound is not None:
            box, watch = self._bound
            try:
                box.removeEventFilter(watch)
                box.valueChanged.disconnect(self._follow)
            except (RuntimeError, TypeError):
                pass  # the row (and its box) is already gone
            self._bound = None
        box = self._cell(3)
        if box is not None:
            watch = _Watch(self._follow, self)
            box.installEventFilter(watch)
            box.valueChanged.connect(self._follow)
            self._bound = (box, watch)
        self._follow()

    def _follow(self, *_):
        """Show the table row's state in every strip."""
        box, btn = self._cell(3), self._cell(0)
        visible = box is not None and box.isEnabled()
        can_hide = btn is not None and btn.isEnabled()
        for s in self.strips:
            s['spin'].blockSignals(True)
            s['spin'].setValue(box.value() if box is not None else 0)
            s['spin'].blockSignals(False)
            s['spin'].setEnabled(visible)
            s['eye'].setIcon(self.icon_on if visible else self.icon_off)
            s['eye'].setEnabled(can_hide)
            s['eye'].setToolTip("Hide this layer" if visible else "Show this layer")
            if not can_hide:
                s['eye'].setToolTip("The main image is always visible")

    # -- user actions --------------------------------------------------------

    def _toggle(self):
        btn, box = self._cell(0), self._cell(3)
        if btn is None or not btn.isEnabled():
            return
        show = not (box is not None and box.isEnabled())
        # a real click: it flips the (checkable) button to `show` and runs
        # IntensityTable's own clicked(checked) handler
        btn.setChecked(not show)
        btn.click()
        self._follow()

    def _set_opacity(self, value):
        box = self._cell(3)
        if box is not None:
            box.setValue(value)  # its valueChanged applies it to the layer
        self._follow()

    def set_visible(self, on):
        for s in self.strips:
            s['widget'].setVisible(on)


def install(mw):
    """Once per mw.ui build (MainWindow.add_actions)."""
    ui = mw.ui
    shrink_view_buttons(ui)
    ui.layer_strips = LayerStrips(ui)
    return ui.layer_strips
