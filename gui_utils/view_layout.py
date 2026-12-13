# This Python file uses the following encoding: utf-8
"""Arrange the axial / sagittal / coronal / 3D views (gridLayout_143 on
page_23) by the shape of the images they show, not as four equal cells.

The three slices have very different shapes: for a rat (WHS, 20 x 40 x 20
mm, RL x AP x DV) the axial slice is portrait (RL wide, AP tall) while the
sagittal one is landscape (AP wide, DV tall). Four equal landscape cells
leave the axial image a thin strip with empty space on both sides.

Fit-to-window zooms all views together, so what matters is the largest
COMMON scale (pixels per mm) at which all three slices fit in their cells.
Two arrangements are tried, each with its splits searched on a small grid,
and the one with the larger common scale wins:

    "grid"  2 x 2:  axial    | sagittal        "tall"  axial | sagittal
                    coronal  | 3D                      (full |-----------
                                                      height)| coronal | 3D

The cell sizes are set through row/column stretch factors. It re-runs
(debounced) when the page is resized and when a new volume is loaded
(refresh()); when the arrangement or the volume changes, the views are
re-fitted, as Fit-to-Zoom would.
"""
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QWidget

_DEBOUNCE_MS = 120
_SWITCH_GAIN = 1.05      # change arrangement only for a >5% larger scale
_STEPS = [i / 20 for i in range(5, 16)]   # split fractions 0.25 .. 0.75

# grid rows/columns of gridLayout_143 used for views (rows 1/3 are spare)
_ROW_TOP, _ROW_BOTTOM = 0, 2
_CONTROLS_COLUMN = 3


def extents_mm(lm):
    """(width, height) in mm of the axial, sagittal and coronal images, or
    None when nothing is loaded. Same mapping as the views: axial = RL x AP,
    sagittal = AP x DV, coronal = RL x DV."""
    try:
        vol = lm.volumes[0]
        z, y, x = vol.slices[0].shape[:3]
        sz, sy, sx = vol.spacing[:3]
    except Exception:
        return None
    if getattr(vol, 'is_4d', False):
        return None
    return {
        'axial': (x * sx, y * sy),
        'sagittal': (y * sy, z * sz),
        'coronal': (x * sx, z * sz),
    }


def _fit(cell, overhead, extent, minimum):
    """Pixels per mm at which extent fits cell, or 0 if the cell is below
    the widget's minimum size. minimum: (narrowest width, height) or
    (narrowest width, height, one-line width, extra height): below the
    one-line width the view's layer controls wrap onto a second line
    (layer_strip.set_wrapped), costing extra height."""
    w, h = cell
    if w < minimum[0] or h < minimum[1]:
        return 0.0
    extra_h = minimum[3] if len(minimum) > 3 and w < minimum[2] else 0
    w, h = w - overhead[0], h - overhead[1] - extra_h
    if w <= 0 or h <= 0:
        return 0.0
    return min(w / extent[0], h / extent[1])


def cells(mode, W, H, a, b, d=None):
    """Cell sizes (w, h) per view for arrangement mode and splits a (first
    column share), b (top row share), d (coronal share of the bottom-right
    in 'tall')."""
    if mode == 'grid':
        return {'axial': (a * W, b * H), 'sagittal': ((1 - a) * W, b * H),
                'coronal': (a * W, (1 - b) * H), '3d': ((1 - a) * W, (1 - b) * H)}
    right = (1 - a) * W
    return {'axial': (a * W, H), 'sagittal': (right, b * H),
            'coronal': (d * right, (1 - b) * H), '3d': ((1 - d) * right, (1 - b) * H)}


