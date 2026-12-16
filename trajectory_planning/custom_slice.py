# This Python file uses the following encoding: utf-8
"""Custom (oblique) slice in the fourth view cell, switchable with the 3D view.

Two lines, each with its own job and its own button, drawn in the 2D views
(two clicks each, the same clicks as Measure Distance; ends can be dragged
afterwards, and drawing a line again replaces it):

- the in-plane line (magenta) lies on the slice: the slice passes through it;
- the normal line (cyan) gives the slice's normal direction. Its component
  along the in-plane line is removed so the in-plane line lies exactly on
  the slice; the caption says how far off perpendicular it was drawn.

The slice shows the in-plane line, and a cyan cross where the normal line
crosses it. The scroll wheel moves the slice along its normal; hovering
names the atlas region.

Pure geometry (view_to_voxel, plane_from_inplane_and_normal, plane_frame,
sample_plane) is kept free of Qt/VTK so it can be tested on its own.
"""
import numpy as np
from PySide6 import QtWidgets
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from scipy import ndimage

from core.measurement import Measurement

MAX_PIXELS = 900          # longest side of the resampled slice
INPLANE_COLOR = (1.0, 0.0, 1.0)    # magenta
NORMAL_COLOR = (0.0, 0.9, 1.0)     # cyan
LABEL_OPACITY = 0.4


# ------------------------------------------------------------- geometry --
def view_to_voxel(view_name, world_xy, slice_zyx, shape_zyx, spacing_zyx):
    """Voxel (x, y, z) of a point drawn at world (X, Y) in a 2D view whose
    slice index (z, y, x) was slice_zyx. Inverse of rendering.py's
    _atlas_point_display_xy."""
    X, Y = world_xy
    nz, ny, nx = shape_zyx
    sz, sy, sx = spacing_zyx
    if view_name == 'axial':        # (x, y) in plane, z fixed
        return np.array([nx - 1 - X / sx, Y / sy, slice_zyx[0]], dtype=float)
    if view_name == 'coronal':      # (x, z) in plane, y fixed
        return np.array([nx - 1 - X / sx, slice_zyx[1], Y / sz], dtype=float)
    # sagittal: (y, z) in plane, x fixed
    return np.array([slice_zyx[2], ny - 1 - X / sy, Y / sz], dtype=float)


def plane_from_inplane_and_normal(l0, l1, n0, n1):
    """Slice through the in-plane segment l0-l1 (mm) whose normal is the
    direction of n0-n1, made perpendicular to the in-plane line so that line
    lies exactly on the slice. Returns (centre, normal, off_deg) -- centre is
    the in-plane line's midpoint, off_deg how far the normal line was from
    perpendicular to it -- or None if either line is degenerate or they are
    (near) parallel."""
    l0, l1, n0, n1 = (np.asarray(p, dtype=float) for p in (l0, l1, n0, n1))
    d, n = l1 - l0, n1 - n0
    if np.linalg.norm(d) < 1e-9 or np.linalg.norm(n) < 1e-9:
        return None
    d /= np.linalg.norm(d)
    n /= np.linalg.norm(n)
    off_deg = float(np.degrees(np.arcsin(min(1.0, abs(n @ d)))))
    n = n - (n @ d) * d
    if np.linalg.norm(n) < 1e-3:
        return None
    n /= np.linalg.norm(n)
    return (l0 + l1) / 2, n, off_deg


def line_plane_crossing(p0, p1, centre, normal):
    """Where the infinite line p0-p1 crosses the plane, or None if parallel."""
    p0, p1 = np.asarray(p0, dtype=float), np.asarray(p1, dtype=float)
    d = p1 - p0
    denom = d @ normal
    if abs(denom) < 1e-12:
        return None
    return p0 + ((np.asarray(centre) - p0) @ normal) / denom * d


