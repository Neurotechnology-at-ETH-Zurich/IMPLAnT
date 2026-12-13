# This Python file uses the following encoding: utf-8
"""
Intraoperative tab's skull-photo reference view: a fixed dorsal rat-skull diagram
(showing Bregma and Lambda) displayed in widget_axialView, already nose-up
to match the animal's orientation on the stereotaxic frame. This replaced
the previous per-plan axial MRI slice
view (which reused the app's real LoadMRI/ImageLayer pipeline to reslice
the subject's own resampled MRI) -- the photo is a fixed reference image,
independent of whatever plan is loaded, so there is no MRI to load/reslice
here any more.

Bregma (red) and Lambda (blue) are drawn once, always, at their hand-
calibrated pixel positions in the photo (_BREGMA_PX/_LAMBDA_PX). Each
shank's planned insertion point (from a loaded plan's ap_mm/rl_mm offset
from Bregma) is drawn on load(), in that shank's own color -- purely
plan-derived, no MRI file needed, unlike mri_preview.py's 3D view.
"""
import os
import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPixmap, QColor, QBrush, QPen, QFont, QPainterPath, QPolygonF
from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsPixmapItem, QGraphicsEllipseItem,
                                QGraphicsRectItem, QGraphicsSimpleTextItem, QGraphicsPathItem,
                                QVBoxLayout, QApplication, QLabel)
try:
    from PySide6.QtSvgWidgets import QGraphicsSvgItem
except ImportError:  # falls back to the raster photo
    QGraphicsSvgItem = None
from intraoperative.mri_preview import _SHANK_COLORS
from intraoperative.reprojection import null_point_ap_rl

_SKULL_PHOTO = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "Icons", "skull-horizontal.png")

# Vector skull outline traced from the PNG above by tools/trace_skull_png.py
# (same 421x685 coordinate space, so the Bregma/Lambda calibration below is
# unchanged). All letters/arrows/labels are drawn as real vector items by
# _add_reference_art instead of being baked into a raster -- that is what
# keeps the SVG export's text as text and the outline sharp at any size.
_SKULL_ART = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "Icons", "skull-horizontal-art.svg")

_PHOTO_CREDIT = ""

_BLUE = QColor(31, 73, 140)
_ORANGE = QColor(240, 140, 20)
_GREEN = QColor(110, 190, 40)
_RED = QColor(200, 20, 20)


def _add_text(scene, text, cx, cy, px, color, bold=False, italic=False):
    """Real text item centred on (cx, cy); px = font height in scene px."""
    item = QGraphicsSimpleTextItem(text)
    font = QFont()
    font.setFamilies(["Palatino Linotype", "Book Antiqua", "Palatino", "Georgia", "serif"])
    font.setPixelSize(int(px))
    font.setBold(bold)
    font.setItalic(italic)
    item.setFont(font)
    item.setBrush(QBrush(color))
    item.setPen(QPen(Qt.NoPen))
    r = item.boundingRect()
    item.setPos(cx - r.width() / 2, cy - r.height() / 2)
    item.setZValue(2)
    scene.addItem(item)
    return item


def _add_arrow(scene, x0, y0, x1, y1, color, width=1.6, head=7):
    """Straight arrow (x0,y0)->(x1,y1) with a filled head at the end."""
    v = np.array([x1 - x0, y1 - y0], dtype=float)
    n = np.linalg.norm(v)
    if n < 1e-6:
        return
    u = v / n
    perp = np.array([-u[1], u[0]])
    base = np.array([x1, y1]) - u * head
    scene.addLine(x0, y0, base[0], base[1], QPen(color, width)).setZValue(2)
    tri = QPolygonF([QPointF(x1, y1),
                     QPointF(*(base + perp * head * 0.45)),
                     QPointF(*(base - perp * head * 0.45))])
    item = scene.addPolygon(tri, QPen(Qt.NoPen), QBrush(color))
    item.setZValue(2)


