# This Python file uses the following encoding: utf-8
"""Which shapes of a DXF are the electrode contacts, and where each fibre
starts: a "DXF layer" picker under the Shank Geometry panel's DXF button, a
rectangle drawn on the drawing for the contacts, and a fibre layer.

The panel (page_24's groupBox_69) and its preview plot (widget_dfx) are
shared by trajectory planning (dfx_geometry.DfxGeometry) and 4D electrode
localisation (core/dfx_geometry_4d.Dfx4DGeometry). Both call install() and
fill(), pass selected(), region(), fiber_layer() and fiber_reach_um() on to
bend_dxf_probe_geometry, and connect their own slots to
comboBox_dxf_layer.currentIndexChanged and dxf_selection.changed
(blind-disconnect/reconnect, like the panel's other signals), calling
show_drawing() when the layer changes.

- Layer: every layer is listed with how many closed shapes it holds; empty
  layers are shown but can't be picked.
- Contacts: "Draw Region" shows the drawing in the preview and the next
  left-drag draws a rectangle (movable/resizable afterwards); "Set" makes
  the contacts inside it -- on the chosen layer -- this shank's channels;
  "Clear" goes back to every contact on the layer.
- Fibres: pick the layer that sets the fibres' length (usually the etch
  layer, picked by default when its name says so). Each set contact's fibre
  is the pair of straight lines on it going up on either side of the
  contact, within "within" µm of it (find_fiber_starts); it starts where
  those lines end, instead of "Artificial extension" straight above the
  contact. The lines found, the starts and the fibres are drawn.
Regions are kept in DXF units, so "µm per DXF unit" doesn't move them.
`changed` fires on Set, Clear and a fibre setting change: a rectangle being
drawn or adjusted isn't used until it is Set.
"""
import re

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from electrode2geometry.python.geometry_core import (
    _contact_centroids, _contact_half_sizes, contact_shapes, fiber_layers, find_fiber_starts,
    in_region, read_dxf_shapes, shape_centroid)

ALL_LAYERS = None
# A layer whose name says it holds the recording sites is picked by default.
# ("pad" is left out on purpose: bond pads are usually their own layer.)
_CONTACT_NAME = re.compile(r"electrode|contact|site|recording", re.IGNORECASE)
# The etch layer's lines set how long the fibres are (they start a little
# above and beside each channel); a layer named like it is the default.
_FIBER_NAME = re.compile(r"etch", re.IGNORECASE)

CONTACTS = 'contacts'
NO_FIBER_LAYER = None
DEFAULT_REACH_UM = 20.0
_ROI_PEN = {CONTACTS: pg.mkPen((60, 220, 255), width=2)}
_ROI_PEN_PENDING = {CONTACTS: pg.mkPen((60, 220, 255), width=2, style=Qt.DashLine)}
_PEN_OTHER = pg.mkPen((110, 110, 110), width=1)
_PEN_LAYER = pg.mkPen((255, 170, 60), width=1.5)
_PEN_FIBER = pg.mkPen((255, 90, 230, 150), width=1)
_GREEN, _YELLOW, _GREY = pg.mkBrush(0, 230, 0), pg.mkBrush(255, 220, 0), pg.mkBrush(90, 90, 90)
_MAGENTA, _PINK = pg.mkBrush(255, 90, 230), pg.mkBrush(255, 190, 245)
_PEN_RUNS = pg.mkPen((255, 90, 230), width=1.5)
_HOLLOW = pg.mkBrush(0, 0, 0, 0)


class _Target:
    """A rectangle selection (the contacts)."""

    def __init__(self):
        self.region = None      # set: used for bending, (x0, y0, x1, y1) DXF units
        self.pending = None     # drawn/adjusted but not Set yet
        self.roi = None


