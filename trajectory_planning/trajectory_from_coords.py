# This Python file uses the following encoding: utf-8
"""Back-tracing for the pre-surgery tab: given an insertion point (AP/ML/DV
relative to bregma), the shank's roll/pitch and its length, place the
selected shank's insertion/deepest points and let the normal planning flow
(region sidebar, views, 3D) pick it up. Also exports the regions crossed.

Conventions (match compute_shank_roll_pitch_mri, coord_transform.py):
  * the (AP, RL, SI) frame comes from bregma/lambda + the coronal
    misalignment dial (ap_rl_si_frame_from_misalignment);
  * roll  = atan2(shank_rl, shank_si), pitch = atan2(shank_si, shank_ap),
    shank direction being deepest -> insertion point;
  * the form below takes the skull entry point as AP (positive anterior)
    and ML (positive right) relative to bregma, in mm; its depth (DV) is
    not asked for -- it is where the vertical line at that AP/ML meets the
    brain surface (edge_mask). (ap_axis points
    posterior under this app's RAS volumes, hence the sign flip.)
"""
import os

import numpy as np
from PySide6 import QtWidgets


# ---------------------------------------------------------------- maths --
def _frame(tp):
    """(bregma_mm, ap_axis, rl_axis, si_axis, spacing) or None."""
    if tp.coords_bregma is None or tp.coords_lambda is None:
        return None
    spacing = np.array(tp.movingImg_resampled.GetSpacing(), dtype=float)
    bregma_mm = np.array(tp.coords_bregma, dtype=float) * spacing
    lambda_mm = np.array(tp.coords_lambda, dtype=float) * spacing
    frame = tp.ap_rl_si_frame_from_misalignment(
        bregma_mm, lambda_mm, getattr(tp, 'coronal_misalignment_deg', 0.0))
    if frame is None:
        return None
    ap, rl, si = frame
    return bregma_mm, ap, rl, si, spacing


def _right_sign(rl_axis):
    """+1 if +rl_axis points to the animal's right (raw +x under RAS)."""
    return -1.0 if rl_axis[0] < 0 else 1.0


def direction_from_roll_pitch(roll_deg, pitch_deg):
    """Unit (ap, rl, si) components of the deepest->insertion direction
    that reproduce the given roll/pitch (inverse of compute_shank_roll_
    pitch_mri). Raises ValueError for an inconsistent pair."""
    r, p = np.radians(roll_deg), np.radians(pitch_deg)
    cos_r = np.cos(r)
    if abs(cos_r) < 1e-9 or abs(np.sin(p)) < 1e-9:
        raise ValueError("Roll/pitch combination is degenerate "
                         "(roll = ±90° or pitch = 0°/180°).")
    d = np.array([np.cos(p), np.sin(p) * np.tan(r), np.sin(p)])
    # roll = atan2(rl, si): rl/si and si must agree in sign with roll's
    # quadrant, i.e. sin(p)/cos(r) must be positive.
    if np.sin(p) / cos_r <= 0:
        raise ValueError("Roll and pitch point to opposite sides of the "
                         "vertical -- use pitch in 0..180° with |roll| < 90° "
                         "(or pitch in -180..0° with |roll| > 90°).")
    return d / np.linalg.norm(d)


def surface_dv_at(tp, ap_mm, ml_mm, search_mm=20.0):
    """DV (mm, + up, relative to bregma) of the topmost brain-surface voxel
    on the vertical line through (ap_mm, ml_mm). Raises ValueError if that
    line never meets the brain."""
    fr = _frame(tp)
    if fr is None:
        raise ValueError("Set bregma and lambda first.")
    bregma_mm, ap_axis, rl_axis, si_axis, spacing = fr
    base = bregma_mm + (-ap_mm) * ap_axis + ml_mm * _right_sign(rl_axis) * rl_axis
    dvs = np.arange(search_mm, -search_mm, -0.5 * float(spacing.min()))
    vox = np.round((base[None, :] + dvs[:, None] * si_axis[None, :]) / spacing).astype(int)
    shape_xyz = np.array(tp.edge_mask.shape)[::-1]
    ok = np.all((vox >= 0) & (vox < shape_xyz), axis=1)
    hit = np.zeros(len(dvs), dtype=bool)
    v = vox[ok]
    hit[ok] = tp.edge_mask[v[:, 2], v[:, 1], v[:, 0]] > 0
    if not hit.any():
        raise ValueError("No brain surface found at this AP/ML -- the point is "
                         "outside the imaged brain.")
    return float(dvs[np.argmax(hit)])


