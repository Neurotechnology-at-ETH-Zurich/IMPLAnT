# This Python file uses the following encoding: utf-8
"""Manual electrode localization (tab 3): place each shank's electrode by hand
and save the same per-channel atlas map the automatic localization makes.

It is the trajectory planner with another start and another end. Placing a
shank -- insertion point, deepest point, uniform/DXF/Neuropixels geometry, the
views -- is TrajectoryPlanningMri's own code. What differs:

  * the volume is the animal's MRI (registered to an atlas) or the atlas
    itself, and bregma/lambda come from that atlas, so there is no bregma,
    lambda or forbidden-area step;
  * it may start from a saved trajectory plan (plan_transfer.py);
  * "Save" writes analysed/<shank>/channel_atlas_coordinates.xlsx into the
    subject's session (core/manual_localization_output.py).

MainWindow keeps it as LoadMRI.TrajPlanning like any planner; session_kind
tells the process bar and the database that it belongs to localization.
"""
import logging
import os

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton, QSpinBox,
    QVBoxLayout, QWidget)

from core import manual_localization_output as output
from gui_utils.busy_overlay import BusyOverlay
from gui_utils.busy_worker import BusyWorker, run_off_thread, show_worker_error
from mrid_utils import atlas_switch
from mrid_utils.atlas_registry import (
    ATLASES, check_registration_atlas, get_active_atlas_id, get_atlas_file_path)
from paths_config import _paths, get_raw_base
from subject_db import app as subject_db_app
from subject_db.db import subject_from_path
from trajectory_planning import plan_state, plan_transfer
from trajectory_planning.plan_transfer import registered_atlas, session_of_mri, transform_of_mri
from trajectory_planning.trajectory_planning_mri import TrajectoryPlanningMri

log = logging.getLogger(__name__)

SESSION_KIND = 'manual_localization'
TITLE = "Manual Electrode Localization"