def plane_frame(normal):
    """In-plane (right, up) unit vectors, oriented like the 2D views: up is
    superior (+z), or anterior-ish (+y) for a near-axial plane; right is -x
    (as the views draw it), or -y for a near-sagittal plane."""
    n = np.asarray(normal, dtype=float)
    n = n / np.linalg.norm(n)
    up_ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
    up = up_ref - (up_ref @ n) * n
    up /= np.linalg.norm(up)
    right = np.cross(up, n)
    right /= np.linalg.norm(right)
    right_ref = np.array([-1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, -1.0, 0.0])
    if right @ right_ref < 0:
        right = -right
    return right, up


def sample_plane(volumes, spacing_zyx, centre_mm, right, up, max_pixels=MAX_PIXELS):
    """Resample each (zyx) volume on the plane through centre_mm spanned by
    right/up (mm, xyz). `volumes` is a list of (array, order). Returns
    (images, pixel_mm, (u0, v1)) with images[k] of shape (rows, cols), row 0
    at the top (largest v), and (u0, v1) the mm coordinates of the top-left
    pixel relative to centre_mm."""
    spacing_zyx = np.asarray(spacing_zyx, dtype=float)
    shape_zyx = np.array(volumes[0][0].shape)
    extent_xyz = (shape_zyx[::-1] - 1) * spacing_zyx[::-1]
    corners = np.array([[x, y, z] for x in (0, extent_xyz[0]) for y in (0, extent_xyz[1])
                        for z in (0, extent_xyz[2])]) - centre_mm
    us, vs = corners @ right, corners @ up
    u0, u1, v0, v1 = us.min(), us.max(), vs.min(), vs.max()
    pixel = float(spacing_zyx.min())
    pixel = max(pixel, max(u1 - u0, v1 - v0) / max_pixels)
    cols = max(int(np.ceil((u1 - u0) / pixel)), 1)
    rows = max(int(np.ceil((v1 - v0) / pixel)), 1)
    uu = u0 + (np.arange(cols) + 0.5) * pixel
    vv = v1 - (np.arange(rows) + 0.5) * pixel
    pts = (np.asarray(centre_mm)[None, None, :] + uu[None, :, None] * right
           + vv[:, None, None] * up)                       # rows, cols, xyz (mm)
    coords = np.stack([pts[..., 2] / spacing_zyx[0], pts[..., 1] / spacing_zyx[1],
                       pts[..., 0] / spacing_zyx[2]])       # z, y, x voxel
    images = [ndimage.map_coordinates(vol, coords, order=order, mode='constant', cval=0)
              for vol, order in volumes]
    return images, pixel, (u0, v1)


def compose_rgb(tp, images, lo, hi):
    """Grey image windowed to lo..hi, with the atlas labels (images[1], if
    sampled) blended in. Returns (rgb uint8, labels or None)."""
    gray = np.clip((images[0] - lo) / (hi - lo), 0, 1)
    rgb = np.repeat(gray[..., None], 3, axis=2)
    lab = None
    if len(images) > 1:
        lab = images[1].astype(int)
        lut = np.zeros((int(lab.max()) + 1, 3))
        for val, entry in getattr(tp, 'tp_labels', {}).items():
            if 0 < int(val) < len(lut):
                lut[int(val)] = entry[:3]
        colored = lab > 0
        rgb[colored] = (1 - LABEL_OPACITY) * rgb[colored] + LABEL_OPACITY * lut[lab[colored]]
    return (rgb * 255).astype(np.uint8), lab


def label_name(tp, lab, row, col):
    """Atlas region name at pixel (row, col) of a sampled label image."""
    if lab is None:
        return ""
    r, c = int(row), int(col)
    if not (0 <= r < lab.shape[0] and 0 <= c < lab.shape[1]) or lab[r, c] == 0:
        return ""
    entry = getattr(tp, 'tp_labels', {}).get(int(lab[r, c]))
    return entry[4] if entry is not None else ""