class DxfSelection(QObject):
    """The loaded drawing and what's selected on it; `changed` fires when a
    selection is Set or Cleared (owners re-count / drop a stale bend run)."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = ""
        self.info = None
        self.targets = {CONTACTS: _Target()}
        self.drawing = None     # target whose rectangle the next left-drag draws
        self.plot = None
        self.items = []         # plot items of the drawing view


# -- widgets ------------------------------------------------------------------

def install(ui):
    """Put the layer picker under pushButton_dfx and the Contacts / Fibres
    rows under the preview plot (once per ui build)."""
    if getattr(ui, 'comboBox_dxf_layer', None) is not None:
        return ui.comboBox_dxf_layer
    button = ui.pushButton_dfx
    # The grid that actually holds the button, looked up from the button:
    # at run time ui.gridLayout_208 is not groupBox_69's grid.
    grid = button.parentWidget().layout()
    index = grid.indexOf(button)
    cell = grid.getItemPosition(index) if index >= 0 else (0, 0, 1, 3)
    holder = QWidget(button.parentWidget())
    holder.setObjectName('widget_dxf_file')
    v = QVBoxLayout(holder)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(4)
    grid.removeWidget(button)
    button.setParent(holder)
    v.addWidget(button)

    layer_row = QHBoxLayout()
    combo = QComboBox(holder)
    combo.setObjectName('comboBox_dxf_layer')
    combo.setToolTip("Which layer of the DXF holds the electrode contacts. Every layer is "
                     "listed with its number of closed shapes (polylines and circles).")
    combo.addItem("Load a DXF file first", ALL_LAYERS)
    layer_row.addWidget(QLabel("DXF layer", holder))
    layer_row.addWidget(combo, 1)
    v.addLayout(layer_row)
    ui.comboBox_dxf_layer = combo
    ui.dxf_selection = DxfSelection(holder)
    grid.addWidget(holder, *cell)
    # The button's row had a fixed height for the button alone.
    holder.setMinimumHeight(holder.sizeHint().height())

    # The selection rows act on the preview, so they go right under it
    # (the left column has no room to spare).
    plot_box = ui.widget_dfx
    plot_grid = plot_box.parentWidget().layout()
    plot_index = plot_grid.indexOf(plot_box)
    plot_cell = plot_grid.getItemPosition(plot_index) if plot_index >= 0 else (1, 1, 1, 2)
    column = QWidget(plot_box.parentWidget())
    column.setObjectName('widget_dxf_preview')
    cv = QVBoxLayout(column)
    cv.setContentsMargins(0, 0, 0, 0)
    cv.setSpacing(6)
    plot_grid.removeWidget(plot_box)
    plot_box.setParent(column)
    cv.addWidget(plot_box, 1)
    holder = column            # parent of the row widgets below
    rows = QGridLayout()
    rows.setHorizontalSpacing(6)
    rows.setVerticalSpacing(4)
    label = QLabel("Contacts", holder)
    draw = QPushButton("Draw Region", holder)
    draw.setObjectName('pushButton_dxf_region')
    draw.setCheckable(True)
    draw.setToolTip("Show the drawing, then drag a rectangle around the contacts to use "
                    "(e.g. one shank of a multi-shank drawing). Drag it or its corners to adjust.")
    set_button = QPushButton("Set", holder)
    set_button.setObjectName('pushButton_dxf_region_set')
    set_button.setToolTip("Use the contacts inside the rectangle as this shank's channels")
    clear = QPushButton("Clear", holder)
    clear.setObjectName('pushButton_dxf_region_clear')
    clear.setToolTip("Use every contact on the layer again")
    status = QLabel(holder)
    status.setObjectName('label_dxf_region')
    status.setWordWrap(True)
    for c, w in enumerate((label, draw, set_button, clear, status)):
        rows.addWidget(w, 0, c)
    ui.pushButton_dxf_region, ui.pushButton_dxf_region_set = draw, set_button
    ui.pushButton_dxf_region_clear, ui.label_dxf_region = clear, status
    draw.toggled.connect(lambda on: _start_drawing(ui, CONTACTS) if on else _stop_drawing(ui, CONTACTS))
    set_button.clicked.connect(lambda _=False: set_selection(ui, CONTACTS))
    clear.clicked.connect(lambda _=False: clear_selection(ui, CONTACTS))

    # Fibres: the layer they are drawn on, and how far from a contact its
    # two lines may be.
    fiber_combo = QComboBox(holder)
    fiber_combo.setObjectName('comboBox_dxf_fiber_layer')
    fiber_combo.setToolTip(
        "The layer that sets the fibres' length, usually the etch layer. Each channel's "
        "fibre is the pair of straight lines on it going up on either side of the channel "
        "(starting a little above and beside it); the fibre starts where those lines end. "
        "'None' starts fibres 'Artificial extension' above the contacts.")
    fiber_combo.addItem("None", NO_FIBER_LAYER)
    reach = QDoubleSpinBox(holder)
    reach.setObjectName('doubleSpinBox_dxf_fiber_reach')
    reach.setRange(0.5, 1000.0)
    reach.setDecimals(1)
    reach.setValue(DEFAULT_REACH_UM)
    reach.setSuffix(" µm")
    reach.setPrefix("within ")
    reach.setToolTip("How far from a channel's outline its two fibre lines may start, "
                     "sideways and above it")
    fiber_status = QLabel(holder)
    fiber_status.setObjectName('label_dxf_fibers')
    fiber_status.setWordWrap(True)
    rows.addWidget(QLabel("Fibres", holder), 1, 0)
    rows.addWidget(fiber_combo, 1, 1, 1, 2)
    rows.addWidget(reach, 1, 3)
    rows.addWidget(fiber_status, 1, 4)
    ui.comboBox_dxf_fiber_layer, ui.doubleSpinBox_dxf_fiber_reach = fiber_combo, reach
    ui.label_dxf_fibers = fiber_status
    fiber_combo.currentIndexChanged.connect(lambda *_: _after_change(ui))
    reach.valueChanged.connect(lambda *_: _after_change(ui))
    rows.setColumnStretch(4, 1)
    cv.addLayout(rows)
    plot_grid.addWidget(column, *plot_cell)
    _set_enabled(ui, False)
    return combo


def _buttons(ui, target):
    return (ui.pushButton_dxf_region, ui.pushButton_dxf_region_set,
            ui.pushButton_dxf_region_clear, ui.label_dxf_region)


def _set_enabled(ui, on):
    ui.comboBox_dxf_layer.setEnabled(on)
    draw, set_button, clear, status = _buttons(ui, CONTACTS)
    draw.setEnabled(on)
    clear.setEnabled(on)
    set_button.setEnabled(False)
    ui.comboBox_dxf_fiber_layer.setEnabled(on)
    ui.doubleSpinBox_dxf_fiber_reach.setEnabled(on)
    if not on:
        status.setText("")
        ui.label_dxf_fibers.setText("")


def default_layer(layers):
    """The layer to pre-select from [(name, n_shapes)]."""
    usable = [name for name, n in layers if n > 0]
    named = [name for name in usable if _CONTACT_NAME.search(name)]
    if len(named) == 1:
        return named[0]
    if len(usable) == 1:
        return usable[0]
    return ALL_LAYERS


def default_fiber_layer(info, layer):
    """The fibre layer to pre-select: of the layers named like the etch
    layer, the one giving fibres to the most contacts on `layer` (at least
    half of them); else None (Artificial extension)."""
    try:
        contacts = _contact_centroids(info, layer)
    except ValueError:
        return NO_FIBER_LAYER
    halves = _contact_half_sizes(info, layer)
    best, best_n = NO_FIBER_LAYER, 0
    for name, n in fiber_layers(info):
        if not n or not _FIBER_NAME.search(name):
            continue
        starts, _ = find_fiber_starts(info, contacts, halves, name, DEFAULT_REACH_UM)
        found = int((~np.isnan(starts[:, 0])).sum())
        if found > best_n:
            best, best_n = name, found
    return best if best_n and 2 * best_n >= len(contacts) else NO_FIBER_LAYER


def _layer_counts(info):
    counts = {name: 0 for name in info["layers"]}
    for shape in info["shapes"]:
        counts[shape["layer"]] = counts.get(shape["layer"], 0) + 1
    return list(counts.items())


def fill(ui, path):
    """Load `path`: list its layers, forget the selections, show the
    drawing. Returns [(layer, n_shapes)]; raises what the DXF reader raised
    (the picker is then left disabled)."""
    install(ui)
    sel = ui.dxf_selection
    combo = ui.comboBox_dxf_layer
    combo.blockSignals(True)
    combo.clear()
    sel.path, sel.info = path, None
    sel.targets = {CONTACTS: _Target()}
    fiber_combo = ui.comboBox_dxf_fiber_layer
    fiber_combo.blockSignals(True)
    fiber_combo.clear()
    fiber_combo.addItem("None", NO_FIBER_LAYER)
    fiber_combo.blockSignals(False)
    _sync_artificial_extension(ui)
    try:
        sel.info = read_dxf_shapes(path)
    except Exception:
        combo.addItem("Couldn't read the DXF", ALL_LAYERS)
        _set_enabled(ui, False)
        combo.blockSignals(False)
        raise
    layers = _layer_counts(sel.info)
    combo.addItem(f"All layers ({len(sel.info['shapes'])} shapes)", ALL_LAYERS)
    model = combo.model()
    for name, n in layers:
        combo.addItem(f"{name}  ({n} shape{'s' if n != 1 else ''})" if n
                      else f"{name}  (no closed shapes)", name)
        if not n:
            item = model.item(combo.count() - 1)
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
    default = default_layer(layers)
    combo.setCurrentIndex(0 if default is ALL_LAYERS else max(combo.findData(default), 0))
    fiber_combo.blockSignals(True)
    fmodel = fiber_combo.model()
    for name, n in fiber_layers(sel.info):
        fiber_combo.addItem(f"{name}  ({n} straight line{'s' if n != 1 else ''})" if n
                            else f"{name}  (no straight lines)", name)
        if not n:
            item = fmodel.item(fiber_combo.count() - 1)
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
    fdefault = default_fiber_layer(sel.info, combo.currentData())
    if fdefault is not NO_FIBER_LAYER:
        fiber_combo.setCurrentIndex(max(fiber_combo.findData(fdefault), 0))
    fiber_combo.blockSignals(False)
    _set_enabled(ui, True)
    combo.blockSignals(False)
    show_drawing(ui)
    return layers


# -- what owners read ---------------------------------------------------------

def selected(ui):
    """The picked layer name, or None for all layers."""
    combo = getattr(ui, 'comboBox_dxf_layer', None)
    if combo is None or not combo.isEnabled():
        return ALL_LAYERS
    return combo.currentData()


def region(ui):
    """The Set contacts region (x_min, y_min, x_max, y_max) in DXF units, or None."""
    sel = getattr(ui, 'dxf_selection', None)
    return None if sel is None else sel.targets[CONTACTS].region


def fiber_layer(ui):
    """The layer the fibres are drawn on, or None (fibres start 'Artificial
    extension' above their contacts)."""
    combo = getattr(ui, 'comboBox_dxf_fiber_layer', None)
    if combo is None or not combo.isEnabled():
        return NO_FIBER_LAYER
    return combo.currentData()


def fiber_reach_um(ui):
    """How far (µm) from a contact its two fibre lines may start."""
    spin = getattr(ui, 'doubleSpinBox_dxf_fiber_reach', None)
    return DEFAULT_REACH_UM if spin is None else float(spin.value())


# -- Set / Clear ----------------------------------------------------------------

def set_selection(ui, target, new_region=None):
    """Use the drawn rectangle (or `new_region`) for `target`."""
    sel = ui.dxf_selection
    t = sel.targets[target]
    reg = new_region if new_region is not None else t.pending
    if reg is None:
        return
    t.region = tuple(float(v) for v in reg)
    t.pending = None
    _after_change(ui)


def clear_selection(ui, target):
    sel = ui.dxf_selection
    t = sel.targets[target]
    t.region = t.pending = None
    _remove_roi(sel, t)
    _after_change(ui)


def _sync_artificial_extension(ui):
    """'Artificial extension' only matters while no fibre starts are set."""
    starts_set = fiber_layer(ui) is not None
    spin = getattr(ui, 'spinBox_artificial_extension', None)
    if spin is not None:
        spin.setEnabled(not starts_set)
        spin.setToolTip("Not used: fibres start where their lines end (Fibres)"
                        if starts_set else "How far above the top contact the fibres start")


def _after_change(ui):
    sel = ui.dxf_selection
    _sync_artificial_extension(ui)
    if sel.plot is not None and sel.items:
        show_drawing(ui)
    else:
        _refresh(ui)
    sel.changed.emit()


# -- preview ------------------------------------------------------------------

def _plot(ui):
    from trajectory_planning.dfx_geometry import ensure_dfx_plot
    return ensure_dfx_plot(ui.widget_dfx)


def _scale(ui):
    return float(ui.spinBox_um_per_unit.value())


def _outline_xy(shapes, k):
    """All outlines as one NaN-separated polyline (one plot item, fast)."""
    if not shapes:
        return np.empty(0), np.empty(0)
    parts = [np.vstack([s["xy"], s["xy"][:1], [[np.nan, np.nan]]]) for s in shapes]
    xy = np.vstack(parts) * k
    return xy[:, 0], xy[:, 1]


def _remove_roi(sel, t):
    if t.roi is not None and sel.plot is not None:
        try:
            sel.plot.removeItem(t.roi)
        except RuntimeError:
            pass
    t.roi = None


def show_drawing(ui):
    """Draw the loaded DXF in the preview: other layers grey, the chosen
    layer orange, contacts and fibre starts as dots, the fibres once both
    are set, and each selection's rectangle (dashed: drawn, not Set yet)."""
    sel = getattr(ui, 'dxf_selection', None)
    if sel is None or sel.info is None:
        return
    plot = _plot(ui)
    sel.plot = plot
    plot.clear()
    for t in sel.targets.values():
        t.roi = None
    sel.items = []
    k = _scale(ui)
    layer = selected(ui)
    shapes = sel.info["shapes"]
    on_layer = [s for s in shapes if layer is None or s["layer"] == layer]
    others = [s for s in shapes if not (layer is None or s["layer"] == layer)]
    for group, pen in ((others, _PEN_OTHER), (on_layer, _PEN_LAYER)):
        x, y = _outline_xy(group, k)
        if x.size:
            sel.items.append(plot.plot(x, y, pen=pen, connect='finite'))
    sel.runs = pg.PlotDataItem([], [], pen=_PEN_RUNS, connect='pairs')
    sel.fibers = pg.PlotDataItem([], [], pen=_PEN_FIBER, connect='pairs')
    sel.start_dots = pg.ScatterPlotItem(size=9, pen=pg.mkPen((255, 90, 230), width=1.5),
                                        symbol='o')
    sel.contact_dots = pg.ScatterPlotItem(size=7, pen=None)
    sel.missing_dots = pg.ScatterPlotItem(size=13, pen=pg.mkPen((255, 60, 60), width=2),
                                          brush=None, symbol='o')
    for item in (sel.runs, sel.fibers, sel.start_dots, sel.contact_dots, sel.missing_dots):
        plot.addItem(item)
        sel.items.append(item)
    for target, t in sel.targets.items():
        reg = t.pending if t.pending is not None else t.region
        if reg is not None:
            _add_roi(ui, target, reg, pending=t.pending is not None)
    _refresh(ui)

    # Fit the chosen layer (a wafer outline on another layer can be metres
    # wide) plus the selections; drop any view limits a bend-run preview
    # left on the plot.
    vb = plot.getViewBox()
    vb.setLimits(xMin=None, xMax=None, yMin=None, yMax=None,
                 minXRange=None, maxXRange=None, minYRange=None, maxYRange=None)
    boxes = [s["xy"] for s in (on_layer or shapes)]
    lines = getattr(sel, 'fiber_lines', None)
    if lines is not None and len(lines):
        boxes.append(lines.reshape(-1, 2))
    for t in sel.targets.values():
        if t.region is not None:
            x0, y0, x1, y1 = t.region
            boxes.append(np.array([[x0, y0], [x1, y1]]))
    pts = np.vstack(boxes) * k
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    pad = 0.08 * max(hi[0] - lo[0], hi[1] - lo[1], 1e-9)
    vb.setRange(xRange=(lo[0] - pad, hi[0] + pad), yRange=(lo[1] - pad, hi[1] + pad), padding=0)


def _refresh(ui):
    """Dot colours, fibre lines and both status lines."""
    sel = ui.dxf_selection
    if sel.info is None:
        return
    k = _scale(ui)
    layer = selected(ui)
    tc = sel.targets[CONTACTS]

    shapes = contact_shapes(sel.info, layer)
    centres = np.array([shape_centroid(s) for s in shapes]).reshape(-1, 2)
    used = np.array([in_region(c, tc.region) for c in centres], dtype=bool)
    in_pending = (np.array([in_region(c, tc.pending) for c in centres], dtype=bool)
                  if tc.pending is not None else None)
    n_used = int(used.sum())
    flayer = fiber_layer(ui)
    if n_used:
        contacts = _contact_centroids(sel.info, layer, tc.region)
        halves = _contact_half_sizes(sel.info, layer, tc.region)
    else:
        contacts, halves = np.empty((0, 2)), np.empty((0, 2))
    if flayer is not None:
        starts, pairs = find_fiber_starts(sel.info, contacts, halves, flayer,
                                          fiber_reach_um(ui) / max(k, 1e-12))
    else:
        starts, pairs = np.empty((0, 2)), []
    fiber_lines = np.array([run for pair in pairs if pair for run in pair]).reshape(-1, 4)
    sel.fiber_lines = fiber_lines
    found = ~np.isnan(starts[:, 0]) if len(starts) else np.zeros(0, bool)
    n_found = int(found.sum())

    def draw_dots(item, pts, brushes):
        if item is None:
            return
        try:
            item.setData(pos=pts * k, brush=brushes)
        except RuntimeError:            # plot rebuilt by a bend-run preview
            pass

    def draw_lines(item, pts):
        if item is None:
            return
        pts = np.asarray(pts, float).reshape(-1, 2) * k
        try:
            item.setData(pts[:, 0], pts[:, 1], connect='pairs')
        except RuntimeError:
            pass

    if getattr(sel, 'contact_dots', None) is not None:
        brushes = []
        for i in range(len(centres)):
            if in_pending is not None:
                brushes.append(_YELLOW if in_pending[i] else _GREY)
            else:
                brushes.append(_GREEN if used[i] else _GREY)
        draw_dots(sel.contact_dots, centres, brushes)
        draw_dots(sel.start_dots, starts[found], _MAGENTA)
        missing = contacts[~found] if len(starts) else np.empty((0, 2))
        draw_dots(sel.missing_dots, missing, _HOLLOW)
        draw_lines(sel.runs, fiber_lines.reshape(-1, 2))
        draw_lines(sel.fibers, np.column_stack([starts[found], contacts[found]]).reshape(-1, 2))

    # contacts status
    draw, set_button, _clear, status = _buttons(ui, CONTACTS)
    n_used = int(used.sum())
    if tc.pending is not None:
        status.setText(f"Rectangle: {int(in_pending.sum())} of {len(centres)} contacts. "
                       "Press Set to use them.")
    elif tc.region is not None:
        status.setText(f"{n_used} of {len(centres)} contacts set as channels.")
    else:
        status.setText(f"All {len(centres)} contacts on the layer are used.")
    set_button.setEnabled(tc.pending is not None)
    _warn(status, n_used == 0 or (in_pending is not None and not in_pending.any()))

    # fibres status
    status = ui.label_dxf_fibers
    problem = flayer is not None and n_found < n_used
    if flayer is None:
        status.setText("None: fibres start 'Artificial extension' above their contacts.")
    elif not problem:
        status.setText(f"Fibres found for all {n_used} channels.")
    else:
        status.setText(f"Fibres found for {n_found} of {n_used} channels (red: none). Each "
                       "needs a straight line going up on each side, within the distance set.")
    _warn(status, problem)


def _warn(label, on):
    label.setStyleSheet("color: #ff6b6b;" if on else "")


def _add_roi(ui, target, reg, pending):
    sel = ui.dxf_selection
    t = sel.targets[target]
    k = _scale(ui)
    x0, y0, x1, y1 = reg
    roi = pg.RectROI([min(x0, x1) * k, min(y0, y1) * k],
                     [abs(x1 - x0) * k, abs(y1 - y0) * k],
                     pen=(_ROI_PEN_PENDING if pending else _ROI_PEN)[target], invertible=True)
    roi.addScaleHandle([0, 0], [1, 1])
    roi.addScaleHandle([1, 0], [0, 1])
    roi.addScaleHandle([0, 1], [1, 0])
    roi.setZValue(10)
    sel.plot.addItem(roi)
    t.roi = roi

    def moved():
        # Moving or resizing a rectangle makes it a pending one again.
        pos, size = roi.pos(), roi.size()
        t.pending = (pos.x() / k, pos.y() / k, (pos.x() + size.x()) / k, (pos.y() + size.y()) / k)
        roi.setPen(_ROI_PEN_PENDING[target])
        _refresh(ui)
    roi.sigRegionChanged.connect(lambda *_: moved())


def _start_drawing(ui, target):
    sel = ui.dxf_selection
    if sel.info is None:
        _buttons(ui, target)[0].setChecked(False)
        return
    show_drawing(ui)            # the bend-run preview may be showing
    sel.drawing = target
    vb = sel.plot.getViewBox()
    if not getattr(vb, '_dxf_drag_hooked', False):
        default = vb.mouseDragEvent

        def drag(ev, axis=None):
            active = getattr(ui, 'dxf_selection', None)
            if active is None or active.drawing is None or ev.button() != Qt.LeftButton:
                return default(ev, axis)
            ev.accept()
            if not ev.isFinish():
                vb.updateScaleBox(ev.buttonDownPos(), ev.pos())
                return
            vb.rbScaleBox.hide()
            rect = vb.childGroup.mapRectFromParent(
                QRectF(QPointF(ev.buttonDownPos()), QPointF(ev.pos()))).normalized()
            k = _scale(ui)
            which = active.drawing
            t = active.targets[which]
            _remove_roi(active, t)
            t.pending = (rect.left() / k, rect.top() / k, rect.right() / k, rect.bottom() / k)
            _add_roi(ui, which, t.pending, pending=True)
            _buttons(ui, which)[0].setChecked(False)      # back to pan/zoom
            _refresh(ui)

        vb.mouseDragEvent = drag
        vb._dxf_drag_hooked = True
    _buttons(ui, target)[0].setText("Drag on the drawing…")


def _stop_drawing(ui, target):
    sel = ui.dxf_selection
    if sel.drawing == target:
        sel.drawing = None
    _buttons(ui, target)[0].setText("Draw Region")