# ============================================================== planner ==
class ManualLocalization(TrajectoryPlanningMri):
    session_kind = SESSION_KIND

    def __init__(self, MW, ui, file_names, transformPath, session_dir, plan=None):
        self.session_dir = session_dir
        self.session_key = session_dir      # plan_state: where placements autosave
        self._start_plan = plan
        self.snap_insertion = bool(file_names[4])
        # begin() decides how to start; holds back the atlas-space auto-start
        self._plan_restore_pending = True
        self._plan_id = None
        super().__init__(MW, ui, file_names, transformPath)
        self._setup_page()
        QTimer.singleShot(0, self.begin)

    # -- page --------------------------------------------------------------
    def _setup_page(self):
        ui = self.ui
        ui.pushButton_SaveTraj.setText("Save Electrode Localization")
        ui.pushButton_SaveTraj.setToolTip(
            "Map every channel to the atlas and save it to the subject's session, "
            "for the Electrophysiology tab")
        grid = ui.gridLayout_187
        button = ui.pushButton_tp_insert
        row, col, rowspan, colspan = grid.getItemPosition(grid.indexOf(button))
        grid.removeWidget(button)
        cell = QWidget(button.parentWidget())
        v = QVBoxLayout(cell)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.check_snap = QCheckBox("Snap insertion point to brain surface", cell)
        self.check_snap.setToolTip(
            "Ticked: the insertion point moves from the cursor to the brain surface above it.\n"
            "Unticked: it is set exactly at the cursor.")
        self.check_snap.setChecked(self.snap_insertion)
        self.check_snap.toggled.connect(self._set_snap)
        v.addWidget(button)
        v.addWidget(self.check_snap)
        grid.addWidget(cell, row, col, rowspan, colspan)
        self._set_snap(self.snap_insertion)

    def _set_snap(self, on):
        self.snap_insertion = bool(on)
        self.ui.pushButton_tp_insert.setToolTip(
            "Set this shank's insertion point on the brain surface above the cursor" if on else
            "Set this shank's insertion point at the cursor")

    # -- steps the localization doesn't have ---------------------------------
    def _popup_bregma_lambda(self):
        """Bregma and lambda come from the atlas."""

    def ask_paint_forbidden_areas(self):
        self.get_shank_line(None)

    def get_point_at_edge(self, edge_mask, clicked_viewname):
        if not self.snap_insertion:
            return list(self.LoadMRI.slice_indices[0][::-1])
        return super().get_point_at_edge(edge_mask, clicked_viewname)

    def _popup_insertion(self):
        self.show_step_popup(
            "Place the Electrodes",
            ["Move the cursor to where the shank enters the brain, then click "
             "'Assign Insertion Point'.",
             "Move the cursor to the shank's deepest point, then click "
             "'Assign Deepest Point'.",
             "Repeat for every shank (switch shanks with the dropdown above). Assign a "
             "point again to correct it.",
             "Click 'Save Electrode Localization' when the shanks match the electrodes."])

    # -- start -------------------------------------------------------------
    def _is_current(self):
        return getattr(getattr(self.MW, 'LoadMRI', None), 'TrajPlanning', None) is self

    def begin(self):
        """After loading: start from the chosen plan, continue what was placed
        in this session before, or ask for the shanks."""
        if not self._is_current():
            return
        if self._start_plan is not None and self._begin_from_plan(self._start_plan):
            return
        if self._start_plan is None and self._continue_saved():
            return
        self._plan_restore_pending = False
        self._auto_fill_bregma_lambda_atlas_space()

    def _restore(self, state):
        self._plan_restore_pending = False
        try:
            plan_state.restore(self, state)
        except Exception:
            log.exception("restoring the electrode placement failed")
            QMessageBox.warning(self.MW, TITLE, "The saved placement could not be restored "
                                                "completely; see the log for details.")
        plan_state.save_now(self)

    def _begin_from_plan(self, source):
        overlay = BusyOverlay(self.MW, "Transferring the trajectory plan, please wait…")
        overlay.setGeometry(self.MW.rect())
        overlay.raise_()
        overlay.show()
        try:
            state = run_off_thread(lambda: plan_transfer.transferred_state(source, self))
            if source.neuropixels:
                self.set_neuropixels_geometry(*source.neuropixels)
                state['probe_data'] = plan_state._enc(self.dfx_shank_data)
        except Exception as exc:
            overlay.close()
            log.exception("transferring the trajectory plan failed")
            QMessageBox.warning(self.MW, TITLE, f"This plan can't be used here.\n\n{exc}\n\n"
                                                "Continuing without it.")
            return False
        finally:
            overlay.close()
        self._restore(state)
        if source.notes:
            QMessageBox.information(self.MW, TITLE, "\n\n".join(source.notes))
        return True

    def _continue_saved(self):
        import json
        db = subject_db_app.get_db()
        sid = plan_state._session_id(self)
        row = db.latest_plan_state(sid) if db is not None and sid is not None else None
        if row is None:
            return False
        state = json.loads(row['state_json'])
        # another scan or atlas of this session was open then
        if (not plan_transfer.usable(state)
                or state.get('mri_file') != os.path.basename(self.MW.data_pre_resampled)):
            return False
        current = [float(s) for s in self.movingImg_resampled.GetSpacing()]
        rescaled = not np.allclose(state.get('mri_spacing') or current, current, rtol=1e-3)
        if not plan_state.ask(self.MW, state, row['updated_at'], rescaled, what="localization"):
            return False
        self._plan_id = row['id']
        self._restore(state)
        return True

    # -- save --------------------------------------------------------------
    def enter_insertion_refinement_page(self):
        """The planner's Save button. Planning continues with the skull entry
        point there; a localization is finished."""
        self.save_localization()

    def shank_ids(self):
        combo = self.ui.comboBox_Shanks
        return [combo.itemData(i) for i in range(combo.count())]

    def _channel_ids(self, shank):
        """The contacts' recording channels, or None if they are only the
        default numbering (0, 1, 2, ...), which says nothing about the
        recording."""
        data = self.dfx_shank_data.get(shank)
        if data is None or len(data.get('channels', ())) != len(data['geometry']):
            return None
        ids = np.asarray(data['channels'], dtype=int)
        counted = np.array_equal(ids, np.arange(ids[0], ids[0] + len(ids)))
        if data.get('neuropixels'):
            # numbered by site: the recording's channels only if the used
            # sites start at a whole bank (384 channels)
            return ids if data['neuropixels_sites'][1] % 384 == 0 else None
        if counted and not self.dfx_xml_groups:
            return None
        return ids

    def collect(self, groups=None):
        """What the writer needs, per shank, channels deepest first."""
        out = []
        for i, shank in enumerate(self.shank_ids()):
            points = np.asarray(self.channel_points[shank], dtype=float)
            data = self.dfx_shank_data.get(shank)
            depth = data['geometry'][:, 1] if data is not None else np.arange(len(points))
            group = groups[i] if groups and i < len(groups) else None
            rows = output.row_order(depth, self._channel_ids(shank), group)
            out.append({'points': points[rows[::-1]],
                        'insert': self.mri_insert[shank], 'deep': self.mri_deep[shank]})
        return out

    def _missing_shanks(self):
        return [i + 1 for i, s in enumerate(self.shank_ids())
                if self.mri_deep.get(s) is None or self.mri_insert.get(s) is None
                or len(self.channel_points.get(s, ())) == 0]

    def _missing_geometry(self):
        if self.shank_geometry_mode == 'uniform':
            return []
        return [i + 1 for i, s in enumerate(self.shank_ids()) if s not in self.dfx_shank_data]

    def save_localization(self):
        missing = self._missing_shanks()
        if missing:
            QMessageBox.warning(
                self.MW, TITLE, "Every shank needs an insertion and a deepest point. Missing for "
                "shank(s): " + ", ".join(map(str, missing)) + ".")
            return
        missing = self._missing_geometry()
        if missing:
            QMessageBox.warning(
                self.MW, TITLE, "These shanks have no probe geometry yet: "
                + ", ".join(map(str, missing)) + ". Add it with \"Shank Geometry\" first.")
            return
        dlg = SaveDialog(self, self.MW)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.run_save(dlg.session_dir(), dlg.xml_path())

    def describe_for_marker(self, shanks, xml_path):
        return {
            'space': 'atlas' if self.use_atlas_space else 'mri',
            'mri_file': None if self.use_atlas_space else os.path.basename(self.MW.data_pre_resampled),
            'grid_spacing_mm': [float(s) for s in self.movingImg_resampled.GetSpacing()],
            'geometry': self.shank_geometry_mode,
            'recording_xml': os.path.basename(xml_path) if xml_path else None,
            'shanks': [{'insertion_voxel': [int(c) for c in s['insert']],
                        'deepest_voxel': [int(c) for c in s['deep']]} for s in shanks],
        }

    def run_save(self, session_dir, xml_path=None):
        groups = output.channel_groups(xml_path) if xml_path else None
        shanks = self.collect(groups)
        info = self.describe_for_marker(shanks, xml_path)
        display, atlas_id = self.movingImg_resampled, self.active_atlas_id
        op = subject_db_app.start_operation(
            self.MW, 'manual_localization',
            params=dict(info, atlas_id=atlas_id, session=session_dir),
            subject=subject_from_path(session_dir))
        overlay = BusyOverlay(self.MW, "Mapping channels to the atlas, please wait…")
        overlay.setGeometry(self.MW.rect())
        overlay.raise_()
        overlay.show()
        result = {}

        def prepare():
            if self.use_atlas_space:
                result['prepared'] = output.prepare_atlas(shanks, display, atlas_id)
            else:
                mri_25um = self.MW.data_pre_resampled[:-len('.nii.gz')] + '_resampled.nii.gz'
                result['prepared'] = output.prepare_mri(
                    shanks, display, mri_25um, os.path.dirname(self.transform_path), atlas_id)
            result['atlas'] = output.load_atlas(atlas_id)

        def finish():
            # on the GUI thread: the CA1 profile is drawn in a widget
            try:
                files, backup = output.save(
                    session_dir, result['prepared'], atlas_id, info, result['atlas'])
            except Exception:
                import traceback
                failed(traceback.format_exc())
                return
            overlay.close()
            op.done(outputs=[(f, 'channel_map') for f in files])
            self.on_saved(files, backup)

        def failed(tb):
            overlay.close()
            op.failed(tb)
            show_worker_error(self.MW, "Saving the electrode localization failed", tb)

        self._save_worker = BusyWorker(prepare, self.MW)
        self._save_worker.done.connect(finish)
        self._save_worker.failed.connect(failed)
        self._save_worker.start()

    def on_saved(self, files, backup):
        text = (f"Saved {len(files)} shank(s) to\n{os.path.dirname(os.path.dirname(files[0]))}\n\n"
                "Open the recording in Electrophysiology to see its channels in the atlas. "
                "If it is already open, open it again.")
        if backup:
            text += f"\n\nThe previous localization was moved to\n{backup}"
        QMessageBox.information(self.MW, TITLE, text)