def best_layout(W, H, extents, overhead=None, minimum=None, min_3d=(160, 120), with_3d=True):
    """Search both arrangements; returns (scale, mode, a, b, d) with the
    largest common scale (ties: the larger 3D cell). overhead/minimum: per
    view (w, h) in px taken off each cell (buttons under the image) and
    the smallest cell the view's own controls allow."""
    overhead = overhead or {}
    minimum = minimum or {}
    best = None
    for mode in ('grid', 'tall'):
        for a in _STEPS:
            for b in _STEPS:
                for d in (_STEPS if mode == 'tall' else [None]):
                    cs = cells(mode, W, H, a, b, d)
                    if with_3d and (cs['3d'][0] < min_3d[0] or cs['3d'][1] < min_3d[1]):
                        continue
                    s = min(_fit(cs[v], overhead.get(v, (0, 0)), extents[v], minimum.get(v, (0, 0)))
                            for v in ('axial', 'sagittal', 'coronal'))
                    area_3d = cs['3d'][0] * cs['3d'][1] if with_3d else 0
                    key = (round(s, 3), area_3d)
                    if best is None or key > best[0]:
                        best = (key, s, mode, a, b, d)
    if best is None:
        return None
    return best[1:]


class ViewLayout(QObject):
    def __init__(self, mw):
        super().__init__(mw.ui.page_23)
        self.mw = mw
        ui = mw.ui
        self.grid = ui.gridLayout_143
        self.views = {'axial': ui.stackedWidget_axial, 'sagittal': ui.stackedWidget_sagittal,
                      'coronal': ui.stackedWidget_coronal, '3d': ui.frame_view3d}
        self.mode = None
        self._extents = None
        self._widths = {}   # view -> (one-line width, narrowest width, extra height)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.apply)
        self._placed = None
        self._force_refit = False
        self._move_controls()
        ui.page_23.installEventFilter(self)
        # a view's controls changing (strips/cursor boxes shown with
        # trajectory planning) changes how narrow it can get
        for v in ('axial', 'sagittal', 'coronal'):
            self.views[v].installEventFilter(self)

    def _move_controls(self):
        """The control column (scrollArea_viewControls, or the bare
        stackedWidget_3d_tp before it's wrapped) moves from column 2 to 3,
        leaving columns 0-2 for views."""
        grid = self.grid
        for i in range(grid.count()):
            row, col, rs, cs = grid.getItemPosition(i)
            if col == 2:
                item = grid.itemAt(i)
                widget = item.widget()
                if widget is not None:
                    grid.removeWidget(widget)
                    grid.addWidget(widget, row, _CONTROLS_COLUMN, rs, cs)
                break
        grid.setColumnStretch(2, 0)
        grid.setColumnStretch(_CONTROLS_COLUMN, 0)

    def eventFilter(self, obj, event):
        t = event.type()
        if obj is self.mw.ui.page_23:
            if t in (QEvent.Resize, QEvent.Show):
                self._timer.start(_DEBOUNCE_MS)
        elif t == QEvent.LayoutRequest and not self._timer.isActive():
            self._timer.start(_DEBOUNCE_MS)
        return False

    def refresh(self):
        """After a load: re-arrange and always re-fit (the load's own
        fit_to_window leaves the views at different scales)."""
        self._force_refit = True
        self._timer.start(0)

    def _available(self):
        page = self.mw.ui.page_23
        spacing = max(self.grid.horizontalSpacing(), 0)
        controls_w = 0
        for i in range(self.grid.count()):
            row, col, rs, cs = self.grid.getItemPosition(i)
            w = self.grid.itemAt(i).widget()
            if col == _CONTROLS_COLUMN and w is not None and w.isVisible():
                controls_w = w.width() + spacing
        m = self.grid.contentsMargins()
        W = page.width() - controls_w - m.left() - m.right() - spacing
        H = page.height() - m.top() - m.bottom() - max(self.grid.verticalSpacing(), 0)
        return W, H

    _STRIP_INDEX = {'axial': 0, 'sagittal': 1, 'coronal': 2}

    def _strips(self):
        return getattr(self.mw.ui, 'layer_strips', None)

    def _measure_widths(self):
        """Per view: its one-line minimum width, how much narrower it can
        get with the layer strip wrapped below, and the height that costs.
        Measured every time (contents change: strips appear with trajectory
        planning, cursor boxes come and go)."""
        strips = self._strips()
        for v, i in self._STRIP_INDEX.items():
            cell = self.views[v]
            hint = cell.minimumSizeHint().width()
            strip = strips.strips[i] if strips is not None else None
            if strip is not None and strip['widget'].isVisibleTo(cell):
                sw = strips.strip_width(i)
                full = hint + sw if strip['wrapped'] else hint
                narrow = max(full - sw, 120)
                extra = strip['widget'].sizeHint().height() + 6
            else:
                full, narrow, extra = hint, hint, 0
            self._widths[v] = (full, narrow, extra)

    def _overheads(self, lm):
        """Per view: (cell - VTK widget) size now without a wrapped strip,
        i.e. the buttons around the image, and the view's minimum sizes."""
        self._measure_widths()
        strips = self._strips()
        overhead, minimum = {}, {}
        widgets = getattr(lm, 'vtk_widgets', {}).get(0, {}) if lm is not None else {}
        for v in ('axial', 'sagittal', 'coronal'):
            cell = self.views[v]
            full, narrow, extra = self._widths[v]
            vtk = widgets.get(v)
            if vtk is not None and vtk.isVisible() and cell.width() > 0:
                dh = max(cell.height() - vtk.height(), 0)
                if strips is not None and strips.strips[self._STRIP_INDEX[v]]['wrapped']:
                    dh = max(dh - extra, 0)
                overhead[v] = (max(cell.width() - vtk.width(), 0), dh)
            else:
                overhead[v] = (0, 40)
            minimum[v] = (narrow, cell.minimumSizeHint().height(), full, extra)
        return overhead, minimum

    def apply(self):
        ui = self.mw.ui
        if not ui.page_23.isVisible():
            return
        lm = getattr(self.mw, 'LoadMRI', None)
        extents = extents_mm(lm) if lm is not None else None
        if extents is None:
            self._place('grid', 0.5, 0.5, None)
            return
        W, H = self._available()
        if W < 200 or H < 200:
            return
        overhead, minimum = self._overheads(lm)
        with_3d = self.views['3d'].isVisibleTo(ui.page_23)
        found = best_layout(W, H, extents, overhead, minimum, with_3d=with_3d)
        if found is None:
            return
        scale, mode, a, b, d = found
        if self.mode is not None and mode != self.mode and self._extents == extents:
            # keep the current arrangement unless the other is clearly better
            keep = best_layout_for(self.mode, W, H, extents, overhead, minimum, with_3d)
            if keep is not None and scale < keep[0] * _SWITCH_GAIN:
                scale, mode, a, b, d = keep
        changed = mode != self.mode or extents != self._extents or self._force_refit
        self._force_refit = False
        # narrow views put their layer controls on a second line
        strips = self._strips()
        if strips is not None:
            for v, (cw, _ch) in cells(mode, W, H, a, b, d).items():
                if v in self._STRIP_INDEX:
                    strips.set_wrapped(self._STRIP_INDEX[v], cw < self._widths[v][0])
        self._place(mode, a, b, d)
        self._extents = extents
        if changed:
            QTimer.singleShot(30, self._refit)

    def _place(self, mode, a, b, d):
        key = (mode, a, b, d)
        if key == self._placed:
            return
        self._placed = key
        grid = self.grid
        for w in self.views.values():
            grid.removeWidget(w)
        if mode == 'grid':
            grid.addWidget(self.views['axial'], _ROW_TOP, 0, 1, 1)
            grid.addWidget(self.views['sagittal'], _ROW_TOP, 1, 1, 2)
            grid.addWidget(self.views['coronal'], _ROW_BOTTOM, 0, 1, 1)
            grid.addWidget(self.views['3d'], _ROW_BOTTOM, 1, 1, 2)
            stretches = (a, 1 - a, 0)
        else:
            grid.addWidget(self.views['axial'], _ROW_TOP, 0, 3, 1)
            grid.addWidget(self.views['sagittal'], _ROW_TOP, 1, 1, 2)
            grid.addWidget(self.views['coronal'], _ROW_BOTTOM, 1, 1, 1)
            grid.addWidget(self.views['3d'], _ROW_BOTTOM, 2, 1, 1)
            stretches = (a, (1 - a) * d, (1 - a) * (1 - d))
        for col, s in enumerate(stretches):
            grid.setColumnStretch(col, int(round(s * 1000)))
            # the stretch decides the share: no minimum widths in the way
            grid.setColumnMinimumWidth(col, 0)
        grid.setRowStretch(_ROW_TOP, int(round(b * 1000)))
        grid.setRowStretch(_ROW_BOTTOM, int(round((1 - b) * 1000)))
        self.mode = mode

    def _refit(self):
        """Fit-to-Zoom on the view that limits the common scale, so all
        three images fit."""
        lm = getattr(self.mw, 'LoadMRI', None)
        widgets = getattr(lm, 'vtk_widgets', {}) if lm is not None else {}
        if not widgets or 0 not in widgets or self._extents is None:
            return
        # the new cell sizes first, so the views are fitted at their final size
        self.grid.activate()
        for cell in self.views.values():
            if cell.layout() is not None:
                cell.layout().activate()
            for child in cell.findChildren(QWidget):
                if child.layout() is not None:
                    child.layout().activate()
        try:
            from utils.zoom import Zoom
            fits = {}
            for v, extent in self._extents.items():
                w = widgets[0].get(v)
                if w is None or not w.isVisible() or w.height() == 0:
                    continue
                fits[v] = min(w.width() / extent[0], w.height() / extent[1])
            if not fits:
                return
            limiting = min(fits, key=fits.get)
            Zoom.fit_to_window(widgets[0][limiting], widgets.values(), lm.scale_bar, widgets, 0, data_3d=True)
            # fit_to_window keeps the other views' old zoom ratios; give
            # them the limiting view's scale (px per mm) instead, so all
            # three show the same scale and all fit
            ren = widgets[0][limiting].GetRenderWindow().GetRenderers().GetFirstRenderer()
            px_per_unit = widgets[0][limiting].height() / (2 * ren.GetActiveCamera().GetParallelScale())
            for v in fits:
                if v == limiting:
                    continue
                w = widgets[0][v]
                r = w.GetRenderWindow().GetRenderers().GetFirstRenderer()
                cam = r.GetActiveCamera()
                cam.ParallelProjectionOn()
                cam.SetParallelScale(w.height() / (2 * px_per_unit))
                x0, x1, y0, y1, z0, z1 = r.ComputeVisiblePropBounds()
                Zoom.recenter_camera_to_world_point(cam, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
                r.ResetCameraClippingRange()
                if v in lm.scale_bar:
                    lm.scale_bar[v].update_bar(r, v, length_cm=1.0)
                Zoom.update_bounds(v, cam, r)
            lm.render()
        except Exception:
            import traceback
            traceback.print_exc()


def best_layout_for(mode, W, H, extents, overhead, minimum, with_3d):
    """best_layout restricted to one arrangement: (scale, mode, a, b, d)."""
    best = None
    for a in _STEPS:
        for b in _STEPS:
            for d in (_STEPS if mode == 'tall' else [None]):
                cs = cells(mode, W, H, a, b, d)
                if with_3d and (cs['3d'][0] < 160 or cs['3d'][1] < 120):
                    continue
                s = min(_fit(cs[v], overhead.get(v, (0, 0)), extents[v], minimum.get(v, (0, 0)))
                        for v in ('axial', 'sagittal', 'coronal'))
                if best is None or s > best[0]:
                    best = (s, mode, a, b, d)
    return best


def install(mw):
    mw.ui.view_layout = ViewLayout(mw)
    return mw.ui.view_layout


def refresh(mw):
    layout = getattr(mw.ui, 'view_layout', None)
    if layout is not None:
        layout.refresh()