def _add_curved_arrow(scene, cx, cy, radius, a0_deg, a1_deg, color, width=2.2, head=8):
    """Circular arc about (cx, cy) from a0 to a1 (degrees, screen y down,
    increasing = clockwise) with an arrow head at a1."""
    path = QPainterPath()
    steps = 40
    pts = []
    for i in range(steps + 1):
        a = np.radians(a0_deg + (a1_deg - a0_deg) * i / steps)
        pts.append((cx + radius * np.cos(a), cy + radius * np.sin(a)))
    path.moveTo(*pts[0])
    for pt in pts[1:]:
        path.lineTo(*pt)
    item = QGraphicsPathItem(path)
    item.setPen(QPen(color, width))
    item.setZValue(2)
    scene.addItem(item)
    sign = 1 if a1_deg > a0_deg else -1
    a = np.radians(a1_deg)
    tip = np.array([cx + radius * np.cos(a), cy + radius * np.sin(a)])
    tangent = sign * np.array([-np.sin(a), np.cos(a)])
    perp = np.array([-tangent[1], tangent[0]])
    base = tip - tangent * head
    tri = QPolygonF([QPointF(*(tip + tangent * head * 0.6)),
                     QPointF(*(base + perp * head * 0.6)),
                     QPointF(*(base - perp * head * 0.6))])
    scene.addPolygon(tri, QPen(Qt.NoPen), QBrush(color)).setZValue(2)


def _add_reference_art(scene):
    """Everything the old PNG had baked in, as vector items: A/P/L/R, the
    roll/pitch legend, the Bregma axes and the Bregma/Lambda labels."""
    for txt, x, y in (("A", 193, 26), ("P", 193, 660), ("L", 20, 375), ("R", 368, 375)):
        _add_text(scene, txt, x, y, 52, _BLUE, bold=True)

    # roll legend (top right): vertical A-P arrow with a clockwise roll arc
    _add_text(scene, "A", 361, 27, 20, _BLUE, bold=True)
    _add_arrow(scene, 361, 117, 361, 47, _BLUE, 1.4, 7)
    _add_text(scene, "P", 361, 127, 20, _BLUE, bold=True)
    _add_curved_arrow(scene, 361, 80, 26, -165, 45, _GREEN)
    _add_text(scene, "roll", 340, 78, 17, _GREEN, italic=True)

    # pitch legend: horizontal L-R arrow with a curved pitch arrow
    _add_text(scene, "L", 318, 196, 20, _BLUE, bold=True)
    _add_arrow(scene, 330, 196, 399, 196, _BLUE, 1.4, 7)
    _add_text(scene, "R", 411, 196, 20, _BLUE, bold=True)
    _add_curved_arrow(scene, 363, 175, 26, -165, 45, _RED)
    _add_text(scene, "pitch", 355, 173, 17, _RED, italic=True)

    # Bregma axes (anterior / right) and the point labels
    _add_arrow(scene, 188, 417, 188, 383, _ORANGE, 1.6, 7)
    _add_arrow(scene, 189, 417, 226, 417, _ORANGE, 1.6, 7)
    _add_text(scene, "Bregma", 152, 425, 13, QColor(70, 150, 30))
    _add_text(scene, "Lambda", 194, 551, 13, _RED)

# Pixel coordinates of Bregma/Lambda in the photo ABOVE -- this image is
# already nose-up/portrait (unlike the old csm_SBIR photo, which was
# landscape and needed a +90 degree rotation to match), so these are
# native-pixel coordinates, no rotation applied. Picked by hand with a
# click-to-print helper against this exact image file. Re-pick both if
# the photo is ever swapped for a different crop/rotation.
_BREGMA_PX = (192, 419)
_LAMBDA_PX = (191, 534)


def _photo_axes():
    """The photo's own (AP, RL) unit-vector directions in pixel space,
    fixed purely by the two calibration points _BREGMA_PX/_LAMBDA_PX --
    scale-independent (unlike _mri_to_photo_affine's matrix), so this is
    the same regardless of which plan (if any) is loaded. AP is just the
    Bregma->Lambda pixel direction, matching ap_mm's own positive-toward-
    Lambda convention.

    RL's sign is fixed by an INDEPENDENT anatomical fact, not "assume a
    pure rotation": positive rl_mm is anatomical LEFT, not right
    (trajectory_planning/file_input_output.py's compute(): `rl_str =
    f"...{'R' if coord_perp_bl <= 0 else 'L'}"`, the SAME coord_perp_bl
    that becomes a shank's raw rl_mm) -- that part is settled, straight
    from the app's own existing code. WHICH SIDE of this particular photo
    counts as image-left is a separate question this formula answers
    empirically, NOT by matching this diagram's own printed "L"/"R" text
    (skull-horizontal.png's labels turned out NOT to be a reliable guide
    to this image's own left/right pixel sides -- an earlier version of
    this comment assumed they were and got the sign backwards) -- instead
    it's confirmed directly: a rl_mm=+5 test shank must render next to
    the photo's own big "R" letter, rl_mm=-5 next to "L" (verified against
    the running app, not assumed). This is the SAME sign the old csm_SBIR
    photo used, since both images share the same nose-up, Bregma-above-
    Lambda pixel layout -- re-verify against a real rendered test (not the
    image's own text) if the photo is ever swapped again.
    Returns (ap_axis_px, rl_axis_px), or None if Bregma/Lambda coincide."""
    bregma_px = np.asarray(_BREGMA_PX, dtype=float)
    lambda_px = np.asarray(_LAMBDA_PX, dtype=float)
    bl_vec_px = lambda_px - bregma_px
    bl_dist_px = np.linalg.norm(bl_vec_px)
    if bl_dist_px <= 1e-6:
        return None
    ap_axis_px = bl_vec_px / bl_dist_px
    rl_axis_px = np.array([ap_axis_px[1], -ap_axis_px[0]])
    return ap_axis_px, rl_axis_px


