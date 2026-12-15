# This Python file uses the following encoding: utf-8
import os
from PySide6.QtWidgets import QDialog, QMessageBox
from gui_utils.busy_overlay import BusyOverlay
from trajectory_planning.shank_setup_dialog import ShankSetupDialog
from gui_utils.busy_worker import run_off_thread
from gui_utils.subprocess_worker import run_json_subprocess

class TpRegistration:
    def register_to_main_img(self,filename):
        self.ui.comboBox_movingimg.addItem(os.path.basename(filename))
        self.LoadMRI.movingimg_filename.append(filename)
        self.LoadMRI.coarsest_index = 1 #comboBox_coarsest
        self.LoadMRI.finest_index = 0 #comboBox_finest

        # Registration() (a real rigid registration) and apply_transforms/
        # image_write (a full-volume warp) are pure sitk/ants/numpy work --
        # no Qt/VTK object touched -- so that whole (first-time-only,
        # exists-check-guarded) computation runs off the GUI thread via
        # run_off_thread; this is still called synchronously from
        # TrajectoryPlanning.__init__, already covered by
        # _start_trajectory_planning_work's BusyOverlay.
        new_name = run_off_thread(lambda: self._register_to_main_img_compute(filename))

        # initialize_file's "add another file" branch (loader.py) actually
        # keys self.MW.Layers[0] by len(self.MW.Layers[0]) at call time, not
        # by the layer_index passed in below -- capture that same key here
        # so paint_red_areas can find this layer again afterwards.
        self.second_file_layer_index = len(self.MW.Layers[0])
        self.MW.FileLoader.layer_index += 1
        self.MW.FileLoader.initialize_file(new_name,self.MW.FileLoader.layer_index,'coronal',0)
        #add to registration combobox
        self.MW.ui.comboBox_movingimg.addItem(os.path.basename(new_name))
        self.LoadMRI.movingimg_filename.append(new_name)
        self.LoadMRI.combo_Regimgname = self.MW.ui.comboBox_movingimg

        #original_path = f"{'_'.join(self.LoadMRI.volumes[0].file_path.split('_')[:-1])}.nii.gz"
        #mask_path = original_path[:-7] + "-mask.nii.gz"
        #if os.path.exists(mask_path):
        #    self.MW.FileLoader.layer_index += 1
        #    self.MW.FileLoader.initialize_file(mask_path,self.MW.FileLoader.layer_index,'coronal',0)
        #    #add to registration combobox
        #    self.MW.ui.comboBox_movingimg.addItem(os.path.basename(mask_path))
        #    self.LoadMRI.movingimg_filename.append(mask_path)
        #    self.mask_idx = self.MW.FileLoader.layer_index

        return new_name

    def _register_to_main_img_compute(self, filename):
        """Runs trajectory_planning/registration_worker.py's
        _do_register_to_main_img (rigid registration + a full-volume ants
        warp) in a separate OS process instead of in this one -- same
        reasoning as SAMRI's registration (see samri_main.py's
        _run_worker_subprocess): this can be slow, and no longer shares the
        GUI process's memory footprint. Called from register_to_main_img's
        run_off_thread call (never the GUI thread directly), so blocking
        here on the subprocess is fine. Returns new_name (the aligned
        volume's path); a no-op (the file already exists) after the first
        call for a given fixed/moving pair."""
        payload = {
            'fixed_path': self.main_file,
            'moving_path': filename,
            'session_path': self.LoadMRI.session_path,
            'coarsest_index': self.LoadMRI.coarsest_index,
            'finest_index': self.LoadMRI.finest_index,
            'metric_index': getattr(self.LoadMRI, "metric_index", 0),
        }
        result = run_json_subprocess(
            'trajectory_planning/registration_worker.py',
            '--trajectory-registration-worker',
            payload,
        )
        return result['new_name']


    def get_shank_line(self,transformPath=None):
        dlg = ShankSetupDialog(self.MW)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        n_shanks, mode, xml_path, xml_groups, xml_nchannels = dlg.get_values()
        npx_settings = dlg.neuropixels_settings()
        self.shank_geometry_mode = mode
        # stackedWidget_geometry: page_25 (index 0) holds the user-defined /
        # "Shank Geometry" entry point, page_26 (index 1) the pre-defined
        # equal-spacing channel/separation inputs.
        # A Neuropixels probe's geometry is shown on the user-defined page
        # (its Shank Geometry panel shows the assembled probe).
        self.ui.stackedWidget_geometry.setCurrentIndex(0 if mode in ("custom", "neuropixels") else 1)

        # Carry a Neuroscope XML loaded in the setup dialog straight into
        # the same state browse_dfx_xml (dfx_geometry.py) would have set,
        # so every shank's channel numbers are already there once its DXF
        # bending is run (see refresh_dfx_channel_display) -- no need to
        # load the same file a second time from inside the Shank Geometry
        # panel. init_dfx_geometry (TrajectoryPlanning.__init__) has always
        # already run by this point, so these attributes exist.
        if xml_path is not None:
            self.dfx_xml_file = xml_path
            self.dfx_xml_groups = xml_groups
            self.dfx_xml_nchannels = xml_nchannels
            self.ui.pushButton_xml.setText(os.path.basename(xml_path))
            self.ui.pushButton_xml.setToolTip(xml_path)
        while self.ui.comboBox_Shanks.count() < n_shanks:
            self.add_shank()
        if npx_settings is not None:
            self.set_neuropixels_geometry(*npx_settings)
        self.ui.comboBox_Shanks.setCurrentIndex(0)
        self.select_shank(0)  # setCurrentIndex above is a no-op (no signal fires) when it's already 0

        def proceed():
            self.refresh_atlas_bregma_lambda_from_user_points()
            if transformPath is not None:
                self.warp_red_areas(transformPath)
            else:
                self.do_get_shank_line()
            if mode == "custom":
                # Same as clicking "Shank Geometry": drop the user straight
                # into the DXF bending panel for the first shank.
                self.show_dfx_panel()
                self.show_geometry_step_popup()
                self.ui.stackedWidget_3d.setVisible(False)
                # collapse its column so the remaining views re-flow to fill
                # the freed space (same pattern as paint_red_areas)
                layout = self.ui.page_3D.layout()
                layout.setColumnStretch(0, 1)
                layout.setColumnStretch(1, 1)
                layout.setColumnStretch(2, 1)
                layout.setColumnStretch(3, 0)

        self.MW.overlay = BusyOverlay(self.MW, message="Loading data for next step, please wait…")
        self.MW.overlay.run(proceed)

    def init_page30_mirror(self):
        """page_30 (stackedWidget_3d_tp index 1) used to have its own dead
        copies of the Cursor Position / Intensity under cursor widgets
        (spinBox_*_data3d_2, tableintensity_data3d_2), poll-synced from the
        real *_data3d widgets every 200ms -- but the copies were never
        actually interactive (a static icon item, a read-only text item),
        so the eye-icon toggle did nothing there and the opacity cell only
        looked editable.

        page_29 (which holds the real spinBox_*_data3d/tableintensity_data3d)
        and page_30 are two pages of the same stackedWidget_3d_tp, so they're
        never visible at the same time -- reparent the real, already fully
        wired widgets into page_30's layout instead of maintaining a second
        copy. Removing a widget that isn't currently in a given layout (or
        re-adding one that's already in it) is a harmless no-op, so this can
        run again later (e.g. after an insertion-refinement round trip)
        without needing to guard against repeats.
        """
        ui = self.ui

        # each cursor box sits under its own view: x under sagittal, y
        # under coronal, z under axial (widget_cursor* in form.ui)
        for axis, box in (('x', ui.horizontalLayout_cursorSagittal),
                          ('y', ui.horizontalLayout_cursorCoronal),
                          ('z', ui.horizontalLayout_cursorAxial)):
            mirror = getattr(ui, f"spinBox_{axis}_data3d_2")
            real = getattr(ui, f"spinBox_{axis}_data3d")
            if box.indexOf(mirror) != -1:
                ui.gridLayout_157.removeWidget(real)
                box.replaceWidget(mirror, real)
                real.setMinimumSize(mirror.minimumSize())
                real.setToolTip(mirror.toolTip())
                mirror.setParent(None)
                mirror.hide()
            real.show()

        # the layer table stays on page_29: on the trajectory page each
        # view's row has compact layer controls driving it instead
        # (gui_utils/layer_strip.py)

    def ask_paint_forbidden_areas(self):
        """pushButton_tp_next0 ('Next'): ask whether to mark forbidden
        regions before moving on to shank geometry, replacing the separate
        'Paint Areas To Avoid' button with a Yes/No prompt."""
        msg_box = QMessageBox(self.MW)
        msg_box.setWindowTitle("Mark Forbidden Areas?")
        msg_box.setText("Do you want to paint any regions the shank(s) must "
                         "avoid before continuing to shank geometry?")
        btn_yes = msg_box.addButton("Yes, paint forbidden areas", QMessageBox.ActionRole)
        msg_box.addButton("No, continue", QMessageBox.ActionRole)
        msg_box.exec()
        if msg_box.clickedButton() == btn_yes:
            self.paint_red_areas()
        else:
            self.get_shank_line(None)


    def paint_red_areas(self):
        self._popup_red_areas()

        # Step 1's bregma/lambda markers are just clutter once the user is
        # focused on painting forbidden areas.
        self._set_bregma_lambda_visible(False)
        # Same for the misalignment guide line (RenderingMri-only -- see
        # hide_misalignment_guide_line) -- do_get_shank_line hides it too,
        # but that only runs once painting is DONE (warp_red_areas ->
        # do_get_shank_line); without this, it stayed visible for the
        # entire painting step itself.
        if hasattr(self, 'hide_misalignment_guide_line'):
            self.hide_misalignment_guide_line()

        self.ui.stackedWidget_3d.setVisible(False)
        layout = self.ui.page_3D.layout()
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 1)
        layout.setColumnStretch(3, 0)

        if self.mask_idx is not None:
            layer = self.LoadMRI.MW.Layers[0][self.mask_idx]
            layer.toggle_visibility(False,self.LoadMRI.MW.Layers[0][self.mask_idx].visibility_btn)

        if self.second_file and self.second_file_layer_index is not None:
            # Hidden, not disabled -- the eye toggle stays clickable so the
            # user can still bring the registered second file back while
            # painting, same as every other layer's toggle. toggle_visibility
            # only swaps the icon/actor visibility, not the button's own
            # checked state -- set that too, or the next real click (which
            # flips checked from its still-True state) would toggle it the
            # wrong way and it'd stay hidden.
            layer = self.LoadMRI.MW.Layers[0][self.second_file_layer_index]
            layer.visibility_btn.setChecked(False)
            layer.toggle_visibility(False, layer.visibility_btn)

        self.MW.ButtonsGUI_Structural.initialize_paintbrush(red_only=True)
        #increase maximum due to resampling
        self.LoadMRI.brush['size'].setRange(1,30)
        self.LoadMRI.brush['size_slider'].setRange(1,30)

        self.ui.pushButton_paint_done.setVisible(True)


    # warp_red_areas removed -- dead code. Only TrajectoryPlanningMri is
    # ever instantiated (see main_window.py), and TpRegistrationMri.
    # warp_red_areas (registration_mri.py) is a complete standalone
    # replacement (including its own copy of the stackedWidget_3d/dock/
    # do_get_shank_line tail), never calling super().
