# This Python file uses the following encoding: utf-8
"""Keep a trajectory plan in the subject database while it's being made, and
put it back when the same MRI is opened again.

The PDF export (file_input_output.py) only happens at the very end and keeps
just the numbers. This saves the planner's working state as you go (debounced)
under the trajectory work session (subject_db plan_states):
bregma/lambda, every shank's insertion and deepest point, its colour and
AP/RL constraint, the misalignment angle, the uniform channel layout and the
probe geometry each shank was given (DXF bending result or Neuropixels), so
a DXF shank comes back without rerunning the bending model.

When a trajectory session loads (main_window._finish_trajectory_work ->
'trajectory' session-loaded callback) and a plan was saved for it, the user
is asked whether to continue it. Restoring follows the planner's own steps
(get_shank_line without the Shank Setup dialog, then
trajectory_from_coords.apply_to_current_shank per shank).

Not kept: painted forbidden areas, and which shanks went through the
insertion-refinement step (their refined points are kept).
"""
import logging
import os

import numpy as np
from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtWidgets import QMessageBox

from subject_db import app as subject_db_app

log = logging.getLogger(__name__)

STATE_VERSION = 1
SAVE_DELAY_MS = 1500


# --------------------------------------------------------- (de)serialise --
def _enc(v):
    if isinstance(v, np.ndarray):
        return {'__nd__': v.tolist(), 'dtype': str(v.dtype)}
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, dict):
        return {str(k): _enc(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_enc(x) for x in v]
    return v


def _dec(v):
    if isinstance(v, dict):
        if '__nd__' in v:
            return np.array(v['__nd__'], dtype=v.get('dtype'))
        return {k: _dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_dec(x) for x in v]
    return v


def _point(p):
    return None if p is None else [int(round(float(c))) for c in p]


# --------------------------------------------------------------- snapshot --
def _shank_ids(tp):
    combo = tp.ui.comboBox_Shanks
    return [combo.itemData(i) for i in range(combo.count())]


def stage(tp):
    """'bregma' (bregma/lambda page) or 'shanks' (shank placement onwards)."""
    return 'shanks' if tp.ui.stackedWidget_trajectoryplanning.currentIndex() >= 1 else 'bregma'


def snapshot(tp):
    ui = tp.ui
    shanks = []
    for sid in _shank_ids(tp):
        shanks.append({
            'insert': _point(tp.mri_insert.get(sid) or tp.coords_insert_point.get(sid)),
            'deep': _point(tp.mri_deep.get(sid) or tp.coords_deepest_point.get(sid)),
            'color': tp.shank_colors.get(sid),
            'constraint': tp.shank_constraint.get(sid),
        })
    return {
        'version': STATE_VERSION,
        'mri_file': os.path.basename(getattr(tp.MW, 'data_pre_resampled', '') or ''),
        'mri_spacing': [float(s) for s in tp.movingImg_resampled.GetSpacing()],
        'stage': stage(tp),
        'bregma': _point(getattr(tp, 'coords_bregma', None)),
        'lambda': _point(getattr(tp, 'coords_lambda', None)),
        'misalignment_deg': float(getattr(tp, 'coronal_misalignment_deg', 0.0) or 0.0),
        'geometry_mode': getattr(tp, 'shank_geometry_mode', 'uniform'),
        'uniform': {'channels': ui.spinBox_tp_channels.value(),
                    'separation': ui.spinBox_tp_separation.value()},
        'probe_data': _enc(getattr(tp, 'dfx_shank_data', None) or {}),
        'shanks': shanks,
    }


def describe(state):
    placed = sum(1 for s in state.get('shanks', []) if s.get('insert') and s.get('deep'))
    if state.get('stage') != 'shanks':
        return "bregma and lambda placed"
    mode = {'neuropixels': 'Neuropixels', 'custom': 'DXF design'}.get(state.get('geometry_mode'),
                                                                    'uniform shanks')
    return f"{placed} of {len(state.get('shanks', []))} shanks placed ({mode})"


# ------------------------------------------------------------------- save --
def _session_id(tp):
    """The work session tp's plan is kept under: the trajectory session of its
    MRI, or the session a planner names itself (manual_localization.py), so a
    localization never overwrites the plan it may have started from."""
    db = subject_db_app.get_db()
    path = getattr(tp, 'session_key', None) or getattr(tp.MW, 'data_pre_resampled', None)
    if db is None or not path:
        return None
    return db.session_id_for(getattr(tp, 'session_kind', 'trajectory'), str(path))


def save_now(tp):
    if getattr(tp, '_plan_restoring', False) or getattr(tp, '_plan_restore_pending', False):
        return None
    if getattr(tp, 'coords_bregma', None) is None and getattr(tp, 'coords_lambda', None) is None:
        return None
    try:
        db = subject_db_app.get_db()
        sid = _session_id(tp)
        if db is None or sid is None:
            return None
        tp._plan_id = db.save_plan_state(sid, snapshot(tp), getattr(tp, '_plan_id', None))
        return tp._plan_id
    except Exception:
        log.exception("saving the trajectory plan to the subject database failed")
        return None


def schedule_save(tp):
    """Save the plan shortly (edits come in bursts: a drag, several spinboxes)."""
    if getattr(tp, '_plan_restoring', False):
        return
    timer = getattr(tp, '_plan_save_timer', None)
    if timer is None:
        timer = tp._plan_save_timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: save_now(tp))
        app = QCoreApplication.instance()
        if app is not None:     # don't lose the last edit when the app quits
            app.aboutToQuit.connect(lambda: flush(tp))
    timer.start(SAVE_DELAY_MS)


