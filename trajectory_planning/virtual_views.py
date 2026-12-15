# This Python file uses the following encoding: utf-8
"""Virtual axial′/coronal′/sagittal′ views from the custom slice.

Assigning the custom slice (trajectory_planning/custom_slice.py) as, say,
coronal′ rotates the anatomical frame by the smallest rotation that turns
the coronal normal (+y) into the slice's normal. All three 2D views then
show the volume resliced in that rotated frame: coronal′ is the custom
slice, axial′ and sagittal′ the planes perpendicular to it, each oriented
like its original view. The three share one cursor -- click a view to move
it, scroll to step through that view's slices -- and show the atlas
regions (hover names them) and the planned shanks.

'Original Views' (top right of each virtual view) puts the real views back, with
the cursor moved to the virtual cursor's voxel.

The frame math (axis_rotation, virtual_frames, content_extent) is free of
Qt/VTK so it can be tested on its own.
"""
import numpy as np
from PySide6 import QtWidgets
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from trajectory_planning.custom_slice import (CustomSliceView, compose_rgb, label_name,
                                              line_plane_crossing)

VIEWS = ('axial', 'coronal', 'sagittal')
MAX_PIXELS = 700
CURSOR_COLOR = QColor(255, 220, 0, 170)

# the original views' (normal, right, up) in xyz, as rendering.py draws
# them: X runs along -x (axial, coronal) or -y (sagittal)
ORIGINAL = {
    'axial':    (np.array([0., 0., 1.]), np.array([-1., 0., 0.]), np.array([0., 1., 0.])),
    'coronal':  (np.array([0., 1., 0.]), np.array([-1., 0., 0.]), np.array([0., 0., 1.])),
    'sagittal': (np.array([1., 0., 0.]), np.array([0., -1., 0.]), np.array([0., 0., 1.])),
}


# ------------------------------------------------------------- geometry --
def axis_rotation(a, b):
    """Smallest rotation matrix taking unit vector a onto unit vector b.
    b is flipped first if it points away from a (a plane's normal has no
    sign), so the rotation is at most 90°."""
    a = np.asarray(a, dtype=float) / np.linalg.norm(a)
    b = np.asarray(b, dtype=float) / np.linalg.norm(b)
    if a @ b < 0:
        b = -b
    v, c = np.cross(a, b), float(a @ b)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def virtual_frames(assigned_view, normal):
    """{view: (normal′, right′, up′)} for the frame in which assigned_view′
    has the given normal."""
    R = axis_rotation(ORIGINAL[assigned_view][0], normal)
    return {v: tuple(R @ e for e in ORIGINAL[v]) for v in VIEWS}


def content_extent(corners_mm, right, up, margin=0.05):
    """(u0, u1, v0, v1): the box's corners projected on right/up, padded."""
    us, vs = corners_mm @ right, corners_mm @ up
    pad = margin * max(np.ptp(us), np.ptp(vs))
    return us.min() - pad, us.max() + pad, vs.min() - pad, vs.max() + pad


def box_corners(lo_xyz, hi_xyz):
    return np.array([[x, y, z] for x in (lo_xyz[0], hi_xyz[0]) for y in (lo_xyz[1], hi_xyz[1])
                     for z in (lo_xyz[2], hi_xyz[2])], dtype=float)


# ------------------------------------------------------------------ view --
class VirtualView(CustomSliceView):
    """One virtual view: the resliced image, the shared cursor, the shanks."""

    def __init__(self, manager, view_name):
        super().__init__(self)              # its own controller: shift/region_at below
        self.manager = manager
        self.view_name = view_name
        self.cursor_px = None
        self.setCursor(Qt.CrossCursor)
        # in every virtual view, so it is on screen whenever they are
        self.button_back = QtWidgets.QPushButton("Original Views", self)
        self.button_back.setCursor(Qt.ArrowCursor)
        self.button_back.setToolTip("Put the original axial, coronal and sagittal views back "
                                    "(the cursor moves to the virtual cursor's position)")
        self.button_back.clicked.connect(manager.exit)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.button_back.adjustSize()
        self.button_back.move(self.width() - self.button_back.width() - 6, 4)

    # controller interface of CustomSliceView
    def shift(self, steps):
        self.manager.step(self.view_name, steps)

    def region_at(self, row, col):
        return self.manager.region_at(self.view_name, row, col)

    def mousePressEvent(self, event):
        target = self._target_rect()
        if target is None or event.button() != Qt.LeftButton:
            return
        rect, scale = target
        pos = event.position()
        self.manager.click(self.view_name, (pos.x() - rect.left()) / scale,
                           (pos.y() - rect.top()) / scale)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self.mousePressEvent(event)
        super().mouseMoveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        target = self._target_rect()
        if target is None or self.cursor_px is None:
            return
        rect, scale = target
        x = rect.left() + self.cursor_px[0] * scale
        y = rect.top() + self.cursor_px[1] * scale
        p = QPainter(self)
        p.setPen(QPen(CURSOR_COLOR, 1))
        p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        p.end()