# ============================================================== dialogs ==
def _path_row(edit, on_browse):
    row = QHBoxLayout()
    row.addWidget(edit, 1)
    button = QPushButton("Browse…")
    button.clicked.connect(on_browse)
    row.addWidget(button)
    return row, button


class SetupDialog(QDialog):
    """Space, files and starting point of a new manual localization."""

    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(680)
        self._pdf_source = None
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        where = QGroupBox("Place the electrodes on")
        v = QVBoxLayout(where)
        self.radio_mri = QRadioButton("The subject's MRI (registered to an atlas)")
        self.radio_atlas = QRadioButton("The atlas (no MRI needed)")
        self.radio_mri.setChecked(True)
        self._space = QButtonGroup(self)
        for radio in (self.radio_mri, self.radio_atlas):
            self._space.addButton(radio)
            v.addWidget(radio)
        layout.addWidget(where)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)    # macOS keeps them narrow
        self.edit_mri = QLineEdit()
        self.edit_mri.setPlaceholderText("The scan that was registered to the atlas (.nii.gz)")
        self.edit_mri.editingFinished.connect(self._mri_changed)
        row, self.btn_mri = _path_row(self.edit_mri, self._browse_mri)
        form.addRow("MRI", row)
        self.combo_atlas = QComboBox()
        self._atlas_ids = list(ATLASES)
        for atlas_id in self._atlas_ids:
            self.combo_atlas.addItem(ATLASES[atlas_id]['display_name'])
        self._select_atlas(get_active_atlas_id(_paths))
        form.addRow("Atlas / species", self.combo_atlas)
        self.edit_session = QLineEdit()
        self.edit_session.setPlaceholderText("DATA/sub-<id>/ses-<n>: the channel map is saved here")
        self.edit_session.editingFinished.connect(self._fill_plans)
        row, _ = _path_row(self.edit_session, self._browse_session)
        form.addRow("Session folder", row)
        spacing = QHBoxLayout()
        self.check_resample = QCheckBox("Resample the atlas")
        self.spin_spacing = QSpinBox()
        self.spin_spacing.setRange(10, 100)
        self.spin_spacing.setValue(50)
        self.spin_spacing.setSuffix(" µm")
        spacing.addWidget(self.check_resample)
        spacing.addWidget(self.spin_spacing)
        spacing.addStretch(1)
        form.addRow("Voxel size", spacing)
        layout.addLayout(form)

        start = QGroupBox("Start from")
        v = QVBoxLayout(start)
        self.radio_empty = QRadioButton("Scratch")
        self.radio_db = QRadioButton("A saved trajectory plan")
        self.radio_pdf = QRadioButton("A trajectory report (PDF)")
        self.radio_empty.setChecked(True)
        self.combo_plan = QComboBox()
        self.combo_plan.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.edit_pdf = QLineEdit()
        self.edit_pdf.setReadOnly(True)
        self.edit_pdf.setPlaceholderText("No report selected")
        row, self.btn_pdf = _path_row(self.edit_pdf, self._browse_pdf)
        v.addWidget(self.radio_empty)
        v.addWidget(self.radio_db)
        v.addWidget(self.combo_plan)
        v.addWidget(self.radio_pdf)
        v.addLayout(row)
        layout.addWidget(start)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for w in (self.radio_mri, self.radio_db, self.radio_pdf, self.check_resample):
            w.toggled.connect(self._refresh)
        self._plans = []
        self._fill_plans()
        self._refresh()

    # -- state -------------------------------------------------------------
    def atlas_space(self):
        return self.radio_atlas.isChecked()

    def atlas_id(self):
        return self._atlas_ids[self.combo_atlas.currentIndex()]

    def _select_atlas(self, atlas_id):
        if atlas_id in self._atlas_ids:
            self.combo_atlas.setCurrentIndex(self._atlas_ids.index(atlas_id))

    def _refresh(self, *_):
        atlas = self.atlas_space()
        self.edit_mri.setEnabled(not atlas)
        self.btn_mri.setEnabled(not atlas)
        self.check_resample.setVisible(atlas)
        self.spin_spacing.setEnabled(not atlas or self.check_resample.isChecked())
        self.combo_plan.setEnabled(self.radio_db.isChecked())
        self.edit_pdf.setEnabled(self.radio_pdf.isChecked())
        self.btn_pdf.setEnabled(self.radio_pdf.isChecked())

    def _fill_plans(self):
        subject = subject_from_path(self.edit_session.text().strip() or None)
        self._plans = plan_transfer.database_plans(subject)
        self.combo_plan.clear()
        for plan in self._plans:
            self.combo_plan.addItem(plan.label)
        self.radio_db.setEnabled(bool(self._plans))
        if not self._plans:
            self.combo_plan.addItem("No saved plans")
            if self.radio_db.isChecked():
                self.radio_empty.setChecked(True)

    def _mri_changed(self):
        mri = self.edit_mri.text().strip()
        if not mri:
            return
        self.edit_session.setText(session_of_mri(mri))
        registered = registered_atlas(transform_of_mri(mri))
        if registered:
            self._select_atlas(registered)
        self._fill_plans()

    # -- browsing ------------------------------------------------------------
    def _browse_mri(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select the Registered MRI", get_raw_base(self), "NIfTI files (*.nii.gz)")
        if path:
            self.edit_mri.setText(path)
            self._mri_changed()

    def _browse_session(self):
        start = self.edit_session.text().strip() or get_raw_base(self)
        path = QFileDialog.getExistingDirectory(self, "Select the Session Folder", start)
        if path:
            self.edit_session.setText(path)
            self._fill_plans()

    def _browse_pdf(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select a Trajectory Report",
            self.edit_session.text().strip() or get_raw_base(self), "PDF files (*.pdf)")
        if path:
            self.load_pdf(path)

    def load_pdf(self, path):
        try:
            data = plan_transfer.read_report(path)
            near = [self.edit_mri.text().strip()] + [p.mri for p in self._plans]
            mri, atlas_id = plan_transfer.report_mri(data, path, near)
            if mri is None:
                QMessageBox.information(
                    self, TITLE, f"Select the MRI this plan was made on:\n{data.get('mri_file')}")
                mri, _ = QFileDialog.getOpenFileName(
                    self, "Select the Plan's MRI", os.path.dirname(path), "NIfTI files (*.nii.gz)")
                if not mri:
                    return
                if os.path.basename(mri) != data.get('mri_file'):
                    raise ValueError(f"The plan was made on {data.get('mri_file')}, not on "
                                     f"{os.path.basename(mri)}.")
            self._pdf_source = plan_transfer.report_source(data, path, mri, atlas_id)
        except Exception as exc:
            QMessageBox.warning(self, TITLE, f"This report can't be used.\n\n{exc}")
            return
        self.edit_pdf.setText(path)

    # -- result --------------------------------------------------------------
    def problem(self):
        """What still has to be fixed before starting, or None."""
        session = self.edit_session.text().strip()
        if not self.atlas_space():
            mri = self.edit_mri.text().strip()
            if not os.path.isfile(mri):
                return "Select the MRI."
            if not mri.endswith('.nii.gz'):
                return "The MRI has to be a .nii.gz file."
            if not os.path.exists(transform_of_mri(mri)):
                return ("This MRI isn't registered to an atlas. Run Atlas Registration first, or "
                        "place the electrodes on the atlas.")
            try:
                check_registration_atlas(os.path.dirname(transform_of_mri(mri)), self.atlas_id())
            except ValueError as exc:
                return str(exc)
        if not os.path.isdir(session):
            return "Select the session folder the result is saved in."
        if self.radio_pdf.isChecked() and self._pdf_source is None:
            return "Select a trajectory report, or start from scratch."
        return None

    def _validate(self):
        problem = self.problem()
        if problem:
            QMessageBox.warning(self, TITLE, problem)
            return
        if atlas_switch.ensure_atlas_files_available(self.atlas_id(), self):
            self.accept()

    def plan(self):
        if self.radio_pdf.isChecked():
            return self._pdf_source
        if self.radio_db.isChecked() and self._plans:
            return self._plans[self.combo_plan.currentIndex()]
        return None

    def entry(self):
        """The session as MainWindow keeps it to reopen it later. `path` is
        the session folder: that names the work, also on the atlas."""
        atlas = self.atlas_space()
        mri = (get_atlas_file_path(_paths['atlas_folder'], ATLASES[self.atlas_id()], 'atlas_template')
               if atlas else self.edit_mri.text().strip())
        resample = not atlas or self.check_resample.isChecked()
        return {'path': os.path.normpath(self.edit_session.text().strip()), 'mri': mri,
                'spacing': self.spin_spacing.value() / 1000 if resample else None,
                'transform_path': None if atlas else transform_of_mri(mri),
                'atlas_id': self.atlas_id(), 'use_atlas_space': atlas}


class SaveDialog(QDialog):
    """Where to save, which recording it is for, and what would be replaced."""

    def __init__(self, tp, parent=None):
        super().__init__(parent)
        self.tp = tp
        self.setWindowTitle("Save Electrode Localization")
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)    # macOS keeps them narrow
        self.edit = QLineEdit(tp.session_dir)
        self.edit.textChanged.connect(self._session_changed)
        row, _ = _path_row(self.edit, self._browse)
        form.addRow("Session folder", row)
        self.combo_xml = QComboBox()
        self.combo_xml.currentIndexChanged.connect(self._refresh)
        form.addRow("Recording", self.combo_xml)
        layout.addLayout(form)
        self.label = QLabel()
        self.label.setWordWrap(True)
        layout.addWidget(self.label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._session_changed()

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Select the Session Folder", self.edit.text())
        if path:
            self.edit.setText(path)

    def session_dir(self):
        return os.path.normpath(self.edit.text().strip())

    def xml_path(self):
        return self.combo_xml.currentData()

    def _session_changed(self, *_):
        self.combo_xml.blockSignals(True)
        self.combo_xml.clear()
        found = output.session_recordings(self.session_dir()) if self.edit.text().strip() else []
        for path in found:
            self.combo_xml.addItem(os.path.relpath(path, self.session_dir()), path)
        if not found:
            self.combo_xml.addItem("No recording in this session yet", None)
        self.combo_xml.setEnabled(len(found) > 1)
        self.combo_xml.blockSignals(False)
        self._refresh()

    def _refresh(self, *_):
        ok = os.path.isdir(self.session_dir()) and bool(self.edit.text().strip())
        lines = []
        if not ok:
            lines.append("This folder doesn't exist.")
        else:
            groups = None
            if self.xml_path():
                try:
                    groups = output.channel_groups(self.xml_path())
                except Exception as exc:
                    lines.append(f"The recording's XML can't be read: {exc}")
            problems = output.group_problems(
                [len(s['points']) for s in self.tp.collect(groups)], groups)
            if problems:
                lines.append("<b>The shanks don't match the recording</b>, so the "
                             "Electrophysiology tab may not be able to show them:<br>"
                             + "<br>".join(problems))
            if output.existing_results(self.session_dir()):
                lines.append("This session already has an electrode localization. It will be moved "
                             f"to its {output.BACKUP_DIR} folder.")
        self.label.setText("<br><br>".join(lines))
        self.label.setVisible(bool(lines))
        self.buttons.button(QDialogButtonBox.Save).setEnabled(ok)