def flush(tp):
    timer = getattr(tp, '_plan_save_timer', None)
    if timer is not None and timer.isActive():
        timer.stop()
        save_now(tp)


# ---------------------------------------------------------------- restore --
def _scaled(p, factor):
    if p is None or factor is None:
        return p
    return [int(round(c * f)) for c, f in zip(p, factor)]


def _place_bregma_lambda(tp, b, l):
    ui = tp.ui
    tp.coords_bregma, tp.coords_lambda = list(b), list(l)
    tp.set_value(list(b), ui.spinBox_tp_bregma_x, ui.spinBox_tp_bregma_y, ui.spinBox_tp_bregma_z)
    tp.set_value(list(l), ui.spinBox_tp_lambda_x, ui.spinBox_tp_lambda_y, ui.spinBox_tp_lambda_z)
    tp.draw_point(list(b), (1, 0, 0), 'bregma')
    tp.draw_point(list(l), (0, 1, 0), 'lambda')
    tp.calculate_distance(tp.coords_bregma, tp.coords_lambda)
    ui.pushButton_tp_next0.setEnabled(True)
    tp.render()


def _place_shank(tp, ins, deep):
    ui = tp.ui
    shank = tp.shank_number
    if ins is not None:
        tp.coords_insert_point[shank] = list(ins)
        tp.mri_insert[shank] = list(ins)
        tp.set_value(list(ins), ui.spinBox_tp_insert_x, ui.spinBox_tp_insert_y, ui.spinBox_tp_insert_z)
        tp.draw_point(list(ins), (1, 0, 0), 'insert')
    if deep is not None:
        tp.coords_deepest_point[shank] = list(deep)
        tp.mri_deep[shank] = list(deep)
        tp.set_value(list(deep), ui.spinBox_tp_deep_x, ui.spinBox_tp_deep_y, ui.spinBox_tp_deep_z)
        tp.draw_point(list(deep), (0, 1, 0), 'deep')
    if ins is not None and deep is not None and list(ins) != list(deep):
        tp.calculate_distance(tp.mri_deep[shank], tp.mri_insert[shank])
        tp.create_channel_list()
    tp.render()