def points_from_bregma(tp, ap_mm, ml_mm, roll_deg, pitch_deg, length_mm):
    """-> (insert_voxel, deep_voxel, dv_mm); voxels are float xyz index arrays."""
    dv_mm = surface_dv_at(tp, ap_mm, ml_mm)
    fr = _frame(tp)
    if fr is None:
        raise ValueError("Set bregma and lambda first.")
    bregma_mm, ap_axis, rl_axis, si_axis, spacing = fr
    delta = (-ap_mm) * ap_axis + ml_mm * _right_sign(rl_axis) * rl_axis + dv_mm * si_axis
    insert_mm = bregma_mm + delta
    d = direction_from_roll_pitch(roll_deg, pitch_deg)
    direction = d[0] * ap_axis + d[1] * rl_axis + d[2] * si_axis
    deep_mm = insert_mm - length_mm * direction
    return insert_mm / spacing, deep_mm / spacing, dv_mm


def bregma_coords_mm(tp, voxel_xyz):
    """voxel xyz index -> (AP ant+, ML right+, DV up+) mm from bregma."""
    fr = _frame(tp)
    if fr is None:
        return None
    bregma_mm, ap_axis, rl_axis, si_axis, spacing = fr
    delta = np.asarray(voxel_xyz, dtype=float) * spacing - bregma_mm
    return (-float(np.dot(delta, ap_axis)),
            float(np.dot(delta, rl_axis)) * _right_sign(rl_axis),
            float(np.dot(delta, si_axis)))


# ---------------------------------------------------------------- apply --
def apply_to_current_shank(tp, insert_vox, deep_vox):
    """Same sequence as change_insert_point + change_deepest_point."""
    shank = tp.shank_number
    shape_xyz = np.array(tp.mri_label_vol.shape)[::-1]
    ins = np.round(insert_vox).astype(int)
    deep = np.round(deep_vox).astype(int)
    for name, p in (("insertion", ins), ("deepest", deep)):
        if np.any(p < 0) or np.any(p >= shape_xyz):
            raise ValueError(f"The {name} point lies outside the MRI volume "
                             f"(voxel {p.tolist()}, volume {shape_xyz.tolist()}).")
    tp.coords_insert_point[shank] = list(ins)
    tp.coords_deepest_point[shank] = list(deep)
    tp.mri_insert[shank] = list(ins)
    tp.mri_deep[shank] = list(deep)
    tp.set_value(list(ins), tp.ui.spinBox_tp_insert_x, tp.ui.spinBox_tp_insert_y, tp.ui.spinBox_tp_insert_z)
    tp.set_value(list(deep), tp.ui.spinBox_tp_deep_x, tp.ui.spinBox_tp_deep_y, tp.ui.spinBox_tp_deep_z)
    tp.draw_point(list(ins), (1, 0, 0), 'insert')
    tp.draw_point(list(deep), (0, 1, 0), 'deep')
    tp._apply_constraints(shank)
    tp.calculate_distance(tp.mri_deep[shank], tp.mri_insert[shank])
    tp.create_channel_list()
    tp.render()