# ------------------------------------------------------------ controller --
class VirtualViews:
    """Switches the three 2D views to virtual (resliced) pages and back."""

    def __init__(self, tp, custom_slice):
        self.tp = tp
        self.cs = custom_slice
        self.active = None          # assigned view name while on
        self.frames = None
        self.cursor = None          # mm, xyz
        self._pages = {}            # view -> (stack, VirtualView, page index)
        self._prev_index = {}
        self._cache = {}            # view -> dict(d, rgb, labels, u0, v1, pixel)
        ui = tp.ui

    # ---------------------------------------------------------- pages --
    def _page(self, view):
        if view not in self._pages:
            stack = getattr(self.tp.ui, f'stackedWidget_{view}')
            widget = VirtualView(self, view)
            index = stack.addWidget(widget)
            self._pages[view] = (stack, widget, index)
        return self._pages[view]

    def assign(self, view):
        """Use the custom slice as `view`′."""
        if self.cs.plane is None:
            return
        centre, normal, _ = self.cs.plane
        self.active = view
        self.frames = virtual_frames(view, normal)
        self.cursor = np.asarray(centre + self.cs.offset_mm * normal, dtype=float)
        self._cache.clear()
        self._extent_box = self._content_box()
        for v in VIEWS:
            stack, widget, index = self._page(v)
            if stack.currentIndex() != index:
                self._prev_index[v] = stack.currentIndex()
            stack.setCurrentIndex(index)
        self.render()

    def exit(self):
        if self.active is None:
            return
        for v in VIEWS:
            stack, _w, index = self._pages[v]
            if stack.currentIndex() == index:
                stack.setCurrentIndex(self._prev_index.get(v, 0))
        self.active = None
        self._sync_original_cursor()

    def _sync_original_cursor(self):
        lm = self.tp.LoadMRI
        vol = lm.volumes[0]
        spacing = np.asarray(vol.spacing, dtype=float)
        shape = np.array(vol.slices[0].shape)
        zyx = np.clip(np.round(self.cursor[::-1] / spacing), 0, shape - 1).astype(int)
        lm.slice_indices[0] = [int(i) for i in zyx]
        lm.update_slices(0, 'axial', render=False)
        cursor = getattr(self.tp.MW, 'Cursor', None)
        if cursor is not None:
            cursor.update_cursor_display(0)
            cursor.update_cursor_lines(0)
        else:
            lm.render()

    # --------------------------------------------------------- render --
    def _content_box(self):
        """mm corners of the brain's bounding box (labels, else image)."""
        vol = self.tp.LoadMRI.volumes[0]
        spacing = np.asarray(vol.spacing, dtype=float)
        labels = getattr(self.tp, 'mri_label_vol', None)
        image = vol.slices[0]
        mask = labels > 0 if labels is not None and labels.shape == image.shape else None
        if mask is None or not mask.any():
            lo, _ = self.cs._window_level(np.asarray(image, dtype=np.float32))
            mask = image > lo
        idx = [np.where(mask.any(axis=tuple(a for a in range(3) if a != k)))[0] for k in range(3)]
        lo_zyx = np.array([i[0] for i in idx]); hi_zyx = np.array([i[-1] for i in idx])
        return box_corners(lo_zyx[::-1] * spacing[::-1], hi_zyx[::-1] * spacing[::-1])

    def _sample(self, view):
        normal, right, up = self.frames[view]
        d = float(self.cursor @ normal)
        cached = self._cache.get(view)
        if cached is not None and abs(cached['d'] - d) < 1e-9:
            return cached
        tp = self.tp
        vol = tp.LoadMRI.volumes[0]
        spacing = np.asarray(vol.spacing, dtype=float)
        image = np.asarray(vol.slices[0], dtype=np.float32)
        u0, u1, v0, v1 = content_extent(self._extent_box, right, up)
        pixel = max(float(spacing.min()), max(u1 - u0, v1 - v0) / MAX_PIXELS)
        cols, rows = max(int(np.ceil((u1 - u0) / pixel)), 1), max(int(np.ceil((v1 - v0) / pixel)), 1)
        uu = u0 + (np.arange(cols) + 0.5) * pixel
        vv = v1 - (np.arange(rows) + 0.5) * pixel
        pts = d * normal + uu[None, :, None] * right + vv[:, None, None] * up
        coords = np.stack([pts[..., 2] / spacing[0], pts[..., 1] / spacing[1], pts[..., 0] / spacing[2]])
        from scipy import ndimage
        images = [ndimage.map_coordinates(image, coords, order=1, mode='constant', cval=0)]
        labels = getattr(tp, 'mri_label_vol', None)
        if labels is not None and labels.shape == image.shape:
            images.append(ndimage.map_coordinates(labels, coords, order=0, mode='constant', cval=0))
        lo, hi = self.cs._window_level(image)
        rgb, lab = compose_rgb(tp, images, lo, hi)
        cached = dict(d=d, rgb=rgb, labels=lab, u0=u0, v1=v1, pixel=pixel)
        self._cache[view] = cached
        return cached

    def _to_px(self, view, p_mm):
        _n, right, up = self.frames[view]
        c = self._cache[view]
        return ((p_mm @ right - c['u0']) / c['pixel'], (c['v1'] - p_mm @ up) / c['pixel'])

    def _shank_overlays(self, view):
        tp = self.tp
        spacing = np.asarray(tp.LoadMRI.volumes[0].spacing, dtype=float)
        normal = self.frames[view][0]
        d = float(self.cursor @ normal)
        lines, marks = [], []
        for idx, insert in getattr(tp, 'coords_insert_point', {}).items():
            deep = getattr(tp, 'coords_deepest_point', {}).get(idx)
            if insert is None or deep is None:
                continue
            a = np.asarray(insert, dtype=float) * spacing[::-1]
            b = np.asarray(deep, dtype=float) * spacing[::-1]
            try:
                color = tuple(float(c) for c in tp.get_shank_vtk_color(idx))
            except Exception:
                color = (0.2, 1.0, 0.2)
            lines.append((self._to_px(view, a), self._to_px(view, b), color, 2))
            cross = line_plane_crossing(a, b, d * normal, normal)
            if cross is not None and 0 <= (cross - a) @ (b - a) <= (b - a) @ (b - a):
                marks.append((self._to_px(view, cross), color))
        return lines, marks

    def render(self, views=VIEWS):
        if self.active is None:
            return
        for v in views:
            c = self._sample(v)
            _s, widget, _i = self._pages[v]
            lines, marks = self._shank_overlays(v)
            normal = self.frames[v][0]
            tilt = np.degrees(np.arccos(min(1.0, abs(normal @ ORIGINAL[v][0]))))
            caption = f"{v.upper()}′  ·  virtual, {tilt:.0f}° from {v}"
            widget.cursor_px = self._to_px(v, self.cursor)
            widget.set_content(c['rgb'], lines, caption, marks=marks)

    # ---------------------------------------------------- interaction --
    def click(self, view, col, row):
        normal, right, up = self.frames[view]
        c = self._cache[view]
        u = c['u0'] + col * c['pixel']
        v = c['v1'] - row * c['pixel']
        self.cursor = c['d'] * normal + u * right + v * up
        self.render()

    def step(self, view, steps):
        spacing = float(np.min(self.tp.LoadMRI.volumes[0].spacing))
        self.cursor = self.cursor + steps * spacing * self.frames[view][0]
        self.render()

    def region_at(self, view, row, col):
        c = self._cache.get(view)
        return label_name(self.tp, None if c is None else c['labels'], row, col)