def _mri_to_photo_affine(bregma_mm, lambda_mm):
    """The unique similarity transform (2x2 matrix + translation) taking a
    shank's (ap_mm, rl_mm) -- already an orthonormal frame centered on
    Bregma, with Lambda by construction at (bl_dist_mm, 0), see
    trajectory_planning/file_input_output.py's per-shank raw block -- to
    this photo's own pixel space. Returns (matrix, translation) such that
    pixel = matrix @ [ap_mm, rl_mm] + translation, or None if Bregma/
    Lambda coincide in either space.

    Two point correspondences (Bregma, Lambda) are exactly enough to
    determine a similarity transform: 4 degrees of freedom (2 translation
    + 1 rotation + 1 UNIFORM scale) from 4 constraints (2 point pairs x 2
    coordinates each). That is what this builds -- NOT a full 6-dof affine
    (independent x/y scale + shear), which would need a third, off-axis
    landmark pair we don't have. The transform is a REFLECTION, not a pure
    rotation (its matrix has determinant -1) -- see _photo_axes for why."""
    axes = _photo_axes()
    bregma_mm = np.asarray(bregma_mm, dtype=float)
    lambda_mm = np.asarray(lambda_mm, dtype=float)
    bl_dist_mm = np.linalg.norm(lambda_mm - bregma_mm)
    if axes is None or bl_dist_mm <= 1e-6:
        return None
    ap_axis_px, rl_axis_px = axes

    bregma_px = np.asarray(_BREGMA_PX, dtype=float)
    lambda_px = np.asarray(_LAMBDA_PX, dtype=float)
    bl_dist_px = np.linalg.norm(lambda_px - bregma_px)
    scale_px_per_mm = bl_dist_px / bl_dist_mm  # calibrated per-animal from
    # this plan's own real Bregma-Lambda distance, not a generic atlas
    # figure -- the photo itself is a fixed generic schematic, but the
    # scale applied to it isn't.
    matrix = scale_px_per_mm * np.column_stack([ap_axis_px, rl_axis_px])
    return matrix, bregma_px


def _add_marker(scene, px, color, radius=5):
    x, y = px
    marker = QGraphicsEllipseItem(QRectF(x - radius, y - radius, radius * 2, radius * 2))
    marker.setBrush(QBrush(color))
    marker.setPen(QPen(Qt.NoPen))
    marker.setZValue(1)  # always on top of the photo itself
    scene.addItem(marker)
    return marker