# ------------------------------------------------------------------ view --
class CustomSliceView(QtWidgets.QWidget):
    """Paints the resampled slice, keeping its aspect, plus the two lines."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setMouseTracking(True)
        self.setMinimumSize(120, 120)
        self._image = None        # QImage (keeps a ref to its buffer)
        self._buffer = None
        self._lines = []          # [(p0, p1, rgb)] in image pixel coordinates
        self._marks = []          # [(p, rgb)] crosses, image pixel coordinates
        self._message = ""
        self._caption = ""

    def set_content(self, rgb=None, lines=(), caption="", message="", marks=()):
        if rgb is not None:
            self._buffer = np.ascontiguousarray(rgb)
            h, w, _ = self._buffer.shape
            self._image = QImage(self._buffer.data, w, h, 3 * w, QImage.Format_RGB888)
        else:
            self._image = self._buffer = None
        self._lines = list(lines)
        self._marks = list(marks)
        self._caption = caption
        self._message = message
        self.update()

    def _target_rect(self):
        if self._image is None:
            return None
        w, h = self._image.width(), self._image.height()
        top = 12 + 18 * (self._caption.count("\n") + 1)      # room for the caption
        avail_h = max(self.height() - top, 1)
        scale = min(self.width() / w, avail_h / h)
        tw, th = w * scale, h * scale
        return QRectF((self.width() - tw) / 2, top + (avail_h - th) / 2, tw, th), scale

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        target = self._target_rect()
        if target is None:
            p.setPen(QColor(170, 170, 170))
            p.drawText(self.rect().adjusted(16, 0, -16, 0), Qt.AlignCenter | Qt.TextWordWrap,
                       self._message)
            p.end()
            return
        rect, scale = target
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(rect, self._image)
        p.setRenderHint(QPainter.Antialiasing)
        def at(q):
            return QPointF(rect.left() + q[0] * scale, rect.top() + q[1] * scale)

        for a, b, color, *width in self._lines:
            p.setPen(QPen(QColor.fromRgbF(*color), width[0] if width else 2))
            p.drawLine(at(a), at(b))
        for q, color in self._marks:
            c = at(q)
            p.setPen(QPen(QColor.fromRgbF(*color), 2))
            p.drawLine(c + QPointF(-7, -7), c + QPointF(7, 7))
            p.drawLine(c + QPointF(-7, 7), c + QPointF(7, -7))
        font = QFont(); font.setPointSize(11)
        p.setFont(font)
        p.setPen(QColor(200, 204, 214))
        p.drawText(QRectF(8, 6, self.width() - 16, 40), Qt.AlignLeft | Qt.AlignTop, self._caption)
        p.end()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if steps:
            self.controller.shift(steps)

    def mouseMoveEvent(self, event):
        target = self._target_rect()
        if target is None:
            return
        rect, scale = target
        pos = event.position()
        col, row = (pos.x() - rect.left()) / scale, (pos.y() - rect.top()) / scale
        text = self.controller.region_at(row, col)
        if text:
            QtWidgets.QToolTip.showText(event.globalPosition().toPoint(), text, self)
        else:
            QtWidgets.QToolTip.hideText()


# ------------------------------------------------------------ controller --
class CustomSlice:
    """Owns the 3D/Custom Slice switch of the fourth cell, the two lines'
    drawing and the resampled slice."""

    KINDS = ('inplane', 'normal')

    def __init__(self, tp):
        self.tp = tp
        ui = tp.ui
        self.lines = {}
        for kind, color in (('inplane', INPLANE_COLOR), ('normal', NORMAL_COLOR)):
            m = Measurement(tp.LoadMRI, None)
            m.colors = list(m.colors) + [color]
            m.color_index = len(m.colors) - 1
            m.on_change = lambda kind=kind: self._line_changed(kind)
            self.lines[kind] = m
        self.drawing = None        # kind being drawn, or None
        self.plane = None          # (centre_mm, normal, off_deg)
        self.offset_mm = 0.0
        self._labels = None
        self._window = None

        body = ui.frame_view3d_body.layout()
        for name in ('_view4_switch', '_view4_assign', '_view4_slice_panel'):   # a re-created planner
            old = getattr(ui, name, None)
            if old is not None:
                old.setParent(None)
                old.deleteLater()

        switch = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(switch)
        row.setContentsMargins(4, 2, 4, 2)
        row.setSpacing(4)
        self.button_3d = QtWidgets.QPushButton("3D")
        self.button_slice = QtWidgets.QPushButton("Custom Slice")
        group = QtWidgets.QButtonGroup(switch)
        for b in (self.button_3d, self.button_slice):
            b.setCheckable(True)
            b.setMinimumHeight(26)
            group.addButton(b)
            row.addWidget(b)
        self.button_3d.setChecked(True)
        self.button_slice.setToolTip("Show a slice defined by a line lying on it and a "
                                     "line along its normal, both drawn in the 2D views")
        row.addStretch(1)
        self.buttons = {}
        for kind, text, color, tip in (
                ('inplane', "In-plane Line", INPLANE_COLOR,
                 "Draw the line the slice passes through: click its two ends in any 2D view. "
                 "Drawing it again replaces it; drag its ends to adjust."),
                ('normal', "Normal Line", NORMAL_COLOR,
                 "Draw the slice's normal direction: click two points along it in any 2D view. "
                 "Drawing it again replaces it; drag its ends to adjust.")):
            b = QtWidgets.QPushButton(text)
            b.setCheckable(True)
            b.setMinimumHeight(26)
            b.setToolTip(tip)
            r, g, bl = (int(c * 255) for c in color)
            b.setStyleSheet(f"QPushButton {{ color: rgb({r},{g},{bl}); }}"
                            f" QPushButton:checked {{ color: black; background: rgb({r},{g},{bl}); }}")
            b.toggled.connect(lambda on, kind=kind: self.set_drawing(kind if on else False))
            self.buttons[kind] = b
            row.addWidget(b)
        self.button_clear = QtWidgets.QPushButton("Clear")
        self.button_clear.setMinimumHeight(26)
        row.addWidget(self.button_clear)
        body.insertWidget(0, switch)

        # second row: use the slice as a virtual axial'/coronal'/sagittal'
        assign = QtWidgets.QWidget()
        arow = QtWidgets.QHBoxLayout(assign)
        arow.setContentsMargins(4, 0, 4, 2)
        arow.setSpacing(4)
        arow.addWidget(QtWidgets.QLabel("Use as:"))
        self.assign_buttons = {}
        for view in ('axial', 'coronal', 'sagittal'):
            b = QtWidgets.QPushButton(f"{view.capitalize()}′")
            b.setMinimumHeight(26)
            b.setToolTip(f"Rotate the views' frame so this slice is the {view} view: the three "
                         f"2D views become virtual axial′/coronal′/sagittal′ slices. "
                         "'Original Views' (in each virtual view) puts them back.")
            b.clicked.connect(lambda _=False, view=view: self.virtual.assign(view))
            self.assign_buttons[view] = b
            arow.addWidget(b)
        arow.addStretch(1)
        body.insertWidget(1, assign)
        self.assign_row = assign
        ui._view4_assign = assign

        from trajectory_planning.virtual_views import VirtualViews
        self.virtual = VirtualViews(tp, self)

        self.view = CustomSliceView(self)
        self.view.hide()
        body.addWidget(self.view, 1)
        ui._view4_switch = switch
        ui._view4_slice_panel = self.view

        self.button_3d.toggled.connect(lambda on: on and self.show_mode('3d'))
        self.button_slice.toggled.connect(lambda on: on and self.show_mode('slice'))
        self.button_clear.clicked.connect(self.clear)
        self._set_draw_visible(False)
        self._render()

    # ---------------------------------------------------------- modes --
    def _set_draw_visible(self, visible):
        for b in (*self.buttons.values(), self.button_clear):
            b.setVisible(visible)
        self.assign_row.setVisible(visible)

    def set_draw_enabled(self, enabled):
        for b in self.buttons.values():
            b.setEnabled(enabled)
        if not enabled:
            self.virtual.exit()
        for b in self.assign_buttons.values():
            b.setEnabled(enabled and self.plane is not None)

    def show_mode(self, mode):
        ui = self.tp.ui
        ui.view4_mode = mode
        slice_mode = mode == 'slice'
        win = getattr(self.tp, 'tp3d_window', None)
        if win is not None and getattr(win, '_embedded_ui', None) is ui:
            win.ui.frame_33.setVisible(not slice_mode)
        if slice_mode:
            ui.label_view3dPlaceholder.hide()
        else:
            from trajectory_planning_3d import embed
            win = embed.try_embed(self.tp.MW)
            if win is None:
                ui.label_view3dPlaceholder.setText(embed._WAITING)
                ui.label_view3dPlaceholder.show()
        self.view.setVisible(slice_mode)
        self._set_draw_visible(slice_mode)
        for b, on in ((self.button_slice, slice_mode), (self.button_3d, not slice_mode)):
            b.blockSignals(True); b.setChecked(on); b.blockSignals(False)
        if slice_mode:
            self._render()
        else:
            self.set_drawing(False)

    def set_drawing(self, kind):
        """Route the 2D views' clicks to the in-plane or normal line
        ('inplane'/'normal'), or give them back (False/None)."""
        from trajectory_planning import measure_tool
        kind = kind or None
        if kind is not None:
            tool = getattr(self.tp, 'measure_tool', None)
            if tool is not None and tool.button.isChecked():
                tool.set_on(False)
            measure_tool.attach(self.tp, self.lines[kind], on_escape=lambda: self.set_drawing(False))
        elif self.drawing is not None:
            measure_tool.detach(self.tp)
        self.drawing = kind
        for k, b in self.buttons.items():
            b.blockSignals(True); b.setChecked(k == kind); b.blockSignals(False)
        self._render()

    def clear(self):
        for m in self.lines.values():
            m.clear_all()
        self.plane = None
        self.offset_mm = 0.0
        self._render()

    # ---------------------------------------------------------- lines --
    def update_line_visibility(self, slice_zyx):
        """Show each drawn line only on its own slice (rendering.py's
        check_points_in_slice calls this on every slice change)."""
        for m in self.lines.values():
            if m.measurement_lines:
                m.update_measurement_visibility(slice_zyx)

    def _line_mm(self, kind):
        """The (latest) line of this kind as two mm points, or None."""
        m = self.lines[kind]
        if not m.measurement_lines:
            return None
        vol = self.tp.LoadMRI.volumes[0]
        shape = vol.slices[0].shape
        spacing = np.asarray(vol.spacing, dtype=float)
        view_name, _a, slice_zyx, _t, line, _d, _p = m.measurement_lines[-1]
        ends = [view_to_voxel(view_name, line.GetPoint1()[:2], slice_zyx, shape, spacing),
                view_to_voxel(view_name, line.GetPoint2()[:2], slice_zyx, shape, spacing)]
        return [e * spacing[::-1] for e in ends]          # voxel xyz -> mm

    def _line_changed(self, kind):
        m = self.lines[kind]
        while len(m.measurement_lines) > 1:         # drawing it again replaces it
            m.remove_line(0)
        inplane, normal = self._line_mm('inplane'), self._line_mm('normal')
        self.plane = None
        if inplane is not None and normal is not None:
            self.plane = plane_from_inplane_and_normal(inplane[0], inplane[1], normal[0], normal[1])
            self.offset_mm = 0.0
        if self.plane is not None and getattr(self.tp.ui, 'view4_mode', '3d') != 'slice':
            self.show_mode('slice')
        else:
            self._render()

    def shift(self, steps):
        if self.plane is None:
            return
        self.offset_mm += steps * float(np.min(self.tp.LoadMRI.volumes[0].spacing))
        self._render()

    # --------------------------------------------------------- render --
    def _window_level(self, vol):
        if self._window is None:
            sample = vol[::4, ::4, ::4]
            lo, hi = np.percentile(sample[sample > 0] if np.any(sample > 0) else sample, (1, 99.5))
            self._window = (float(lo), float(max(hi, lo + 1e-6)))
        return self._window

    def _render(self):
        for b in self.assign_buttons.values():
            b.setEnabled(self.plane is not None and any(x.isEnabled() for x in self.buttons.values()))
        if not self.view.isVisible() and self.plane is not None:
            return
        if self.plane is None:
            have = [k for k in self.KINDS if self.lines[k].measurement_lines]
            if len(have) == 2:
                msg = ("The normal line runs along the in-plane line: draw it across the "
                       "in-plane line instead.")
            else:
                msg = ("Draw an In-plane Line (the slice passes through it) and a Normal Line "
                       "(the slice's normal direction) in the 2D views, two clicks each. "
                       f"Drawn: {'in-plane' if 'inplane' in have else ''}"
                       f"{' and ' if len(have) == 2 else ''}{'normal' if 'normal' in have else ''}"
                       f"{'none yet' if not have else ''}.")
            self.view.set_content(message=msg)
            return
        tp = self.tp
        vol = tp.LoadMRI.volumes[0]
        image = np.asarray(vol.slices[0], dtype=np.float32)
        spacing = np.asarray(vol.spacing, dtype=float)
        centre, normal, off_deg = self.plane
        centre = centre + self.offset_mm * normal
        right, up = plane_frame(normal)
        volumes = [(image, 1)]
        labels = getattr(tp, 'mri_label_vol', None)
        if labels is not None and labels.shape == image.shape:
            volumes.append((labels, 0))
        images, pixel, (u0, v1) = sample_plane(volumes, spacing, centre, right, up)
        lo, hi = self._window_level(image)
        # crop to the brain (plus a margin): the plane spans the whole
        # volume's box, mostly empty, which left the brain small in the cell
        content = (images[0] > lo) | (images[1] > 0 if len(images) > 1 else False)
        if content.any():
            rows_any, cols_any = np.where(content.any(axis=1))[0], np.where(content.any(axis=0))[0]
            margin = int(0.05 * max(content.shape))
            r0, r1 = max(rows_any[0] - margin, 0), min(rows_any[-1] + margin + 1, content.shape[0])
            c0, c1 = max(cols_any[0] - margin, 0), min(cols_any[-1] + margin + 1, content.shape[1])
            images = [im[r0:r1, c0:c1] for im in images]
            u0, v1 = u0 + c0 * pixel, v1 - r0 * pixel
        rgb8, self._labels = compose_rgb(tp, images, lo, hi)

        def to_px(p_mm):
            d = np.asarray(p_mm) - centre
            return ((d @ right - u0) / pixel, (v1 - d @ up) / pixel)

        inplane, normal_line = self._line_mm('inplane'), self._line_mm('normal')
        lines_px = [(to_px(inplane[0]), to_px(inplane[1]), INPLANE_COLOR)]
        marks = []
        cross = line_plane_crossing(normal_line[0], normal_line[1], centre, normal)
        if cross is not None:
            marks.append((to_px(cross), NORMAL_COLOR))
        tilt = np.degrees(np.arccos(min(1.0, abs(normal[2]))))
        caption = (f"Custom slice  ·  offset {self.offset_mm:+.2f} mm  ·  "
                   f"normal {tilt:.0f}° from vertical")
        if off_deg > 1:
            caption += f"\nnormal line drawn {off_deg:.0f}° off perpendicular (corrected)"
        self.view.set_content(rgb8, lines_px, caption, marks=marks)

    def region_at(self, row, col):
        return label_name(self.tp, self._labels, row, col)