def restore(tp, state):
    """Put a snapshot() back into a freshly opened planner. Returns True if
    anything was restored."""
    b, l = state.get('bregma'), state.get('lambda')
    if b is None or l is None:
        return False
    ui = tp.ui
    factor = None
    saved = state.get('mri_spacing')
    current = [float(s) for s in tp.movingImg_resampled.GetSpacing()]
    if saved and not np.allclose(saved, current, rtol=1e-3):
        factor = [s / c for s, c in zip(saved, current)]   # same scan, another grid
    tp._plan_restoring = True
    # the intersection warning would pop once per shank here; the plan was
    # made (and warned about) already
    tp.check_shank_intersections = lambda *a, **k: None
    try:
        _place_bregma_lambda(tp, _scaled(b, factor), _scaled(l, factor))
        deg = state.get('misalignment_deg') or 0.0
        if deg and hasattr(ui, 'doubleSpinBox_missalignment'):
            ui.doubleSpinBox_missalignment.setValue(deg)
        shanks = state.get('shanks') or []
        if state.get('stage') != 'shanks' or not shanks:
            return True

        # get_shank_line, minus the Shank Setup dialog the plan already answered
        mode = state.get('geometry_mode') or 'uniform'
        tp.shank_geometry_mode = mode
        ui.stackedWidget_geometry.setCurrentIndex(0 if mode in ('custom', 'neuropixels') else 1)
        uniform = state.get('uniform') or {}
        for box, key in ((ui.spinBox_tp_channels, 'channels'), (ui.spinBox_tp_separation, 'separation')):
            if uniform.get(key) is not None:
                box.blockSignals(True)
                box.setValue(uniform[key])
                box.blockSignals(False)
        while ui.comboBox_Shanks.count() < len(shanks):
            tp.add_shank()
        ui.comboBox_Shanks.setCurrentIndex(0)
        tp.select_shank(0)
        tp.refresh_atlas_bregma_lambda_from_user_points()
        tp.do_get_shank_line()

        probe = _dec(state.get('probe_data') or {})
        tp.dfx_shank_data = {int(k): v for k, v in probe.items()}
        for i, s in enumerate(shanks):
            if s.get('color') is not None:
                tp.shank_colors[i] = s['color']
                tp.update_shank_icon(i)
            tp.select_shank(i)
            _place_shank(tp, _scaled(s.get('insert'), factor), _scaled(s.get('deep'), factor))
            # after placing: a constraint re-projects the deep point, and the
            # saved one already obeys it
            tp.shank_constraint[i] = s.get('constraint')
        ui.comboBox_Shanks.setCurrentIndex(0)
        tp.select_shank(0)
        if tp.dfx_shank_data and mode != 'uniform':
            tp.draw_dfx_probe_overview()
        if getattr(tp, 'tp3d_window', None) is not None:
            tp.tp3d_window.refresh_shanks()
        return True
    finally:
        del tp.check_shank_intersections          # back to the class method
        tp._plan_restoring = False


# ------------------------------------------------------- session loading --
def ask(mw, state, updated_at, rescaled, what="plan"):
    """Yes/No: continue the saved plan? (tests replace this)"""
    name = "trajectory plan" if what == "plan" else what
    text = (f"A {name} for {state.get('mri_file') or 'this MRI'} was saved "
            f"{updated_at.replace('T', ' ')}: {describe(state)}.\n\nContinue it?")
    if rescaled:
        text += ("\n\nIt was made on a different voxel grid; its points will be "
                 "converted to this one.")
    box = QMessageBox(QMessageBox.Question, f"Continue {name.title()}", text, parent=mw)
    yes = box.addButton(f"Continue {what.title()}", QMessageBox.AcceptRole)
    box.addButton(f"Start New {what.title()}", QMessageBox.RejectRole)
    box.exec()
    return box.clickedButton() is yes


def on_trajectory_loaded(mw, *_):
    """'trajectory' session-loaded callback: offer the saved plan, if any.
    Runs inside the planner's construction (under a BusyOverlay), so the
    question waits for the event loop; atlas-space mode's queued auto-fill
    (which opens the Shank Setup dialog) is held back until it's answered."""
    tp = getattr(getattr(mw, 'LoadMRI', None), 'TrajPlanning', None)
    if tp is None:
        return
    tp._plan_id = None
    db = subject_db_app.get_db()
    sid = _session_id(tp)
    row = db.latest_plan_state(sid) if (db is not None and sid is not None) else None
    if row is None:
        return
    import json
    state = json.loads(row['state_json'])
    if state.get('bregma') is None or state.get('lambda') is None:
        return
    tp._plan_restore_pending = True

    def decide():
        if getattr(getattr(mw, 'LoadMRI', None), 'TrajPlanning', None) is not tp:
            return                                        # replaced meanwhile
        current = [float(s) for s in tp.movingImg_resampled.GetSpacing()]
        rescaled = not np.allclose(state.get('mri_spacing') or current, current, rtol=1e-3)
        go = ask(mw, state, row['updated_at'], rescaled)
        tp._plan_restore_pending = False
        if go:
            tp._plan_id = row['id']               # keep working on that plan
            try:
                restore(tp, state)
            except Exception:
                log.exception("restoring the trajectory plan failed")
                QMessageBox.warning(mw, "Continue Trajectory Plan",
                                    "The saved plan could not be restored completely; "
                                    "see the log for details.")
            save_now(tp)
        elif getattr(tp, 'use_atlas_space', False):
            tp._auto_fill_bregma_lambda_atlas_space()  # what was held back
    QTimer.singleShot(0, decide)


def install(mw):
    mw.register_session_loaded_callback('trajectory', lambda *a: on_trajectory_loaded(mw, *a))