def _add_shank_markers(scene, data):
    """data: the parsed plan JSON (FileOutput.compute()'s output,
    trajectory_planning/file_input_output.py). Places each shank's planned
    insertion point at its ap_mm/rl_mm offset from Bregma, mapped into this
    photo's pixel space via the Bregma/Lambda-calibrated affine transform
    (see _mri_to_photo_affine), plus a short dotted line from that point to
    the shank's deepest point (deep_ap_mm/deep_rl_mm), mapped through the
    exact same affine -- a straight top-down projection of the real
    insertion->deep segment, not a reconstruction from roll_deg/pitch_deg
    + insertion_depth_mm (which used to get this wrong: those two angles
    each drop a different axis component, and reconstructing a 2D direction
    from them needs signed values, which compute_shank_roll_pitch_mri did
    not provide until it stopped abs()-ing them -- using the deep point's
    own saved coordinate sidesteps that reconstruction entirely). It can't
    show the DV/depth component itself, since this is a top-down photo.

    Returns the list of marker items
    added (the dotted lines are added directly to the scene but not
    returned, same as Bregma/Lambda's own markers)."""
    affine = _mri_to_photo_affine(data["raw"]["bregma_mm"], data["raw"]["lambda_mm"])
    if affine is None:
        return []
    matrix, origin_px = affine

    markers = []
    shank_keys = sorted(data["shanks"], key=lambda k: int(k.split("_")[1]))
    for i, key in enumerate(shank_keys):
        entry = data["shanks"][key]
        raw = entry["raw"]
        # ap_axis_px (in matrix) points Bregma->Lambda (posterior), but
        # raw["ap_mm"] is positive=Anterior (file_input_output.py's
        # coord_along_bl) -- negate to place it correctly.
        insert_px = origin_px + matrix @ np.array([-raw["ap_mm"], raw["rl_mm"]])
        r, g, b = _SHANK_COLORS[i % len(_SHANK_COLORS)]
        color = QColor(round(r * 255), round(g * 255), round(b * 255))

        # Older plan JSONs saved before deep_ap_mm/deep_rl_mm existed fall
        # back to the insertion point itself (zero-length line).
        deep_ap_mm = raw.get("deep_ap_mm", raw["ap_mm"])
        deep_rl_mm = raw.get("deep_rl_mm", raw["rl_mm"])
        end_px = origin_px + matrix @ np.array([-deep_ap_mm, deep_rl_mm])
        line = scene.addLine(insert_px[0], insert_px[1], end_px[0], end_px[1],
                              QPen(color, 1.5, Qt.DotLine))
        line.setZValue(0.5)  # above the photo, below the insertion marker

        markers.append(_add_marker(scene, tuple(insert_px), color))
    return markers


def build_skull_reference_scene(data=None):
    """Builds the Intraoperative tab's skull-reference QGraphicsScene: the photo,
    Bregma (red)/Lambda (blue) markers, always; plus each shank's planned
    insertion-point marker if a parsed plan JSON is passed (see
    _add_shank_markers). Returns (scene, photo_item).

    No A/P/R/L edge letters here -- unlike the old csm_SBIR photo, this
    image (skull-horizontal.png) already bakes its own A/P/L/R labels
    into the artwork, so drawing another set would just duplicate them.

    Shared by the live Intraoperative tab widget (ButtonsGUI_Surgery, below) and
    the trajectory-planning PDF's cover page (trajectory_planning/
    file_input_output.py's _cover_page) -- both show identical content,
    rendered from the exact same drawing code."""
    scene = QGraphicsScene()
    photo_item = None
    if QGraphicsSvgItem is not None and os.path.exists(_SKULL_ART):
        svg_item = QGraphicsSvgItem(_SKULL_ART)
        if svg_item.renderer().isValid():
            photo_item = svg_item
            scene.addItem(photo_item)
            scene.setSceneRect(QRectF(0, 0, 421, 685))
            _add_reference_art(scene)
    if photo_item is None:   # raster fallback (text baked into the PNG)
        photo_item = QGraphicsPixmapItem(QPixmap(_SKULL_PHOTO))
        scene.addItem(photo_item)
        scene.setSceneRect(photo_item.boundingRect())
    background = QGraphicsRectItem(scene.sceneRect())
    background.setBrush(QBrush(QColor(255, 255, 255)))
    background.setPen(QPen(Qt.NoPen))
    background.setZValue(-10)
    scene.addItem(background)

    _add_marker(scene, _BREGMA_PX, QColor(255, 0, 0))
    _add_marker(scene, _LAMBDA_PX, QColor(0, 0, 255))
    if data is not None:
        _add_shank_markers(scene, data)
    return scene, photo_item


class _FitOnResizeView(QGraphicsView):
    """Re-fits the photo on every one of the view's OWN resizes -- fitInView's
    scale depends on the viewport's CURRENT pixel size, which is only
    actually up to date once QGraphicsView's own resizeEvent has run
    (installing an event filter to react to the raw QEvent.Resize instead
    fires too early, before the viewport's internal geometry catches up,
    which silently baked in a stale fit on every real GUI resize -- this
    override runs AFTER super().resizeEvent(), when the new size is live)."""

    def __init__(self, scene, item):
        super().__init__(scene)
        self.item = item

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.item, Qt.KeepAspectRatio)