# --------------------------------------------------------------- export --
def export_regions_excel(tp, path):
    """One workbook: a Summary sheet, and per planned shank a 'regions'
    (entry/exit depth, span, #channels) and a 'channels' sheet (Channel ID,
    atlas label id, region, bregma-relative coords)."""
    import pandas as pd
    summary, sheets = [], {}
    for shank in sorted(tp.channel_points.keys()):
        pts = tp.channel_points.get(shank)
        ins = tp.coords_insert_point.get(shank)
        deep = tp.coords_deepest_point.get(shank)
        if pts is None or len(pts) == 0 or ins is None or deep is None:
            continue
        regions = tp.compute_shank_regions(shank, pts)
        rp = tp.compute_shank_roll_pitch_mri(shank)
        ins_b = bregma_coords_mm(tp, ins)
        deep_b = bregma_coords_mm(tp, deep)
        spacing = np.array(tp.movingImg_resampled.GetSpacing())
        summary.append({
            "Shank": shank + 1,
            "Insertion AP (mm, +ant)": ins_b[0], "Insertion ML (mm, +right)": ins_b[1],
            "Insertion DV (mm, +up)": ins_b[2],
            "Deepest AP (mm)": deep_b[0], "Deepest ML (mm)": deep_b[1], "Deepest DV (mm)": deep_b[2],
            "Roll (deg)": rp[0] if rp else None, "Pitch (deg)": rp[1] if rp else None,
            "Length insert-deep (mm)": float(np.linalg.norm((np.array(ins) - np.array(deep)) * spacing)),
            "Channels": len(pts),
        })
        sheets[f"Shank {shank + 1} regions"] = pd.DataFrame([{
            "Region": r['name'], "Atlas label": r['val'],
            "Entry depth (mm)": r['d_start'], "Exit depth (mm)": r['d_end'],
            "Span (mm)": r['span_mm'], "# Channels": r['count'],
        } for r in regions])
        vol_shape = np.array(tp.mri_label_vol.shape)
        rows = []
        for i, p in enumerate(pts):
            val = int(tp.mri_label_vol[tuple(np.clip(np.round(p[::-1]).astype(int), 0, vol_shape - 1))])
            lab = tp.tp_labels.get(val)
            b = bregma_coords_mm(tp, p)
            rows.append({
                "Channel ID": i, "Channel": val,
                "Channel Label": lab[4] if lab is not None else ("Clear Label" if val == 0 else "Outside / unlabeled"),
                "AP (mm)": b[0], "ML (mm)": b[1], "DV (mm)": b[2],
            })
        sheets[f"Shank {shank + 1} channels"] = pd.DataFrame(rows)
    if not summary:
        raise ValueError("No shank has both an insertion and a deepest point yet.")
    with pd.ExcelWriter(path) as xw:
        pd.DataFrame(summary).to_excel(xw, sheet_name="Summary", index=False)
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name[:31], index=False)


# --------------------------------------------------------------- dialog --
class TrajectoryFromCoordsDialog(QtWidgets.QDialog):
    def __init__(self, tp, parent=None):
        super().__init__(parent)
        self.tp = tp
        self.setWindowTitle(f"Trajectory from bregma coordinates - Shank {tp.shank_number + 1}")
        self.setModal(False)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(
            "Where does the shank enter the skull? AP/ML relative to bregma "
            "(depth is taken from the brain surface).\n"
            "Roll/pitch use the same definition as the angle readout in the views."))
        form = QtWidgets.QFormLayout()

        def spin(lo, hi, val, dec=2, suffix=""):
            s = QtWidgets.QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setDecimals(dec)
            s.setValue(val)
            s.setSingleStep(0.1)
            if suffix:
                s.setSuffix(suffix)
            return s
        # +-100 mm: a macaque target can sit ~55 mm anterior of ear-bar
        # zero (the macaque atlas's origin); rodent targets are within +-15
        self.ap = spin(-100, 100, 0, suffix=" mm")
        self.ml = spin(-100, 100, 0, suffix=" mm")
        self.roll = spin(-180, 180, 0, 1, " °")
        self.pitch = spin(-180, 180, 90, 1, " °")
        self.length = spin(0.1, 50, 5, suffix=" mm")
        form.addRow("Skull entry AP (+ anterior)", self.ap)
        form.addRow("Skull entry ML (+ right)", self.ml)
        form.addRow("Roll (0° = vertical in coronal)", self.roll)
        form.addRow("Pitch (90° = vertical in sagittal)", self.pitch)
        form.addRow("Length insertion → tip", self.length)
        lay.addLayout(form)

        row = QtWidgets.QHBoxLayout()
        b_apply = QtWidgets.QPushButton("Apply to current shank")
        b_apply.clicked.connect(self._apply)
        b_export = QtWidgets.QPushButton("Export regions (Excel)…")
        b_export.clicked.connect(self._export)
        row.addWidget(b_apply)
        row.addWidget(b_export)
        lay.addLayout(row)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

    def _apply(self):
        try:
            ins, deep, dv = points_from_bregma(
                self.tp, self.ap.value(), self.ml.value(),
                self.roll.value(), self.pitch.value(), self.length.value())
            apply_to_current_shank(self.tp, ins, deep)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Cannot place trajectory", str(e))
            return
        self.status.setText(f"Applied to shank {self.tp.shank_number + 1} (surface found at DV "
                            f"{dv:+.2f} mm from bregma). "
                            "Regions are shown in the Shank Info panel.")

    def _export(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save regions", "planned_trajectory_regions.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            export_regions_excel(self.tp, path)
        except Exception as e:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, "Export failed", str(e))
            return
        self.status.setText(f"Saved {os.path.basename(path)}")