def _warn_if_not_bregma_plan(parent, data):
    """A plan made on a primate atlas measures from ear-bar zero, not
    bregma (its "reference_names", see trajectory_planning/
    file_input_output.py). This tab's correction is built on bregma/lambda
    measured on the skull, so it doesn't apply to such a plan yet."""
    names = data.get("reference_names")
    if not names or tuple(names) == ("Bregma", "Lambda"):
        return
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.warning(
        parent, "Plan isn't bregma-based",
        f"This plan's coordinates are measured from {names[0]} (a primate "
        "atlas), not bregma.\n\nThe intraoperative correction here uses "
        "bregma and lambda measured on the skull, so its markers and "
        "null-point correction don't apply to this plan yet. Use the "
        f"plan's {names[0]} coordinates directly with your stereotaxic frame.")


class ButtonsGUI_Surgery:
    """No zoom/pan/fit buttons any more -- widget_axialView is just the
    photo, always kept fit-to-window by _FitOnResizeView's own resizeEvent
    override."""

    def __init__(self, MW, container_widget):
        self.MW = MW
        self.scene, self.photo_item = build_skull_reference_scene()
        self._shank_markers = []
        self._null_marker = None
        self._plan_data = None

        self.view = _FitOnResizeView(self.scene, self.photo_item)
        layout = QVBoxLayout(container_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        # Stretch factor 1 on the view only -- without it, a cramped
        # widget_axialView (e.g. a small/unmaximized window) can squeeze
        # the credit_label down to zero visible height instead of shrinking
        # the view first, since QGraphicsView's default size policy is
        # Expanding on both axes and will greedily claim tight space too.
        layout.addWidget(self.view, 1)

        self.credit_label = QLabel(_PHOTO_CREDIT, container_widget)
        self.credit_label.setWordWrap(True)
        self.credit_label.setAlignment(Qt.AlignCenter)
        # frame_13 (this widget's parent, see form.ui) paints a white
        # background, so plain dark text has real contrast against it.
        self.credit_label.setStyleSheet("color: black; font-size: 9px;")
        layout.addWidget(self.credit_label)

        QApplication.processEvents()
        self.fit_to_window()

    def fit_to_window(self, *_args):
        self.view.fitInView(self.photo_item, Qt.KeepAspectRatio)

    def load(self, data=None):
        """data: the parsed plan JSON (FileOutput.compute()'s output,
        trajectory_planning/file_input_output.py) -- see _add_shank_markers.
        Stashed on self so a later update_null_point() (from live bregma/
        lambda spinbox edits) has this plan's own Bregma/Lambda calibration
        to place the null-point marker with."""
        self.clear()
        self._plan_data = data
        if data is not None:
            self._shank_markers = _add_shank_markers(self.scene, data)
            _warn_if_not_bregma_plan(self.MW, data)

    def clear(self):
        for marker in self._shank_markers:
            self.scene.removeItem(marker)
        self._shank_markers = []
        if self._null_marker is not None:
            self.scene.removeItem(self._null_marker)
            self._null_marker = None

    def update_null_point(self, bregma_null_mm, lambda_null_mm):
        """Draws a black dot at the stereotaxic manipulator's own null
        point (dial reading (0, 0)), mapped onto the photo through the
        currently loaded plan's Bregma/Lambda calibration (see
        reprojection.null_point_ap_rl + _mri_to_photo_affine) -- only if
        it actually falls inside the photo's own bounds. The null point is
        an arbitrary rig-calibration choice, unrelated to the animal's own
        anatomy, so it often lands nowhere near the skull at all; no
        marker is drawn (any previous one removed) whenever that's the
        case, or before a plan is loaded, or while bregma/lambda are still
        at their default (0, 0) (degenerate -- see null_point_ap_rl)."""
        if self._null_marker is not None:
            self.scene.removeItem(self._null_marker)
            self._null_marker = None
        if self._plan_data is None:
            return
        ap_rl = null_point_ap_rl(bregma_null_mm, lambda_null_mm,
                                  self._plan_data["bregma_lambda_distance_mm"])
        if ap_rl is None:
            return
        affine = _mri_to_photo_affine(self._plan_data["raw"]["bregma_mm"],
                                       self._plan_data["raw"]["lambda_mm"])
        if affine is None:
            return
        matrix, origin_px = affine
        # Same Anterior-positive/matrix-toward-Lambda negation as
        # _add_shank_markers -- ap_rl[0] is in the same convention as
        # raw["ap_mm"].
        null_px = origin_px + matrix @ np.array([-ap_rl[0], ap_rl[1]])
        if not self.scene.sceneRect().contains(QPointF(*null_px)):
            return
        self._null_marker = _add_marker(self.scene, tuple(null_px), QColor(0, 0, 0))
